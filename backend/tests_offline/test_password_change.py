"""Two-stage password changes against the real ASGI API with disposable state."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from test_core_security import server, seed, run
from test_email_auth import outbox, PASSWORD, NEW_PASSWORD
from backend.core import auth, dependencies, runtime
from backend.services import password_change

BASE = "/api/players/change-password"


def login(client, nick, password=PASSWORD):
    result = client.post("/api/players/login", json={"nickname": nick, "password": password})
    assert result.status_code == 200
    return {"X-Session-Token": result.json()["token"]}


def finish(client, headers, grant, new=NEW_PASSWORD, repeat=NEW_PASSWORD):
    return client.post(BASE + "/finish", headers=headers, json={
        "confirmation_id": grant, "new_password": new, "confirm_password": repeat})


def test_old_password_stages_and_same_session_required(server):
    run(seed(server, "Owner", password_hash=auth.hash_password(PASSWORD)))
    run(seed(server, "Other", password_hash=auth.hash_password(PASSWORD)))
    with TestClient(server.app) as c:
        first=login(c,"Owner"); second=login(c,"Owner"); other=login(c,"Other")
        assert c.post(BASE+"/start",headers=first,json={"old_password":"wrong"}).status_code==401
        r=c.post(BASE+"/start",headers=first,json={"old_password":PASSWORD})
        assert r.status_code==200 and r.json()["expires_in"]==300
        grant=r.json()["confirmation_id"]
        saved=run(runtime.db.password_change_grants.find_one({"_id":grant}))
        assert saved["session_digest"] != first["X-Session-Token"]
        assert PASSWORD not in str(saved)
        assert isinstance(saved["expires_at"],datetime)
        assert finish(c,first,grant,repeat="different-password").status_code==422
        assert finish(c,second,grant).status_code==400
        assert finish(c,other,grant).status_code==400
        result=finish(c,first,grant)
        assert result.status_code==200
        assert result.json()["token"]!=first["X-Session-Token"]
        assert c.get("/api/me",headers=first).status_code==401
        assert c.get("/api/me",headers=second).status_code==401
        assert c.get("/api/me",headers={"X-Session-Token":result.json()["token"]}).status_code==200
        assert c.post("/api/players/login",json={"nickname":"Owner","password":PASSWORD}).status_code==401
        login(c,"Owner",NEW_PASSWORD)
    assert run(runtime.db.password_change_grants.find_one({"_id":grant}))["consumed_at"] is not None


def test_email_password_change_bound_to_verified_mailbox_and_session(server,outbox):
    run(seed(server,"Verified",password_hash=auth.hash_password(PASSWORD),email_verified=True,email_normalized="verified@example.com"))
    run(seed(server,"Legacy",password_hash=auth.hash_password(PASSWORD)))
    with TestClient(server.app) as c:
        owner=login(c,"Verified"); other_session=login(c,"Verified"); legacy=login(c,"Legacy")
        assert c.post(BASE+"/email",headers=legacy).status_code==403
        assert len(outbox)==0
        start=c.post(BASE+"/email",headers=owner,json={"email":"ignored@example.com"})
        assert start.status_code==200
        challenge=start.json()["challenge_id"]; code=outbox[-1][1]
        assert outbox[-1][0]=="verified@example.com" and outbox[-1][2]=="change_password"
        body={"challenge_id":challenge,"code":code}
        assert c.post("/api/players/verify-email",headers=owner,json=body).status_code==400
        assert c.post("/api/players/password/reset",json={**body,"new_password":NEW_PASSWORD}).status_code==400
        assert c.post("/api/players/resend-code",headers=other_session,json={"challenge_id":challenge}).status_code==401
        assert c.post(BASE+"/verify-code",headers=other_session,json=body).status_code==401
        wrong="999999" if code!="999999" else "888888"
        assert c.post(BASE+"/verify-code",headers=owner,json={**body,"code":wrong}).status_code==400
        result=c.post(BASE+"/verify-code",headers=owner,json=body)
        assert result.status_code==200
        grant=result.json()["confirmation_id"]
        assert c.post(BASE+"/verify-code",headers=owner,json=body).status_code==400
        assert finish(c,owner,grant).status_code==200
        assert c.get("/api/me",headers=owner).status_code==401
        assert c.get("/api/me",headers=other_session).status_code==401
        login(c,"Verified",NEW_PASSWORD)


def test_one_time_grant_expiry_and_concurrent_consumption(server):
    run(seed(server,"Owner",password_hash=auth.hash_password(PASSWORD)))
    with TestClient(server.app) as c:
        headers=login(c,"Owner")
        result=c.post(BASE+"/start",headers=headers,json={"old_password":PASSWORD})
        grant=result.json()["confirmation_id"]
        run(runtime.db.password_change_grants.update_one({"_id":grant},{"$set":{"expires_at":datetime.now(timezone.utc)-timedelta(seconds=1)}}))
        assert finish(c,headers,grant).status_code==400
        assert c.get("/api/me",headers=headers).status_code==200
        result=c.post(BASE+"/start",headers=headers,json={"old_password":PASSWORD})
        grant=result.json()["confirmation_id"]
        async def race():
            p=await dependencies._get_player("Owner")
            coros=[password_change.consume_grant(runtime.db,grant,p,headers["X-Session-Token"]) for _ in range(2)]
            results=await asyncio.gather(*coros,return_exceptions=True)
            assert sum(isinstance(x,dict) for x in results)==1
            assert sum(isinstance(x,HTTPException) for x in results)==1
        run(race())
        assert finish(c,headers,grant).status_code==400
        indexes=run(runtime.db.password_change_grants.index_information())
        assert indexes["expires_at_1"]["expireAfterSeconds"]==0


def test_legacy_direct_route_remains_authenticated(server):
    run(seed(server,"Legacy",password_hash=auth.hash_password(PASSWORD)))
    with TestClient(server.app) as c:
        token=login(c,"Legacy")
        r=c.post(BASE,headers=token,json={"old_password":PASSWORD,"new_password":NEW_PASSWORD})
        assert r.status_code==200 and r.json()["ok"]
        assert c.get("/api/me",headers=token).status_code==401
        login(c,"Legacy",NEW_PASSWORD)
