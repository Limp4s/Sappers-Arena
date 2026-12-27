"""Daily windows, campaign merge and verified game settlement."""
from backend.core.dependencies import _get_player
from backend.models.schemas import Score, ScoreCreate
from backend.services.progression import _ach_get, _ach_should_unlock, _compute_coins, _compute_ranked_duel_rating_delta, _compute_rating_delta, _daily_blank_state, _daily_pick_active_quests, _daily_window_key
from datetime import datetime, timezone
from fastapi import HTTPException
from typing import Any, Dict, Optional
from backend.core import runtime
from backend.services import achievements
from backend import game_authority as authority


async def _ach_recheck_and_persist(nick: str, *, visit_at=None):
    return await achievements.recheck_and_persist(runtime.db, _get_player, nick, visit_at=visit_at)


async def _ensure_daily_window(player: dict) -> dict:
    if not player:
        return player
    wk = _daily_window_key()
    nickname = player.get("nickname_lower")
    for _ in range(3):
        if player.get("daily_window") == wk:
            break
        patch = _daily_blank_state(wk)
        patch["daily_active"] = _daily_pick_active_quests(wk, nickname or "", 5)
        result = await runtime.db.players.update_one(
            {"nickname_lower": nickname, "daily_window": player.get("daily_window")},
            {"$set": patch},
        )
        if result.matched_count:
            player = {**player, **patch}
            break
        player = await _get_player(nickname)
        if not player:
            raise HTTPException(status_code=404, detail="Player not found.")
    if player.get("daily_window") != wk:
        raise HTTPException(status_code=409, detail="Daily window changed; refresh and retry.")
    if not isinstance(player.get("daily_progress"), dict):
        player["daily_progress"] = _daily_blank_state(wk)["daily_progress"]
    if not isinstance(player.get("daily_claimed"), dict):
        player["daily_claimed"] = {}
    if not isinstance(player.get("daily_active"), list) or not player.get("daily_active"):
        active = _daily_pick_active_quests(wk, nickname or "", 5)
        await runtime.db.players.update_one(
            {"nickname_lower": nickname, "daily_window": wk, "daily_active": player.get("daily_active")},
            {"$set": {"daily_active": active}},
        )
        player["daily_active"] = active
    return player


def _merge_campaign_entry(prev: Optional[dict], incoming: dict) -> dict:
    prev = prev or {}
    stars = max(int(prev.get("stars", 0) or 0), int(incoming.get("stars", 0) or 0))
    best_score = max(int(prev.get("bestScore", 0) or 0), int(incoming.get("bestScore", 0) or 0))

    prev_bt = prev.get("bestTime")
    inc_bt = incoming.get("bestTime")
    best_time = prev_bt
    if inc_bt is not None:
        if prev_bt is None:
            best_time = int(inc_bt)
        else:
            best_time = min(int(prev_bt), int(inc_bt))

    completed = bool(prev.get("completed") or incoming.get("completed"))
    return {
        "stars": stars,
        "bestScore": best_score,
        "bestTime": best_time,
        "completed": completed,
    }


async def _settle_verified_game(nick: str, game_id: str):
    return await authority.settle_game(runtime.db, nick, game_id, score_model=ScoreCreate, entry_model=Score,
        get_player=_get_player, ensure_daily=_ensure_daily_window, compute_coins=_compute_coins,
        compute_rating=_compute_rating_delta, compute_ranked_rating=_compute_ranked_duel_rating_delta,
        ach_get=_ach_get, ach_should_unlock=_ach_should_unlock, merge_campaign=_merge_campaign_entry)
