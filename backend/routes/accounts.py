"""Account, session and player-profile endpoints."""
import uuid
from backend.core.auth import hash_password as _hash_password, validate_password as _validate_password, verify_password as _verify_password, password_needs_upgrade
from backend.core.dependencies import ROOT_ADMIN_NICK_LOWER, _create_session, _ensure_player_ids, _get_player, _is_admin_nick, _next_player_num, _public_player, _sanitize_player, _validate_nick, require_session
from backend.models.schemas import ChangePasswordRequest, LoginRequest, RegisterRequest
from backend.services.catalogs import STARTER_COINS
from backend.services.progression import _league_for_rating
from backend.services.rewards import _ach_recheck_and_persist
from datetime import datetime, timezone
from fastapi import APIRouter, Cookie, Depends, Path as FPath, HTTPException, Header, Query, Request, Response
from pymongo.errors import DuplicateKeyError
from typing import Optional
from backend.core import runtime


router = APIRouter()


@router.get("/players/check")
async def check_nickname(nickname: str = Query(..., min_length=1, max_length=30)):
    try:
        _validate_nick(nickname)
    except HTTPException:
        return {"available": False, "valid": False, "reason": "invalid_format"}
    existing = await _get_player(nickname)
    return {
        "available": existing is None,
        "valid": True,
        "is_admin_nick": _is_admin_nick(nickname),
        "reason": "taken" if existing else "ok",
    }


@router.post("/players/register")
@runtime.limiter.limit("5/minute")
async def register_player(request: Request, payload: RegisterRequest, response: Response):
    nick = _validate_nick(payload.nickname)
    _validate_password(payload.password)
    if _is_admin_nick(nick) or (nick or "").lower() == ROOT_ADMIN_NICK_LOWER:
        raise HTTPException(status_code=403, detail="This nickname is reserved.")
    if await _get_player(nick):
        raise HTTPException(status_code=409, detail=f"Nickname '{nick}' is already taken.")
    doc = {
        "player_uuid": str(uuid.uuid4()),
        "player_num": await _next_player_num(),
        "nickname": nick,
        "nickname_lower": nick.lower(),
        "password_hash": _hash_password(payload.password),
        "is_admin": False,
        "coins": STARTER_COINS,
        "owned_items": [],
        "rating": 500,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "onboarding_done": False,
    }
    try:
        await runtime.db.players.insert_one(doc)
    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail="Nickname already taken.")
    token = await _create_session(nick, response)
    return {"player": _sanitize_player(doc), "token": token}


@router.post("/players/login")
@runtime.limiter.limit("10/minute")
async def login_player(request: Request, payload: LoginRequest, response: Response):
    player = await _get_player(payload.nickname)
    if not player:
        raise HTTPException(status_code=401, detail="Invalid credentials.")
    stored = player.get("password_hash")
    if not _verify_password(payload.password, stored):
        raise HTTPException(status_code=401, detail="Invalid credentials.")
    player = await _ensure_player_ids(player)
    if password_needs_upgrade(stored):
        new_hash = _hash_password(payload.password)
        await runtime.db.players.update_one(
            {"nickname_lower": player["nickname_lower"], "password_hash": stored},
            {"$set": {"password_hash": new_hash}}
        )
    token = await _create_session(player["nickname"], response)
    return {"player": _sanitize_player(player), "token": token}


@router.post("/players/logout")
async def logout_player(
    x_session_token: Optional[str] = Header(default=None, alias="X-Session-Token"),
    session_token: Optional[str] = Cookie(default=None, alias="session_token"),
    response: Response = None
):
    token = x_session_token or session_token
    if token:
        await runtime.db.sessions.delete_one({"token": token})
    if response:
        response.delete_cookie(key="session_token", httponly=True, secure=runtime.COOKIE_SECURE, samesite=runtime.COOKIE_SAMESITE)
    return {"ok": True}


@router.post("/players/onboarding-done")
async def mark_onboarding_done(nick: str = Depends(require_session)):
    """Mark onboarding as done for the current player."""
    await runtime.db.players.update_one(
        {"nickname_lower": nick.lower()},
        {"$set": {"onboarding_done": True}}
    )
    return {"ok": True}


@router.post("/players/change-password")
async def change_password(payload: ChangePasswordRequest, nick: str = Depends(require_session), response: Response = None):
    player = await _get_player(nick)
    if not player:
        raise HTTPException(status_code=404, detail="Player not found.")
    if not _verify_password(payload.old_password, player.get("password_hash", "")):
        raise HTTPException(status_code=401, detail="Old password incorrect.")
    _validate_password(payload.new_password)
    await runtime.db.players.update_one(
        {"nickname_lower": player["nickname_lower"]},
        {"$set": {"password_hash": _hash_password(payload.new_password)}},
    )
    # Invalidate other sessions
    await runtime.db.sessions.delete_many({"nickname": nick})
    new_token = await _create_session(nick, response)
    return {"ok": True, "token": new_token}


@router.get("/me")
async def me(nick: str = Depends(require_session)):
    await _ach_recheck_and_persist(nick)
    player = await _get_player(nick)
    player = await _ensure_player_ids(player)
    out = _sanitize_player(player)
    try:
        rating = max(0, int(out.get("rating", 500) if out.get("rating") is not None else 500))
        place = (await runtime.db.players.count_documents({"rating": {"$gt": rating}})) + 1
        out["league"] = "top500" if (place <= 500 and rating > 10000) else _league_for_rating(rating)
        out["ranked_place"] = int(place) if place <= 500 else None
    except Exception:
        out["league"] = _league_for_rating(max(0, int(out.get("rating", 500) if out.get("rating") is not None else 500)))
        out["ranked_place"] = None
    return out


@router.get("/players/{nickname}")
async def get_player_public(nickname: str):
    doc = await _get_player(nickname)
    if not doc:
        raise HTTPException(status_code=404, detail="Player not found.")
    return _public_player(doc)


@router.get("/players/by-num/{player_num}")
async def get_player_by_num(player_num: int = FPath(..., ge=0, le=2000000)):
    pn = int(player_num)
    doc = await runtime.db.players.find_one({"player_num": pn}, {"_id": 0})
    if not doc:
        doc = await runtime.db.players.find_one({"player_num_prev": pn}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Player not found.")
    doc = await _ensure_player_ids(doc)
    return _public_player(doc)
