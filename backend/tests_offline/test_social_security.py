"""Friend privacy regressions; use private in-memory fixture, never real data."""
import asyncio

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

from backend.core import runtime
from backend.routes import social


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def db(monkeypatch):
    database = AsyncMongoMockClient()["social_security_offline"]
    monkeypatch.setattr(runtime, "db", database)
    async def seed():
        await database.players.insert_many([
            {"nickname": "Alice", "nickname_lower": "alice", "rating": 500},
            {"nickname": "Bob", "nickname_lower": "bob", "rating": 900,
             "coins": 123, "email": "bob@example.invalid", "email_lower": "bob@example.invalid",
             "password_hash": "mock-hash", "session_token": "mock-token",
             "password_reset_hash": "mock-reset", "friend_requests_pending": ["Charlie"],
             "private_game_progress": {"test": 1}},
            {"nickname": "Charlie", "nickname_lower": "charlie", "rating": 800},
        ])
    run(seed())
    return database


def test_reject_arbitrary_and_self_accept_without_writing(db):
    async def scenario():
        for target in ("Bob", "ALICE", "Unknown"):
            with pytest.raises(HTTPException) as exc:
                await social.accept_friend_request({"nickname": target}, "Alice")
            assert exc.value.status_code in {400, 404, 409}
        for name in ("alice", "bob"):
            p = await db.players.find_one({"nickname_lower": name})
            assert not p.get("friends")
        assert await social.get_friends("Alice") == {"friends": []}
    run(scenario())


def test_one_sided_pending_record_cannot_be_accepted(db):
    async def scenario():
        await db.players.update_one({"nickname_lower": "alice"}, {"$set": {"friend_requests_pending": ["Bob"]}})
        with pytest.raises(HTTPException) as exc:
            await social.accept_friend_request({"nickname": "bOB"}, "Alice")
        assert exc.value.status_code == 409
        assert not (await db.players.find_one({"nickname_lower": "alice"})).get("friends")
    run(scenario())


def test_real_request_accept_public_fields_only_and_remove(db):
    async def scenario():
        assert await social.send_friend_request({"nickname": "aLiCe"}, "Bob") == {"ok": True}
        assert await social.accept_friend_request({"nickname": "bOb"}, "Alice") == {"ok": True}
        a = await db.players.find_one({"nickname_lower": "alice"})
        b = await db.players.find_one({"nickname_lower": "bob"})
        assert a["friends"] == ["Bob"] and b["friends"] == ["Alice"]
        assert not a["friend_requests_pending"] and not b["friend_requests_sent"]
        friend = (await social.get_friends("Alice"))["friends"][0]
        assert friend["nickname"] == "Bob" and friend["rating"] == 900
        for field in ("email", "email_lower", "password_hash", "session_token", "coins",
                      "password_reset_hash", "friend_requests_pending", "private_game_progress"):
            assert field not in friend
        assert (await social.accept_friend_request({"nickname": "Bob"}, "Alice"))["already_friend"]
        await social.remove_friend({"nickname": "bOB"}, "Alice")
        assert (await social.get_friends("Alice"))["friends"] == []
        assert (await social.get_friends("Bob"))["friends"] == []
    run(scenario())


def test_reciprocal_requests_accept_and_rejection_cancels(db):
    async def scenario():
        await social.send_friend_request({"nickname": "BOB"}, "Alice")
        await social.reject_friend_request({"nickname": "ALICE"}, "Bob")
        with pytest.raises(HTTPException):
            await social.accept_friend_request({"nickname": "Alice"}, "Bob")
        await social.send_friend_request({"nickname": "Bob"}, "Alice")
        result = await social.send_friend_request({"nickname": "Alice"}, "Bob")
        assert result["auto_accepted"]
        assert (await social.get_friends("Alice"))["friends"][0]["nickname"] == "Bob"
    run(scenario())


def test_legacy_unilateral_or_duplicate_records_not_exposed(db):
    async def scenario():
        await db.players.update_one({"nickname_lower": "alice"}, {"$set": {"friends": ["Bob", "bOB"]}})
        assert (await social.get_friends("Alice"))["friends"] == []
        await db.players.update_one({"nickname_lower": "bob"}, {"$set": {"friends": ["ALICE"]}})
        assert len((await social.get_friends("Alice"))["friends"]) == 1
    run(scenario())
