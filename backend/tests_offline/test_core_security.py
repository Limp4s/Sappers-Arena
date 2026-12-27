"""Offline in-memory tests. Never use real MongoDB or production HTTP URLs."""
import asyncio
import hashlib
import importlib
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import HTTPException, Response
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).parents[2]))
from backend.core import auth, dependencies, runtime
from backend.models import schemas
from backend.routes import accounts, admin, progression as progression_routes, scores
from backend.services import progression, rewards

@pytest.fixture
def server(monkeypatch):
    monkeypatch.setenv("MONGO_URL", "mongodb://127.0.0.1:1")
    monkeypatch.setenv("DB_NAME", "sappers_offline_test")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    monkeypatch.delenv("SAPPERS_ENV_FILE", raising=False)
    for key in ("BREVO_API_KEY", "BREVO_SENDER_EMAIL", "EMAIL_CODE_SECRET"):
        monkeypatch.delenv(key, raising=False)
    runtime.limiter.reset()
    with patch("motor.motor_asyncio.AsyncIOMotorClient", return_value=AsyncMongoMockClient()):
        mod = importlib.import_module("backend.server")
    monkeypatch.setattr(runtime, "db", AsyncMongoMockClient()["sappers_offline_test"])
    monkeypatch.setattr(runtime, "COOKIE_SECURE", False)
    return mod

def run(coro):
    return asyncio.run(coro)

async def seed(server, nickname="Player", **fields):
    await runtime.db.players.insert_one({
        "nickname": nickname, "nickname_lower": nickname.lower(), "coins": 1000,
        "rating": 500, "owned_items": [], "is_admin": False, "player_num": 123,
        "player_uuid": "test-" + nickname, **fields,
    })

def test_password_formats_and_upgrade(server):
    password = "safe-example-password"
    modern = auth.hash_password(password)
    assert modern.startswith("pbkdf2_sha256$600000$")
    legacy_pbkdf2 = "pbkdf2$salt$" + hashlib.pbkdf2_hmac("sha256", password.encode(), b"salt", 120000).hex()
    hashes = [modern, legacy_pbkdf2, "salt$" + hashlib.sha256(("salt:"+password).encode()).hexdigest(), hashlib.sha256(password.encode()).hexdigest()]
    for stored in hashes:
        assert auth.verify_password(password, stored)
        assert not auth.verify_password("wrong", stored)
    assert not auth.password_needs_upgrade(modern)
    assert auth.password_needs_upgrade(legacy_pbkdf2)
    assert not auth.verify_password(password, None)
    assert not auth.verify_password(password, "pbkdf2_sha256$999999999$salt$bad")
    assert len(auth.generate_random_password()) >= 16
    with pytest.raises(HTTPException):
        auth.validate_password("short")

def test_session_expiry_cookie_and_legacy_migration(server):
    async def setup():
        await seed(server)
        now = datetime.now(timezone.utc)
        for token, extra in [
            ("valid", {"created_at": now.isoformat()}),
            ("expired", {"created_at": (now - timedelta(days=31)).isoformat()}),
            ("malformed", {"created_at": "not-a-date"}),
            ("explicit-expired", {"created_at": now.isoformat(), "expires_at": now-timedelta(seconds=2)}),
            ("deleted", {"created_at": now.isoformat(), "nickname": "Deleted"}),
        ]:
            await runtime.db.sessions.insert_one({"token": token, "nickname": "Player", **extra})
    run(setup())
    with TestClient(server.app) as client:
        assert client.get("/api/me", params={"session_token": "valid"}).status_code == 401
        assert client.get("/api/me", cookies={"session_token": "valid"}).status_code == 200
        assert client.get("/api/me", headers={"X-Session-Token": "valid"}).status_code == 200
        for token in ("expired", "malformed", "explicit-expired", "deleted"):
            assert client.get("/api/me", headers={"X-Session-Token": token}).status_code == 401
        assert client.post("/api/players/logout", cookies={"session_token": "valid"}).status_code == 200
        assert client.get("/api/me", headers={"X-Session-Token": "valid"}).status_code == 401
    async def create():
        response = Response()
        token = await dependencies._create_session("Player", response)
        doc = await runtime.db.sessions.find_one({"token":token})
        assert isinstance(doc["expires_at"], datetime)
        assert isinstance(doc["created_at"], datetime)
        assert "HttpOnly" in response.headers["set-cookie"]
        assert "SameSite=lax" in response.headers["set-cookie"]
    run(create())

