"""Brevo auth regression tests with isolated Mongo and in-memory email outbox."""
import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pymongo.errors import DuplicateKeyError

from test_core_security import server, seed, run
from backend.core import auth, dependencies, runtime
from backend.routes import accounts
from backend.services import email_auth as mail

PASSWORD = "fixture-password-only"
NEW_PASSWORD = "fixture-password-changed"
CONFIG = mail.EmailSettings("offline-test-key", "preview@example.com", "offline-secret-only-32-characters-minimum")


@pytest.fixture
def outbox(server, monkeypatch):
    messages = []
    monkeypatch.setattr(mail, "settings", lambda: CONFIG)
    async def fake_send(config, recipient, code, purpose):
        messages.append((recipient, code, purpose))
        return True
    monkeypatch.setattr(mail, "send_code", fake_send)
    # A test accidentally reaching the network is a failure, even in fake mode.
    monkeypatch.setattr(mail.requests, "post", lambda *a, **k: pytest.fail("Real email attempted"))
    return messages


def test_registration_is_pending_until_verified_and_email_is_private(server, outbox):
    with TestClient(server.app) as c:
        assert c.get("/api/auth/config").json() == {"email_enabled": True, "email_required": True}
        assert c.post("/api/players/register", json={"nickname":"NewPlayer","password":PASSWORD}).status_code == 422
        r = c.post("/api/players/register", json={"nickname":"NewPlayer","password":PASSWORD,"email":"New.Player@EXAMPLE.COM"})
        assert r.status_code == 200
        data = r.json()
        assert data["verification_required"] is True and "token" not in data
        challenge = data["challenge_id"]
        assert run(dependencies._get_player("NewPlayer")) is None
        assert outbox[0][0] == "new.player@example.com"
        code = outbox[0][1]
        stored = run(runtime.db.email_challenges.find_one({"_id":challenge}))
        assert stored["code_digest"] != code and isinstance(stored["expires_at"],datetime)
        wrong = "999999" if code != "999999" else "888888"
        assert c.post("/api/players/verify-email",json={"challenge_id":challenge,"code":wrong}).status_code == 400
        v = c.post("/api/players/verify-email",json={"challenge_id":challenge,"code":code})
        assert v.status_code == 200
        assert v.json()["player"]["email"] == "new.player@example.com"
        assert v.json()["player"]["email_verified"] is True
        assert c.post("/api/players/verify-email",json={"challenge_id":challenge,"code":code}).status_code == 400
        assert c.post("/api/players/login", json={"email":"NEW.PLAYER@example.com","password":PASSWORD}).status_code == 200
        assert c.post("/api/players/login", json={"nickname":"NewPlayer","password":PASSWORD}).status_code == 200
        public = c.get("/api/players/NewPlayer").json()
        assert not any(key.startswith("email") for key in public)
        assert "email" not in dependencies._sanitize_player(run(dependencies._get_player("NewPlayer")))
        assert "auth_version" not in public
    assert len(outbox) == 1


def test_verified_email_unique_index_and_decoy_registration(server,outbox):
    run(seed(server,"Existing",email_normalized="same@example.com",email_verified=True,password_hash=auth.hash_password(PASSWORD)))
    with TestClient(server.app) as c:
        r=c.post("/api/players/register", json={"nickname":"DuplicateMail","password":PASSWORD,"email":"SAME@example.com"})
        assert r.status_code==200 and set(r.json())=={"verification_required","challenge_id"}
        assert not outbox
        assert c.post("/api/players/verify-email",json={"challenge_id":r.json()["challenge_id"],"code":"123456"}).status_code==400
        assert run(dependencies._get_player("DuplicateMail")) is None
        async def duplicate():
            await runtime.db.players.insert_one({"nickname_lower":"other","email_normalized":"same@example.com","email_verified":True})
        with pytest.raises(DuplicateKeyError):
            run(duplicate())
        # Legacy accounts without email are not affected by the partial unique index.
        run(seed(server,"LegacyA")); run(seed(server,"LegacyB"))
        indexes = run(runtime.db.players.index_information())
        assert indexes["verified_email_unique"]["unique"]


