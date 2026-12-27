"""Short-lived, single-use authorizations for changing an account password.

A confirmation is bound to the exact authenticated session, immutable player
UUID and credential version. The old password and email code are never stored
in the grant or submitted again during final password change.
"""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from pymongo import ReturnDocument

from backend.core.auth import credential_version

GRANT_LIFETIME = timedelta(minutes=5)


def session_digest(token):
    if not isinstance(token, str) or not token or len(token) > 128:
        raise HTTPException(401, "Account authentication required.")
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def subject(player, token):
    if not player or not player.get("player_uuid") or credential_version(player) < 0:
        raise HTTPException(401, "Account authentication required.")
    return {"nickname_lower": player["nickname_lower"], "player_uuid": player["player_uuid"],
            "auth_version": credential_version(player), "session_digest": session_digest(token)}


async def issue_grant(db, player, token):
    confirmation_id = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    await db.password_change_grants.insert_one({"_id": confirmation_id, **subject(player, token),
        "created_at": now, "expires_at": now + GRANT_LIFETIME, "consumed_at": None})
    return {"confirmation_id": confirmation_id, "expires_in": int(GRANT_LIFETIME.total_seconds())}


async def consume_grant(db, confirmation_id, player, token):
    now = datetime.now(timezone.utc)
    grant = await db.password_change_grants.find_one_and_update(
        {"_id": confirmation_id, **subject(player, token), "expires_at": {"$gt": now}, "consumed_at": None},
        {"$set": {"consumed_at": now}}, return_document=ReturnDocument.BEFORE)
    if not grant:
        raise HTTPException(400, "Confirmation expired or invalid. Confirm your identity again.")
    return grant
