"""Authentication, player queries and shared route dependencies."""
import re
import uuid
from backend.core.auth import authenticate_session, create_session
from backend.core.database import next_player_num
from backend.services.catalogs import STARTER_COINS
from datetime import datetime, timezone
from fastapi import Cookie, HTTPException, Header, Response
from typing import Optional
from backend.core import runtime


ADMIN_NICKS = {"limp4"}


ROOT_ADMIN_NICK_LOWER = "limp4"


NICK_PATTERN = re.compile(r"^[\w\-]{3,20}$", re.UNICODE)


def _validate_nick(nick: str) -> str:
    if not NICK_PATTERN.match(nick or ""):
        raise HTTPException(status_code=422, detail="Nickname must be 3-20 characters (letters from any alphabet, digits, _, -).")
    return nick


async def _get_player(nick: str):
    matches = await runtime.db.players.find({"nickname_lower": (nick or "").lower()}, {"_id": 0}).limit(2).to_list(length=2)
    return matches[0] if len(matches) == 1 else None


async def _next_player_num() -> int:
    return await next_player_num(runtime.db)


async def _ensure_player_ids(player: dict) -> dict:
    if not player:
        return player
    nickname = player.get("nickname_lower")
    if not player.get("player_uuid"):
        await runtime.db.players.update_one({"nickname_lower": nickname, "player_uuid": player.get("player_uuid")},
                                    {"$set": {"player_uuid": str(uuid.uuid4())}})
    if player.get("player_num") is None:
        await runtime.db.players.update_one({"nickname_lower": nickname, "player_num": None},
                                    {"$set": {"player_num": await _next_player_num()}})
    return await _get_player(nickname)


def _is_admin_nick(nick: str) -> bool:
    return (nick or "").lower() in ADMIN_NICKS


def _is_root_admin(nick: str) -> bool:
    return (nick or "").lower() == ROOT_ADMIN_NICK_LOWER


def _sanitize_player(doc: dict) -> dict:
    if not doc: return None
    # Explicit account-response fields prevent future auth metadata from
    # appearing in profile, shop, daily, or administrative response payloads.
    allowed = ("nickname", "player_uuid", "player_num", "player_num_prev", "coins", "owned_items",
               "rating", "onboarding_done", "is_admin", "created_at", "friends",
               "friend_requests_pending", "friend_requests_sent", "campaign_progress",
               "daily_window", "daily_active", "daily_progress", "daily_claimed",
               "achievements_unlocked", "achievements_stats", "hidden_ranked",
               "hidden_ranked_rating", "league", "ranked_place")
    doc = {key: doc[key] for key in allowed if key in doc}
    doc.setdefault("player_uuid", None)
    doc.setdefault("player_num", None)
    doc.setdefault("coins", STARTER_COINS)
    doc.setdefault("owned_items", [])
    doc.setdefault("rating", 500)
    doc.setdefault("onboarding_done", False)
    try:
        doc["rating"] = max(0, int(doc.get("rating", 500) if doc.get("rating") is not None else 500))
    except Exception:
        doc["rating"] = 500
    return doc


def _private_player(doc: dict) -> dict:
    player = _sanitize_player(doc)
    if not player:
        return player
    verified = doc.get("email_verified") is True
    player["email_verified"] = verified
    player["email"] = doc.get("email_normalized") if verified else None
    return player


def _public_player(doc: dict) -> dict:
    player = _sanitize_player(doc)
    public = ("nickname", "player_uuid", "player_num", "is_admin", "rating", "owned_items",
              "league", "ranked_place")
    return {key: player[key] for key in public if key in player}


def _parse_iso_to_epoch_seconds(v: Optional[str]) -> Optional[int]:
    if not v:
        return None
    try:
        dt = datetime.fromisoformat(v.replace('Z', '+00:00'))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp())
    except Exception:
        return None


async def _create_session(nick: str, response: Response, *, version=None, player_uuid=None) -> str:
    return await create_session(runtime.db, nick, response, secure=runtime.COOKIE_SECURE, same_site=runtime.COOKIE_SAMESITE, version=version, player_uuid=player_uuid)


async def require_session(
    x_session_token: Optional[str] = Header(default=None, alias="X-Session-Token"),
    session_token: Optional[str] = Cookie(default=None, alias="session_token"),
) -> str:
    token = x_session_token or session_token
    if not token:
        raise HTTPException(status_code=401, detail="Missing session token.")
    nickname = await authenticate_session(runtime.db, token)
    if not nickname:
        raise HTTPException(status_code=401, detail="Invalid or expired session.")
    return nickname


async def _require_admin(nick: str):
    me_player = await _get_player(nick)
    if not me_player or me_player.get("is_admin") is not True:
        raise HTTPException(status_code=403, detail="Admin privileges required.")
    return me_player


async def _nick_from_token(token: str) -> Optional[str]:
    return await authenticate_session(runtime.db, token)
