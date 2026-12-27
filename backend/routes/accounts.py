"""Account, session and player-profile endpoints."""
import uuid
from backend.core.auth import authenticate_session, credential_version, credential_selector, hash_password as _hash_password, validate_password as _validate_password, verify_password as _verify_password, password_needs_upgrade
from backend.core.dependencies import ROOT_ADMIN_NICK_LOWER, _create_session, _ensure_player_ids, _get_player, _is_admin_nick, _next_player_num, _public_player, _private_player, _sanitize_player, _validate_nick, require_session
from backend.models.schemas import (ChangePasswordRequest, LoginRequest, RegisterRequest, EmailChallengeRequest, VerifyEmailRequest, BindEmailRequest, ForgotPasswordRequest, ResetPasswordRequest, StartPasswordChangeRequest, FinishPasswordChangeRequest)
from backend.services import email_auth, password_change
from backend.services.catalogs import STARTER_COINS
from backend.services.progression import _league_for_rating
from backend.services.rewards import _ach_recheck_and_persist
from datetime import datetime, timezone
from fastapi import APIRouter, BackgroundTasks, Cookie, Depends, Path as FPath, HTTPException, Header, Query, Request, Response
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


@router.get("/auth/config")
async def auth_config():
    config = email_auth.settings()
    return {"email_enabled": config.enabled, "email_required": config.required}


async def _new_player(nick, password_hash, email=None):
    try:
        await runtime.db.players.create_index("nickname_lower", unique=True)
    except Exception:
        raise HTTPException(503, "Account registration temporarily unavailable.") from None
    doc = {
        "player_uuid": str(uuid.uuid4()),
        "player_num": await _next_player_num(),
        "nickname": nick,
        "nickname_lower": nick.lower(),
        "password_hash": password_hash,
        "auth_version": 0,
        "is_admin": False,
        "coins": STARTER_COINS,
        "owned_items": [],
        "rating": 500,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "onboarding_done": False,
    }
    if email:
        doc.update(email_normalized=email, email_verified=True, email_verified_at=datetime.now(timezone.utc))
    try:
        await runtime.db.players.insert_one(doc)
    except DuplicateKeyError:
        raise HTTPException(409, "Account details unavailable.") from None
    return doc


def _check_reserved(nick):
    if _is_admin_nick(nick) or nick.lower() == ROOT_ADMIN_NICK_LOWER:
        raise HTTPException(403, "This nickname is reserved.")


@router.post("/players/register")
@runtime.limiter.limit("5/minute;20/hour")
async def register_player(request: Request, payload: RegisterRequest, response: Response, background_tasks: BackgroundTasks):
    nick = _validate_nick(payload.nickname)
    _validate_password(payload.password)
    _check_reserved(nick)
    if await _get_player(nick):
        raise HTTPException(409, "Nickname already taken.")
    config = email_auth.settings()
    if config.required:
        config = email_auth.require_enabled()
        email = email_auth.normalize_email(payload.email)
        await email_auth.ensure_email_index(runtime.db)
        taken = bool(await runtime.db.players.find_one({"email_normalized": email, "email_verified": True}, {"_id": 1}))
        pending_hash = _hash_password(payload.password)
        challenge_id = await email_auth.issue_challenge(runtime.db, config, purpose="register", email=email,
            fields={"nickname": nick, "password_hash": pending_hash} if not taken else {},
            decoy=taken, background_tasks=background_tasks)
        return {"verification_required": True, "challenge_id": challenge_id}
    if payload.email:
        raise HTTPException(503, "Email service is not configured.")
    doc = await _new_player(nick, _hash_password(payload.password))
    token = await _create_session(nick, response, version=0, player_uuid=doc["player_uuid"])
    return {"player": _private_player(doc), "token": token}


