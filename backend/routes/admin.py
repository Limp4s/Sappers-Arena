"""Role-restricted administrator endpoints."""
from backend.core.auth import generate_random_password as _generate_random_password, hash_password as _hash_password
from backend.core.dependencies import ROOT_ADMIN_NICK_LOWER, _ensure_player_ids, _get_player, _is_admin_nick, _is_root_admin, _require_admin, _sanitize_player, require_session
from backend.models.schemas import AdminHideRankedRequest, AdminPromoteRequest, AdminResetAchievementsRequest, AdminResetPasswordRequest
from backend.multiplayer.state import ACTIVE_GAMES
from backend.services.progression import _ach_get, _ach_should_unlock, _compute_rating_delta
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Query
from typing import Any, Dict
from backend.core import runtime
from backend.services.rewards import _ach_recheck_and_persist


router = APIRouter()


@router.post("/admin/promote")
async def promote_to_admin(payload: AdminPromoteRequest, nick: str = Depends(require_session)):
    await _require_admin(nick)
    if not _is_root_admin(nick):
        raise HTTPException(status_code=403, detail="Only the root admin can promote admins.")
    target = await _get_player(payload.nickname)
    if not target:
        raise HTTPException(status_code=404, detail="Target player not found.")
    await runtime.db.players.update_one({"nickname_lower": target["nickname_lower"]}, {"$set": {"is_admin": True}})
    updated = await _get_player(payload.nickname)
    return {"ok": True, "player": _sanitize_player(updated)}


@router.post("/admin/player/reset")
async def admin_reset_player(payload: AdminResetAchievementsRequest, nick: str = Depends(require_session)):
    me_player = await _require_admin(nick)
    target = await _get_player(payload.nickname)
    if not target:
        raise HTTPException(status_code=404, detail="Player not found.")

    me_lower = (me_player.get("nickname_lower") or (nick or "").lower())
    target_nick = target.get("nickname") or payload.nickname
    target_lower = (target.get("nickname_lower") or (target_nick or "").lower())

    if target_lower == me_lower:
        raise HTTPException(status_code=403, detail="Cannot reset your own account.")
    if _is_admin_nick(target.get("nickname")):
        raise HTTPException(status_code=403, detail="Cannot reset the root admin.")
    if target.get("is_admin") and not _is_root_admin(nick):
        raise HTTPException(status_code=403, detail="Cannot reset an admin account.")

    await runtime.db.players.update_one(
        {"nickname_lower": target_lower},
        {"$set": {
            "rating": 500,
            "hidden_ranked": False,
            "hidden_ranked_rating": None,
            "achievements_unlocked": {},
            "achievements_stats": {},
        }},
    )
    await runtime.db.leaderboard.delete_many({"player_name": target_nick})

    updated = await _get_player(target_nick)
    return {"ok": True, "player": _sanitize_player(updated)}


@router.post("/admin/ranked/hide")
async def admin_hide_ranked(payload: AdminHideRankedRequest, nick: str = Depends(require_session)):
    await _require_admin(nick)
    target = await _get_player(payload.nickname)
    if not target:
        raise HTTPException(status_code=404, detail="Player not found.")
    if _is_admin_nick(target.get("nickname")) or (target.get("is_admin") and not _is_root_admin(nick)):
        raise HTTPException(status_code=403, detail="Cannot modify protected admin account.")
    rating = int(target.get("rating", 0) or 0)
    await runtime.db.players.update_one(
        {"nickname_lower": target["nickname_lower"]},
        {"$set": {"hidden_ranked": True, "hidden_ranked_rating": rating}},
    )
    return {"ok": True, "nickname": target.get("nickname"), "hidden_ranked": True, "hidden_ranked_rating": rating}


@router.get("/admin/players")
async def admin_list_players(limit: int = Query(default=200, ge=1, le=2000), nick: str = Depends(require_session)):
    await _require_admin(nick)
    cursor = runtime.db.players.find(
        {},
        {"_id": 0, "nickname": 1, "nickname_lower": 1, "player_num": 1, "player_uuid": 1, "is_admin": 1},
    ).sort("player_num", 1).limit(limit)
    players = await cursor.to_list(length=limit)
    out = []
    for p in players:
        p = await _ensure_player_ids(p)
        out.append({
            "nickname": p.get("nickname"),
            "player_num": p.get("player_num"),
            "player_uuid": p.get("player_uuid"),
            "is_admin": bool(p.get("is_admin")),
        })
    return {"players": out}