def test_legacy_bind_requires_password_and_authenticated_confirmation(server,outbox):
    run(seed(server,"Legacy",password_hash=auth.hash_password(PASSWORD)))
    with TestClient(server.app) as c:
        l=c.post("/api/players/login",json={"nickname":"Legacy","password":PASSWORD})
        token=l.json()["token"]
        h={"X-Session-Token":token}
        assert c.post("/api/players/email/bind",headers=h,json={"email":"legacy@example.com","password":"incorrect"}).status_code==401
        r=c.post("/api/players/email/bind",headers=h,json={"email":"legacy@example.com","password":PASSWORD})
        assert r.status_code==200
        challenge=r.json()["challenge_id"]
        code=outbox[-1][1]
        assert not run(dependencies._get_player("Legacy")).get("email_verified")
        c.cookies.clear()
        assert c.post("/api/players/verify-email",json={"challenge_id":challenge,"code":code}).status_code==401
        v=c.post("/api/players/verify-email", headers=h,json={"challenge_id":challenge,"code":code})
        assert v.status_code==200 and v.json()["player"]["email_verified"]
        assert c.post("/api/players/login",json={"nickname":"legacy@example.com","password":PASSWORD}).status_code==200
        assert c.post("/api/players/email/bind",headers=h,json={"email":"other@example.com","password":PASSWORD}).status_code==409


def test_reset_unknown_is_generic_and_password_rotation_revokes_sessions(server,outbox):
    run(seed(server,"Recovery",email_normalized="recover@example.com",email_verified=True,password_hash=auth.hash_password(PASSWORD)))
    with TestClient(server.app) as c:
        l=c.post("/api/players/login",json={"nickname":"Recovery","password":PASSWORD})
        old_token=l.json()["token"]
        unknown=c.post("/api/players/password/forgot",json={"email":"missing@example.com"})
        known=c.post("/api/players/password/forgot",json={"email":"recover@example.com"})
        assert unknown.status_code==known.status_code==200
        assert set(unknown.json())==set(known.json())=={"ok","challenge_id"}
        assert len(outbox)==1 and outbox[0][0]=="recover@example.com"
        code=outbox[0][1]; challenge=known.json()["challenge_id"]
        assert c.post("/api/players/password/reset",json={"challenge_id":unknown.json()["challenge_id"],"code":code,"new_password":NEW_PASSWORD}).status_code==400
        assert c.post("/api/players/password/reset",json={"challenge_id":challenge,"code":code,"new_password":NEW_PASSWORD}).status_code==200
        assert c.post("/api/players/password/reset",json={"challenge_id":challenge,"code":code,"new_password":PASSWORD}).status_code==400
        c.cookies.clear()
        assert c.get("/api/me",headers={"X-Session-Token":old_token}).status_code==401
        assert c.post("/api/players/login",json={"nickname":"Recovery","password":PASSWORD}).status_code==401
        assert c.post("/api/players/login",json={"email":"recover@example.com","password":NEW_PASSWORD}).status_code==200
        # A stale session inserted after deletion must also be rejected.
        run(runtime.db.sessions.insert_one({"token":"stale-race","nickname":"Recovery","auth_version":0,
            "player_uuid":"test-Recovery","created_at":datetime.now(timezone.utc),"expires_at":datetime.now(timezone.utc)+timedelta(days=1)}))
        assert c.get("/api/me",headers={"X-Session-Token":"stale-race"}).status_code==401