@router.post("/players/login")
@runtime.limiter.limit("10/minute")
async def login_player(request: Request, payload: LoginRequest, response: Response):
    identity = (payload.email or payload.nickname or "").strip()
    if payload.email or "@" in identity:
        try:
            email = email_auth.normalize_email(identity)
        except HTTPException:
            raise HTTPException(401, "Invalid credentials.") from None
        matches = await runtime.db.players.find({"email_normalized": email, "email_verified": True}, {"_id": 0}).limit(2).to_list(length=2)
        player = matches[0] if len(matches) == 1 else None
    else:
        player = await _get_player(identity)
    if not player:
        raise HTTPException(401, "Invalid credentials.")
    stored = player.get("password_hash")
    if not _verify_password(payload.password, stored):
        raise HTTPException(401, "Invalid credentials.")
    version = credential_version(player)
    previous_uuid = player.get("player_uuid")
    player = await _ensure_player_ids(player)
    if (not player or credential_version(player) != version or player.get("password_hash") != stored
            or (previous_uuid and player.get("player_uuid") != previous_uuid)):
        raise HTTPException(401, "Invalid credentials.")
    if password_needs_upgrade(stored):
        new_hash = _hash_password(payload.password)
        await runtime.db.players.update_one(
            {"nickname_lower": player["nickname_lower"], "password_hash": stored, **credential_selector(version)},
            {"$set": {"password_hash": new_hash}}
        )
    token = await _create_session(player["nickname"], response, version=version, player_uuid=player["player_uuid"])
    return {"player": _private_player(player), "token": token}


@router.post("/players/email/bind")
@runtime.limiter.limit("5/minute;20/hour")
async def bind_email(request: Request, payload: BindEmailRequest, background_tasks: BackgroundTasks, nick: str = Depends(require_session)):
    config = email_auth.require_enabled()
    email = email_auth.normalize_email(payload.email)
    player = await _get_player(nick)
    if not player or not _verify_password(payload.password, player.get("password_hash")):
        raise HTTPException(401, "Invalid credentials.")
    if player.get("email_verified") is True:
        raise HTTPException(409, "Email is already verified.")
    await email_auth.ensure_email_index(runtime.db)
    taken = bool(await runtime.db.players.find_one({"email_normalized": email, "email_verified": True}, {"_id": 1}))
    version = credential_version(player)
    player = await _ensure_player_ids(player)
    if not player or credential_version(player) != version:
        raise HTTPException(401, "Account credentials changed.")
    challenge_id = await email_auth.issue_challenge(runtime.db, config, purpose="bind", email=email,
        fields={"nickname": player["nickname"], "player_uuid": player["player_uuid"],
                "auth_version": version}, decoy=taken, background_tasks=background_tasks)
    return {"verification_required": True, "challenge_id": challenge_id}


@router.post("/players/verify-email")
@runtime.limiter.limit("15/minute")
async def verify_email(request: Request, payload: VerifyEmailRequest, response: Response,
    x_session_token: Optional[str] = Header(default=None, alias="X-Session-Token"),
    session_token: Optional[str] = Cookie(default=None, alias="session_token")):
    config = email_auth.require_enabled()
    await email_auth.ensure_email_index(runtime.db)
    db = runtime.db
    # Binding changes an existing account; require its authenticated session
    # again when validating the code. Registration needs no prior session.
    pending = await db.email_challenges.find_one({"_id": payload.challenge_id}, {"purpose": 1, "target.nickname": 1})
    if pending and pending.get("purpose") == "bind":
        member = await authenticate_session(db, x_session_token or session_token)
        if not member or member.lower() != str((pending.get("target") or {}).get("nickname", "")).lower():
            raise HTTPException(401, "Account authentication required.")
    challenge = await email_auth.consume_challenge(db, config, payload.challenge_id, payload.code, ["register", "bind"])
    target = challenge["target"]
    email = challenge["email_normalized"]
    if challenge["purpose"] == "register":
        nick = _validate_nick(target["nickname"])
        _check_reserved(nick)
        doc = await _new_player(nick, target["password_hash"], email)
        token = await _create_session(nick, response, version=0, player_uuid=doc["player_uuid"])
        return {"player": _private_player(doc), "token": token, "verified": True}
    try:
        result = await db.players.update_one(
            {"player_uuid": target["player_uuid"], "nickname_lower": target["nickname"].lower(),
             "email_verified": {"$ne": True}, **credential_selector(target["auth_version"])},
            {"$set": {"email_normalized": email, "email_verified": True, "email_verified_at": datetime.now(timezone.utc)}})
    except DuplicateKeyError:
        raise HTTPException(409, "Account details unavailable.") from None
    if not result.matched_count:
        raise HTTPException(409, "Account changed. Start email verification again.")
    return {"player": _private_player(await _get_player(target["nickname"])), "verified": True}