@router.post("/admin/demote")
async def demote_admin(payload: AdminPromoteRequest, nick: str = Depends(require_session)):
    await _require_admin(nick)
    if not _is_root_admin(nick):
        raise HTTPException(status_code=403, detail="Only the root admin can demote admins.")
    if _is_admin_nick(payload.nickname):
        raise HTTPException(status_code=403, detail="Cannot demote the root admin.")
    target = await _get_player(payload.nickname)
    if not target:
        raise HTTPException(status_code=404, detail="Target player not found.")
    await runtime.db.players.update_one({"nickname_lower": target["nickname_lower"]}, {"$set": {"is_admin": False}})
    return {"ok": True}


@router.post("/admin/reindex-player-nums")
async def admin_reindex_player_nums(limit: int = Query(default=5000, ge=1, le=20000), nick: str = Depends(require_session)):
    await _require_admin(nick)
    if not _is_root_admin(nick):
        raise HTTPException(status_code=403, detail="Only the root admin can reindex IDs.")
    players = await runtime.db.players.find(
        {},
        {"nickname_lower": 1, "created_at": 1},
    ).sort([("created_at", 1), ("_id", 1)]).limit(limit).to_list(length=limit)
    if not players:
        return {"ok": True, "updated": 0}

    updated = 0
    seq = 1
    for p in players:
        nl = p.get("nickname_lower")
        if not nl:
            continue
        if nl == ROOT_ADMIN_NICK_LOWER:
            cur = await runtime.db.players.find_one({"nickname_lower": nl}, {"player_num": 1})
            prev_num = (cur or {}).get("player_num")
            set_patch: Dict[str, Any] = {"player_num": 0}
            if prev_num is not None and prev_num != 0:
                set_patch["player_num_prev"] = int(prev_num)
            await runtime.db.players.update_one({"nickname_lower": nl}, {"$set": set_patch})
            updated += 1
            continue
        cur = await runtime.db.players.find_one({"nickname_lower": nl}, {"player_num": 1, "player_num_prev": 1})
        prev_num = (cur or {}).get("player_num")
        set_patch: Dict[str, Any] = {"player_num": seq}
        if prev_num is not None and prev_num != seq:
            set_patch["player_num_prev"] = int(prev_num)
        await runtime.db.players.update_one({"nickname_lower": nl}, {"$set": set_patch})
        updated += 1
        seq += 1

    try:
        await runtime.db.counters.update_one({"_id": "player_num"}, {"$set": {"seq": seq - 1}}, upsert=True)
    except Exception:
        pass

    return {"ok": True, "updated": updated, "last": seq - 1}


@router.post("/admin/ratings/fix-negative")
async def admin_fix_negative_ratings(nick: str = Depends(require_session)):
    await _require_admin(nick)
    res = await runtime.db.players.update_many({"rating": {"$lt": 0}}, {"$set": {"rating": 0}})
    return {"ok": True, "fixed": int(res.modified_count or 0)}


@router.post("/admin/rating/grant-win")
async def admin_grant_rating_win(nick: str = Depends(require_session)):
    await _require_admin(nick)
    player = await _get_player(nick)
    if not player:
        raise HTTPException(status_code=403, detail="Player not registered.")

    # Mimic a single ranked win (legacy delta).
    delta = int(_compute_rating_delta("battle_ranked", True, 999, 1) or 0)
    if delta == 0:
        delta = 10

    await runtime.db.players.update_one(
        {"nickname_lower": player.get("nickname_lower")},
        {"$inc": {"rating": delta}},
    )
    updated = await _get_player(nick)
    return {"ok": True, "rating_delta": delta, "player": _sanitize_player(updated)}


@router.post("/admin/coins/grant")
async def admin_grant_coins(amount: int = Query(default=100, ge=1, le=100000), nick: str = Depends(require_session)):
    await _require_admin(nick)
    player = await _get_player(nick)
    if not player:
        raise HTTPException(status_code=403, detail="Player not registered.")

    inc = int(amount or 0)
    await runtime.db.players.update_one(
        {"nickname_lower": player.get("nickname_lower")},
        {"$inc": {"coins": inc}},
    )

    await _ach_recheck_and_persist(nick)

    updated = await _get_player(nick)
    return {"ok": True, "coins_delta": inc, "player": _sanitize_player(updated)}


@router.post("/admin/achievements/reset")
async def admin_reset_achievements(payload: AdminResetAchievementsRequest, nick: str = Depends(require_session)):
    await _require_admin(nick)
    target = await _get_player(payload.nickname)
    if not target:
        raise HTTPException(status_code=404, detail="Player not found.")
    if _is_admin_nick(target.get("nickname")) or (target.get("is_admin") and not _is_root_admin(nick)):
        raise HTTPException(status_code=403, detail="Cannot modify protected admin account.")

    await runtime.db.players.update_one(
        {"nickname_lower": target.get("nickname_lower")},
        {"$set": {"achievements_unlocked": {}, "achievements_stats": {}}},
    )
    updated = await _get_player(payload.nickname)
    return {"ok": True, "player": _sanitize_player(updated)}


