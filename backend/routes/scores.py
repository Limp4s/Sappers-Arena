"""Leaderboard and player statistics endpoints."""
from backend.core.dependencies import _get_player, require_session
from backend.models.schemas import Score
from backend.services.progression import _league_for_rating
from backend.services.rewards import _settle_verified_game
from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from typing import List, Optional
from backend.core import runtime
from backend import game_authority as authority


router = APIRouter()


@router.post("/leaderboard")
@runtime.limiter.limit("10/second")
async def submit_score(request: Request, payload: authority.FinishGame, nick: str = Depends(require_session)):
    return await _settle_verified_game(nick, payload.game_id)


@router.get("/leaderboard", response_model=List[Score])
async def get_leaderboard(
    difficulty: Optional[str] = Query(default=None),
    mode: Optional[str] = Query(default=None),
    level_id: Optional[int] = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
):
    query = {"won": True}
    if difficulty: query["difficulty"] = difficulty
    if mode: query["mode"] = mode
    if level_id is not None: query["level_id"] = level_id
    sort_order = ([("level_id", -1), ("score", -1), ("lives_remaining", -1), ("time_seconds", 1), ("_id", 1)]
                  if mode == "campaign" else [("score", -1), ("time_seconds", 1), ("_id", 1)])
    cursor = runtime.db.leaderboard.find(query).sort(sort_order).limit(limit)
    rows = await cursor.to_list(length=limit)
    for r in rows:
        try:
            r["id"] = str(r.get("_id"))
        except Exception:
            r["id"] = None
        r.pop("_id", None)
    return rows


@router.get("/leaderboard/recent", response_model=List[Score])
async def get_recent_runs(limit: int = Query(default=10, ge=1, le=50)):
    cursor = runtime.db.leaderboard.find({}).sort("created_at", -1).limit(limit)
    rows = await cursor.to_list(length=limit)
    for r in rows:
        try:
            r["id"] = str(r.get("_id"))
        except Exception:
            r["id"] = None
        r.pop("_id", None)
    return rows


@router.get("/leaderboard/ranked")
async def get_ranked_leaderboard(limit: int = Query(default=20, ge=1, le=500)):
    # Defensive de-duplication (old DB data might contain duplicate nicknames).
    # We fetch more than needed, then keep only the highest-rated entry per nickname/player_uuid.
    fetch_n = min(2000, max(500, int(limit) * 4))
    cursor = runtime.db.players.find(
        {"rating": {"$exists": True}},
        {"_id": 0, "nickname_lower": 0, "password_hash": 0},
    ).sort([("rating", -1), ("nickname", 1), ("_id", 1)]).limit(fetch_n)
    rows = await cursor.to_list(length=fetch_n)
    seen = set()
    out = []
    for p in rows:
        try:
            p["rating"] = max(0, int(p.get("rating", 0) or 0))
        except Exception:
            p["rating"] = 0

        # Filter out players with initial rating (500) and no games played
        games_played = 0
        try:
            stats = p.get("achievements_stats") or {}
            games_played = int(stats.get("games_played") or 0)
        except Exception:
            pass

        if p["rating"] == 500 and games_played == 0:
            continue

        try:
            if p.get("hidden_ranked") and int(p.get("hidden_ranked_rating") or 0) == int(p.get("rating") or 0):
                continue
        except Exception:
            pass
        key = (p.get("player_uuid") or p.get("nickname") or "").lower()
        if not key:
            continue
        if key in seen:
            continue
        seen.add(key)
        row = {key: p.get(key) for key in ("nickname", "player_uuid", "player_num", "rating")}
        row["league"] = _league_for_rating(p["rating"])
        out.append(row)
        if len(out) >= int(limit):
            break
    return out


@router.delete("/leaderboard/{entry_id}")
async def delete_leaderboard_entry(entry_id: str, nick: str = Depends(require_session)):
    player = await _get_player(nick)
    if not player or player.get("is_admin") is not True:
        raise HTTPException(status_code=403, detail="Admin privileges required.")
    try:
        oid = ObjectId(entry_id)
        res = await runtime.db.leaderboard.delete_one({"_id": oid})
    except Exception:
        res = await runtime.db.leaderboard.delete_one({"_id": entry_id})
    if not res or int(getattr(res, "deleted_count", 0) or 0) <= 0:
        raise HTTPException(status_code=404, detail="Leaderboard entry not found.")
    return {"ok": True}


@router.get("/stats/player")
async def get_player_stats(name: str = Query(..., min_length=1, max_length=20)):
    cursor = runtime.db.leaderboard.find({"player_name": name}, {"_id": 0})
    runs = await cursor.to_list(length=2000)
    total = len(runs)
    wins = sum(1 for r in runs if r.get("won"))
    campaign_wins = sum(1 for r in runs if r.get("won") and r.get("mode") == "campaign")
    battle_wins = sum(1 for r in runs if r.get("won") and r.get("mode", "").startswith("battle"))
    best_score = max((r.get("score", 0) for r in runs if r.get("won")), default=0)
    best_time = min((r.get("time_seconds", 9999) for r in runs if r.get("won")), default=0) if wins else 0
    total_time = sum(r.get("time_seconds", 0) for r in runs)
    return {
        "player_name": name,
        "total_runs": total,
        "wins": wins,
        "losses": total - wins,
        "campaign_wins": campaign_wins,
        "battle_wins": battle_wins,
        "win_rate": round(wins / total, 3) if total else 0,
        "best_score": best_score,
        "best_time": best_time,
        "total_play_time": total_time,
    }