@router.post("/players/resend-code")
@runtime.limiter.limit("5/minute;20/hour")
async def resend_code(request: Request, payload: EmailChallengeRequest,
    x_session_token: Optional[str] = Header(default=None, alias="X-Session-Token"),
    session_token: Optional[str] = Cookie(default=None, alias="session_token")):
    config = email_auth.require_enabled()
    pending = await runtime.db.email_challenges.find_one({"_id": payload.challenge_id}, {"purpose": 1, "target": 1})
    if pending and pending.get("purpose") == "change_password":
        token = x_session_token or session_token
        nick = await authenticate_session(runtime.db, token)
        if not nick:
            raise HTTPException(401, "Account authentication required.")
        player = await _get_player(nick)
        _check_password_change_target(pending, player, token)
    await email_auth.resend_challenge(runtime.db, config, payload.challenge_id)
    return {"ok": True}


@router.post("/players/password/forgot")
@runtime.limiter.limit("5/minute;20/hour")
async def forgot_password(request: Request, payload: ForgotPasswordRequest, background_tasks: BackgroundTasks):
    config = email_auth.require_enabled()
    email = email_auth.normalize_email(payload.email)
    db = runtime.db
    await email_auth.ensure_email_index(db)
    player = await db.players.find_one({"email_normalized": email, "email_verified": True}, {"_id": 0})
    if player:
        player = await _ensure_player_ids(player)
    target = ({"nickname": player["nickname"], "player_uuid": player["player_uuid"],
               "auth_version": credential_version(player)} if player else {})
    challenge_id = await email_auth.issue_challenge(db, config, purpose="reset", email=email,
        fields=target, decoy=not bool(player), generic=True, background_tasks=background_tasks)
    return {"ok": True, "challenge_id": challenge_id}


@router.post("/players/password/reset")
@runtime.limiter.limit("15/minute")
async def reset_password(request: Request, payload: ResetPasswordRequest):
    config = email_auth.require_enabled()
    _validate_password(payload.new_password)
    db = runtime.db
    challenge = await email_auth.consume_challenge(db, config, payload.challenge_id, payload.code, ["reset"])
    target = challenge["target"]
    result = await db.players.update_one(
        {"player_uuid": target["player_uuid"], "nickname_lower": target["nickname"].lower(),
         "email_normalized": challenge["email_normalized"], "email_verified": True,
         **credential_selector(target["auth_version"])},
        {"$set": {"password_hash": _hash_password(payload.new_password)}, "$inc": {"auth_version": 1}})
    if not result.matched_count:
        raise HTTPException(400, "Invalid or expired confirmation code.")
    await db.sessions.delete_many({"nickname": target["nickname"]})
    return {"ok": True}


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


async def _password_change_actor(nick, token):
    if await authenticate_session(runtime.db, token) != nick:
        raise HTTPException(401, "Account authentication required.")
    player = await _get_player(nick)
    if not player:
        raise HTTPException(404, "Player not found.")
    player = await _ensure_player_ids(player)
    if not player or await authenticate_session(runtime.db, token) != nick:
        raise HTTPException(401, "Account credentials changed.")
    return player


def _check_password_change_target(pending, player, token):
    subject = password_change.subject(player, token)
    target = pending.get("target") or {}
    if any(target.get(key) != value for key, value in subject.items()):
        raise HTTPException(401, "Account authentication required.")


async def _rotate_password(player, new_password, response):
    _validate_password(new_password)
    nick = player["nickname"]
    version = credential_version(player)
    result = await runtime.db.players.update_one(
        {"nickname_lower": player["nickname_lower"], "player_uuid": player["player_uuid"],
         "password_hash": player.get("password_hash"), **credential_selector(version)},
        {"$set": {"password_hash": _hash_password(new_password)}, "$inc": {"auth_version": 1}},
    )
    if not result.matched_count:
        raise HTTPException(409, "Account changed. Please sign in again.")
    await runtime.db.sessions.delete_many({"nickname": nick})
    new_token = await _create_session(nick, response, version=version + 1, player_uuid=player["player_uuid"])
    return {"ok": True, "token": new_token}