@router.delete("/admin/player/{nickname}")
async def admin_delete_player(nickname: str, nick: str = Depends(require_session)):
    await _require_admin(nick)
    target = await _get_player(nickname)
    if not target:
        raise HTTPException(status_code=404, detail="Player not found.")
    if (target.get("nickname_lower") or (target.get("nickname") or "").lower()) == (nick or "").lower():
        raise HTTPException(status_code=403, detail="Cannot delete your own account.")
    if _is_admin_nick(target.get("nickname")):
        raise HTTPException(status_code=403, detail="Cannot delete the root admin.")
    if target.get("is_admin") and not _is_root_admin(nick):
        raise HTTPException(status_code=403, detail="Cannot delete an admin account.")

    target_nick = target.get("nickname")
    target_lower = (target.get("nickname_lower") or (target_nick or "").lower())

    await runtime.db.sessions.delete_many({"nickname": target_nick})
    await runtime.db.leaderboard.delete_many({"player_name": target_nick})
    await runtime.db.lobbies.delete_many({"$or": [{"host": target_nick}, {"guest": target_nick}]})
    await runtime.db.players.delete_one({"nickname_lower": target_lower})

    try:
        for code, game in list(ACTIVE_GAMES.items()):
            try:
                if target_nick in getattr(game, 'players', {}):
                    ACTIVE_GAMES.pop(code, None)
            except Exception:
                pass
    except Exception:
        pass

    return {"ok": True, "deleted": target_nick}


@router.post("/admin/player/reset-password")
async def admin_reset_password(payload: AdminResetPasswordRequest, nick: str = Depends(require_session)):
    """Reset player password with random password generation (for admin panel)."""
    await _require_admin(nick)
    target = await _get_player(payload.nickname)
    if not target:
        raise HTTPException(status_code=404, detail="Player not found.")

    # Protect root admin from password reset
    if _is_admin_nick(target.get("nickname")):
        raise HTTPException(status_code=403, detail="Cannot reset the root admin password.")

    if target.get("is_admin") and not _is_root_admin(nick):
        raise HTTPException(status_code=403, detail="Cannot reset an admin password.")
    new_password = _generate_random_password()

    # Use standard PBKDF2 hashing (same as main system)
    new_hash = _hash_password(new_password)

    # Update in database
    await runtime.db.players.update_one(
        {"nickname_lower": target["nickname_lower"]},
        {"$set": {"password_hash": new_hash}, "$inc": {"auth_version": 1}}
    )

    # Invalidate all sessions for this player so they must re-login with new password
    target_nick = target.get("nickname")
    await runtime.db.sessions.delete_many({"nickname": target_nick})

    return {"ok": True, "new_password": new_password}


@router.get("/admin/stats")
async def admin_get_stats(nick: str = Depends(require_session)):
    """Get server statistics for admin panel."""
    await _require_admin(nick)

    # Count total players
    total_players = await runtime.db.players.count_documents({})

    # Count active sessions (approximate online players)
    now = datetime.now(timezone.utc)
    active_sessions = len(await runtime.db.sessions.distinct("nickname", {
        "last_seen_at": {"$gte": now - timedelta(minutes=30)},
        "expires_at": {"$gt": now},
    }))

    # Count active lobbies
    active_lobbies = await runtime.db.lobbies.count_documents({"status": "waiting"})

    return {
        "online_players": active_sessions,
        "total_players": total_players,
        "active_lobbies": active_lobbies
    }


@router.get("/admin/lobbies")
async def admin_get_lobbies(nick: str = Depends(require_session)):
    """Get all active lobbies for admin panel."""
    await _require_admin(nick)

    cursor = runtime.db.lobbies.find({"status": "waiting"}, {"_id": 0}).sort("created_at", -1)
    lobbies = await cursor.to_list(length=100)

    return {"lobbies": lobbies}


@router.get("/admin/db-check")
async def admin_db_check(nick: str = Depends(require_session)):
    """Check database status for admin panel."""
    await _require_admin(nick)

    # Get database stats
    try:
        db_stats = await runtime.db.command("dbstats")
    except NotImplementedError:
        # The disposable local database has no physical storage statistics.
        db_stats = {}

    # Get collection stats
    players_count = await runtime.db.players.count_documents({})
    sessions_count = await runtime.db.sessions.count_documents({})
    lobbies_count = await runtime.db.lobbies.count_documents({})
    leaderboard_count = await runtime.db.leaderboard.count_documents({})

    # Get database size
    db_size = db_stats.get("dataSize", "unknown")

    return {
        "status": "healthy",
        "db_size": str(db_size),
        "collection_stats": {
            "players": players_count,
            "sessions": sessions_count,
            "lobbies": lobbies_count,
            "leaderboard": leaderboard_count
        }
    }