def test_one_time_consumption_expiry_attempts_and_quota(server,outbox):
    async def scenario():
        db=runtime.db
        challenge=await mail.issue_challenge(db,CONFIG,purpose="reset",email="attempts@example.com",fields={"nickname":"X"})
        code=outbox[-1][1]; wrong="000000" if code!="000000" else "111111"
        assert len(outbox)==1
        await mail.resend_challenge(db,CONFIG,challenge)
        assert len(outbox)==1  # 60-second cooldown
        for _ in range(mail.MAX_ATTEMPTS):
            with pytest.raises(HTTPException):
                await mail.consume_challenge(db,CONFIG,challenge,wrong,["reset"])
        with pytest.raises(HTTPException):
            await mail.consume_challenge(db,CONFIG,challenge,code,["reset"])
        assert (await db.email_challenges.find_one({"_id":challenge}))["attempts"]==0
        second=await mail.issue_challenge(db,CONFIG,purpose="reset",email="race@example.com",fields={"nickname":"X"})
        second_code=outbox[-1][1]
        outcomes=await asyncio.gather(*[mail.consume_challenge(db,CONFIG,second,second_code,["reset"]) for _ in range(2)],return_exceptions=True)
        assert sum(isinstance(x,dict) for x in outcomes)==1
        assert sum(isinstance(x,HTTPException) for x in outcomes)==1
        expired=await mail.issue_challenge(db,CONFIG,purpose="reset",email="expired@example.com",fields={"nickname":"X"})
        last=outbox[-1][1]
        await db.email_challenges.update_one({"_id":expired},{"$set":{"expires_at":datetime.now(timezone.utc)-timedelta(seconds=1)}})
        with pytest.raises(HTTPException):
            await mail.consume_challenge(db,CONFIG,expired,last,["reset"])
        for _ in range(mail.RECIPIENT_DAILY_LIMIT):
            await mail.issue_challenge(db,CONFIG,purpose="reset",email="quota@example.com")
            await db.email_limits.update_many({"_id":{"$regex":"^recipient:"}},{"$set":{"last_sent":datetime.now(timezone.utc)-timedelta(minutes=2)}})
        with pytest.raises(HTTPException) as exc:
            await mail.issue_challenge(db,CONFIG,purpose="reset",email="quota@example.com")
        assert exc.value.status_code==429
    run(scenario())


def test_unconfigured_nickname_mode_preserved(server):
    with TestClient(server.app) as c:
        assert c.get("/api/auth/config").json()=={"email_enabled":False,"email_required":False}
        r=c.post("/api/players/register",json={"nickname":"OfflineLegacy","password":PASSWORD})
        assert r.status_code==200 and "token" in r.json()


def test_brevo_transport_is_bounded_https_with_no_redirects(monkeypatch):
    observed={}
    def respond(url,**kwargs):
        observed.update(url=url,**kwargs)
        return SimpleNamespace(status_code=201)
    monkeypatch.setattr(mail.requests,"post",respond)
    assert run(mail.send_code(CONFIG,"recipient@example.com","123456","register"))
    assert observed["url"]=="https://api.brevo.com/v3/smtp/email"
    assert observed["headers"]["api-key"]==CONFIG.api_key
    assert observed["allow_redirects"] is False
    assert observed["timeout"]==(5,10)
    assert observed["json"]["to"]==[{"email":"recipient@example.com"}]


def test_ambiguous_legacy_identity_fails_closed(server):
    async def scenario():
        await seed(server,"Duplicate",password_hash=auth.hash_password(PASSWORD))
        await seed(server,"Duplicate",password_hash=auth.hash_password(PASSWORD))
        assert await dependencies._get_player("Duplicate") is None
        token={"token":"same-token","nickname":"Duplicate","created_at":datetime.now(timezone.utc)}
        await runtime.db.sessions.insert_one(dict(token)); await runtime.db.sessions.insert_one(dict(token))
        assert await auth.authenticate_session(runtime.db,"same-token") is None
        with pytest.raises(HTTPException) as e:
            await accounts._new_player("Third",auth.hash_password(PASSWORD))
        assert e.value.status_code==503
    run(scenario())


def test_throttled_reset_can_be_resent_after_cooldown(server, outbox):
    async def scenario():
        db = runtime.db
        addr = "cooldown-reset@example.com"
        await mail.issue_challenge(db, CONFIG, purpose="register", email=addr)
        reset_id = await mail.issue_challenge(db, CONFIG, purpose="reset", email=addr, generic=True)
        assert len(outbox) == 1
        doc = await db.email_challenges.find_one({"_id": reset_id})
        assert doc["delivery_failed"] is True
        with pytest.raises(HTTPException):
            await mail.consume_challenge(db, CONFIG, reset_id, outbox[0][1], ["reset"])
        past = datetime.now(timezone.utc) - timedelta(minutes=2)
        await db.email_challenges.update_one({"_id": reset_id}, {"$set": {"last_sent": past}})
        await db.email_limits.update_many({"_id": {"$regex": "^recipient:"}}, {"$set": {"last_sent": past}})
        await mail.resend_challenge(db, CONFIG, reset_id)
        assert len(outbox) == 2 and outbox[-1][2] == "reset"
        await mail.consume_challenge(db, CONFIG, reset_id, outbox[-1][1], ["reset"])
    run(scenario())