@router.post("/players/change-password/start")
@runtime.limiter.limit("5/minute;20/hour")
async def start_password_change(request: Request, payload: StartPasswordChangeRequest,
    nick: str = Depends(require_session),
    x_session_token: Optional[str] = Header(default=None, alias="X-Session-Token"),
    session_token: Optional[str] = Cookie(default=None, alias="session_token")):
    token = x_session_token or session_token
    player = await _password_change_actor(nick, token)
    if not _verify_password(payload.old_password, player.get("password_hash")):
        raise HTTPException(401, "Old password incorrect.")
    return await password_change.issue_grant(runtime.db, player, token)


@router.post("/players/change-password/email")
@runtime.limiter.limit("5/minute;20/hour")
async def start_password_change_email(request: Request, background_tasks: BackgroundTasks,
    nick: str = Depends(require_session),
    x_session_token: Optional[str] = Header(default=None, alias="X-Session-Token"),
    session_token: Optional[str] = Cookie(default=None, alias="session_token")):
    token = x_session_token or session_token
    player = await _password_change_actor(nick, token)
    if player.get("email_verified") is not True or not player.get("email_normalized"):
        raise HTTPException(403, "Verified email required.")
    config = email_auth.require_enabled()
    challenge = await email_auth.issue_challenge(
        runtime.db, config, purpose="change_password", email=player["email_normalized"],
        fields=password_change.subject(player, token), background_tasks=background_tasks)
    return {"verification_required": True, "challenge_id": challenge}


@router.post("/players/change-password/verify-code")
@runtime.limiter.limit("15/minute;45/hour")
async def verify_password_change_code(request: Request, payload: VerifyEmailRequest,
    nick: str = Depends(require_session),
    x_session_token: Optional[str] = Header(default=None, alias="X-Session-Token"),
    session_token: Optional[str] = Cookie(default=None, alias="session_token")):
    token = x_session_token or session_token
    player = await _password_change_actor(nick, token)
    pending = await runtime.db.email_challenges.find_one({"_id": payload.challenge_id, "purpose": "change_password"})
    if not pending or pending.get("consumed_at") is not None:
        raise HTTPException(400, "Invalid or expired confirmation code.")
    _check_password_change_target(pending, player, token)
    if player.get("email_verified") is not True or pending.get("email_normalized") != player.get("email_normalized"):
        raise HTTPException(403, "Verified email required.")
    config = email_auth.require_enabled()
    await email_auth.consume_challenge(runtime.db, config, payload.challenge_id, payload.code, ["change_password"])
    return await password_change.issue_grant(runtime.db, player, token)


@router.post("/players/change-password/finish")
@runtime.limiter.limit("5/minute;20/hour")
async def finish_password_change(request: Request, payload: FinishPasswordChangeRequest, response: Response,
    nick: str = Depends(require_session),
    x_session_token: Optional[str] = Header(default=None, alias="X-Session-Token"),
    session_token: Optional[str] = Cookie(default=None, alias="session_token")):
    token = x_session_token or session_token
    player = await _password_change_actor(nick, token)
    if payload.new_password != payload.confirm_password:
        raise HTTPException(422, "Passwords do not match.")
    _validate_password(payload.new_password)
    await password_change.consume_grant(runtime.db, payload.confirmation_id, player, token)
    return await _rotate_password(player, payload.new_password, response)


@router.post("/players/change-password")
@runtime.limiter.limit("5/minute;20/hour")
async def change_password(request: Request, payload: ChangePasswordRequest, response: Response,
    nick: str = Depends(require_session),
    x_session_token: Optional[str] = Header(default=None, alias="X-Session-Token"),
    session_token: Optional[str] = Cookie(default=None, alias="session_token")):
    # Preserve the older client's authenticated, one-shot route.
    player = await _password_change_actor(nick, x_session_token or session_token)
    if not _verify_password(payload.old_password, player.get("password_hash")):
        raise HTTPException(401, "Old password incorrect.")
    return await _rotate_password(player, payload.new_password, response)


@router.get("/me")
async def me(nick: str = Depends(require_session)):
    new_unlocked = await _ach_recheck_and_persist(nick, visit_at=datetime.now(timezone.utc))
    player = await _get_player(nick)
    player = await _ensure_player_ids(player)
    out = _private_player(player)
    out["new_unlocked"] = new_unlocked or []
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