def test_legacy_valid_migrates_to_bson_datetime(server):
    async def scenario():
        await seed(server)
        await runtime.db.sessions.insert_one({"token":"legacy", "nickname":"Player", "created_at":datetime.now(timezone.utc).isoformat()})
        assert await auth.authenticate_session(runtime.db,"legacy") == "Player"
        assert isinstance((await runtime.db.sessions.find_one({"token":"legacy"}))["expires_at"], datetime)
    run(scenario())

def test_admin_emergency_removed_and_role_boundaries(server):
    # Old route had no Depends; after patch it must not appear in routes, or OpenAPI.
    assert not any("emergency" in getattr(route, "path", "") for route in server.app.routes)
    async def scenario():
        await seed(server, "Normal")
        await seed(server, "Delegate", is_admin=True)
        await seed(server, "AnotherAdmin", is_admin=True)
        await seed(server, "limp4", is_admin=True)
        with pytest.raises(HTTPException) as exc:
            await admin.admin_reset_password(schemas.AdminResetPasswordRequest(nickname="AnotherAdmin"), "Delegate")
        assert exc.value.status_code == 403
        with pytest.raises(HTTPException) as exc:
            await admin.promote_to_admin(schemas.AdminPromoteRequest(nickname="Normal"), "Delegate")
        assert exc.value.status_code == 403
        result = await admin.admin_reset_password(schemas.AdminResetPasswordRequest(nickname="Normal"), "Delegate")
        assert len(result["new_password"]) >= 16
        doc = await dependencies._get_player("Normal")
        assert auth.verify_password(result["new_password"], doc["password_hash"])
        assert (await admin.promote_to_admin(schemas.AdminPromoteRequest(nickname="Normal"), "limp4"))["ok"]
    run(scenario())

def test_no_password_legacy_is_not_claimable(server):
    run(seed(server, "NoPassword"))
    password = "my-own-unverified-password"
    with TestClient(server.app) as client:
        response = client.post("/api/players/login", json={"nickname":"NoPassword","password":password})
        assert response.status_code == 401
    assert "password_hash" not in run(dependencies._get_player("NoPassword"))

def test_offline_indexes_and_atomic_purchase(server, monkeypatch):
    async def scenario():
        await seed(server)
        await runtime._ensure_indexes()
        indexes = await runtime.db.sessions.index_information()
        assert indexes["expires_at_1"]["expireAfterSeconds"] == 0
        assert (await runtime.db.active_games.index_information())["expires_at_1"]["expireAfterSeconds"] == 0
        original = dependencies._get_player
        gate = asyncio.Event()
        calls = 0
        async def delayed_read(nick):
            nonlocal calls
            result = await original(nick)
            calls += 1
            if calls <= 2:
                if calls == 2:
                    gate.set()
                await gate.wait()
            return result
        monkeypatch.setattr(progression_routes, "_get_player", delayed_read)
        # Both requests see pre-purchase state; only one atomic predicate can match.
        results = await asyncio.gather(*[progression_routes.purchase_item(schemas.PurchaseRequest(item_id="mine_skull"), "Player") for _ in range(2)], return_exceptions=True)
        assert sum(isinstance(x, dict) for x in results) == 1
        assert sum(isinstance(x, HTTPException) and x.status_code == 409 for x in results) == 1
        doc = await original("Player")
        assert doc["coins"] == 600
        assert doc["owned_items"] == ["mine_skull"]
    run(scenario())

def test_atomic_daily_claim(server, monkeypatch):
    async def scenario():
        state = progression._daily_blank_state(progression._daily_window_key())
        state["daily_active"] = ["play_1"]
        state["daily_progress"]["gamesPlayed"] = 1
        await seed(server, **state)
        original = dependencies._get_player
        gate = asyncio.Event()
        calls = 0
        async def delayed_read(nick):
            nonlocal calls
            result = await original(nick)
            calls += 1
            if calls <= 2:
                if calls == 2:
                    gate.set()
                await gate.wait()
            return result
        monkeypatch.setattr(progression_routes, "_get_player", delayed_read)
        results = await asyncio.gather(*[progression_routes.claim_daily(schemas.DailyClaimRequest(quest_id="play_1"), "Player") for _ in range(2)], return_exceptions=True)
        assert sum(isinstance(x, dict) for x in results) == 1
        assert sum(isinstance(x, HTTPException) and x.status_code == 409 for x in results) == 1
        doc = await original("Player")
        assert doc["coins"] == 1006
        assert doc["daily_claimed"]["play_1"] is True
    run(scenario())

def test_ranked_zero_rating_private_fields_not_returned(server):
    async def scenario():
        await seed(server, "Zero", rating=0, password_hash="private", friends=["private"])
        await seed(server, "Higher", rating=800, password_hash="private")
        assert dependencies._sanitize_player(await dependencies._get_player("Zero"))["rating"] == 0
        result = await scores.get_ranked_leaderboard(limit=10)
        assert [x["rating"] for x in result] == [800, 0]
        assert all("password_hash" not in x and "friends" not in x for x in result)
    run(scenario())


def test_operator_cli_bootstrap_and_explicit_rotation(server):
    from backend import admin_cli
    async def scenario():
        fake_password = "offline-root-test-password"
        assert await admin_cli.bootstrap_root(runtime.db, fake_password) == "created"
        root = await dependencies._get_player("limp4")
        assert root["is_admin"] is True
        assert root["player_num"] == 0
        assert auth.verify_password(fake_password, root["password_hash"])
        with pytest.raises(admin_cli.AdminCliError):
            await admin_cli.bootstrap_root(runtime.db, "unexpected-test-password")
        response = Response()
        token = await dependencies._create_session("limp4", response)
        assert await admin_cli.bootstrap_root(runtime.db, "rotated-test-password", rotate=True) == "rotated"
        assert await auth.authenticate_session(runtime.db, token) is None
        assert auth.verify_password("rotated-test-password", (await dependencies._get_player("limp4"))["password_hash"])
    run(scenario())

def test_legacy_player_numbers_allocate_without_overwrite(server):
    async def scenario():
        await seed(server, "Existing", player_num=900)
        await seed(server, "Missing", player_num=None, player_uuid=None)
        numbers = await asyncio.gather(*[dependencies._next_player_num() for _ in range(5)])
        assert sorted(numbers) == list(range(901, 906))
        missing = await dependencies._get_player("Missing")
        one, two = await asyncio.gather(dependencies._ensure_player_ids(missing), dependencies._ensure_player_ids(missing))
        assert one["player_num"] == two["player_num"] and one["player_num"] > 905
        assert one["player_uuid"] == two["player_uuid"]
        assert (await dependencies._get_player("Existing"))["player_num"] == 900
    run(scenario())

def test_daily_rollover_stale_snapshot_does_not_reset_new_reward(server):
    async def scenario():
        await seed(server, daily_window="old-window", daily_progress={"gamesPlayed":4}, daily_claimed={})
        snapshot = await dependencies._get_player("Player")
        reset = await rewards._ensure_daily_window(snapshot)
        await runtime.db.players.update_one({"nickname_lower":"player"}, {"$set":{"daily_progress.gamesPlayed":1, "daily_claimed.play_1":True}})
        winner = await rewards._ensure_daily_window(snapshot)
        assert winner["daily_window"] == reset["daily_window"]
        assert winner["daily_claimed"]["play_1"] is True
        assert winner["daily_progress"]["gamesPlayed"] == 1
    run(scenario())

def test_public_profile_and_me_hide_internal_receipts(server):
    async def scenario():
        await seed(server, settled_games={"opaque_id":{"secret":"private"}}, session_hash="private", friends=["private"])
        player = await dependencies._get_player("Player")
        sanitized = dependencies._sanitize_player(player)
        public = await accounts.get_player_public("Player")
        assert "settled_games" not in sanitized and "session_hash" not in sanitized
        assert "settled_games" not in public and "friends" not in public
        assert public["nickname"] == "Player"
    run(scenario())

def test_local_mongo_does_not_enable_tls_by_default(server):
    from backend.core.database import mongo_client_options
    assert mongo_client_options("mongodb://localhost:27017") == {}
    assert "tlsCAFile" in mongo_client_options("mongodb://localhost:27017/?tls=true")
    assert "tlsCAFile" in mongo_client_options("mongodb+srv://example.invalid")


def test_admin_db_check_with_disposable_db(server):
    async def perform():
        await seed(server, nickname="limp4", is_admin=True)
        result = await admin.admin_db_check("limp4")
        assert result["status"] == "healthy"
        assert result["db_size"] == "unknown"
        assert result["collection_stats"]["players"] == 1
    run(perform())


def test_private_api_responses_are_not_cached(server):
    with TestClient(server.app) as client:
        response = client.get("/api/health")
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store"
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["Referrer-Policy"] == "no-referrer"
