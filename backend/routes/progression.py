"""Achievements, daily quests and shop endpoints."""
from backend.core.dependencies import _get_player, _sanitize_player, require_session
from backend.models.schemas import DailyClaimRequest, PurchaseRequest
from backend.services.catalogs import ACHIEVEMENTS, DAILY_QUESTS, SHOP_CATALOG
from backend.services.progression import _ach_get, _ach_should_unlock, _daily_now_local, _daily_prev_window_key, _daily_quest_progress, _daily_seconds_until_reset, _daily_window_key
from backend.services.rewards import _ach_recheck_and_persist, _ensure_daily_window
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from typing import Any, Dict, List
from backend.core import runtime
from backend.services import achievements


router = APIRouter()


@router.get("/achievements/defs")
async def get_achievement_defs():
    return {"achievements": achievements.achievement_defs()}


@router.get("/achievements/me")
async def get_my_achievements(nick: str = Depends(require_session)):
    await _ach_recheck_and_persist(nick)
    player = await _get_player(nick)
    if not player:
        raise HTTPException(status_code=404, detail="Player not found.")
    return achievements.public_state(player, nick, include_private_progress=True)


@router.get("/achievements/{nickname}")
async def get_player_achievements_public(nickname: str):
    player = await _get_player(nickname)
    if not player:
        raise HTTPException(status_code=404, detail="Player not found.")
    return achievements.public_state(player, nickname)


@router.get("/shop/items")
async def list_shop_items():
    return [{"id": k, **v} for k, v in SHOP_CATALOG.items()]


@router.post("/shop/purchase")
async def purchase_item(payload: PurchaseRequest, nick: str = Depends(require_session)):
    item = SHOP_CATALOG.get(payload.item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found.")
    player = await _get_player(nick)
    if not player:
        raise HTTPException(status_code=404, detail="Player not found.")
    if payload.item_id in (player.get("owned_items") or []):
        raise HTTPException(status_code=409, detail="Item already owned.")
    if player.get("coins", 0) < item["price"]:
        raise HTTPException(status_code=402, detail=f"Insufficient coins. Need {item['price']}.")
    result = await runtime.db.players.update_one(
        {"nickname_lower": player["nickname_lower"], "coins": {"$gte": item["price"]},
         "owned_items": {"$ne": payload.item_id}},
        {"$inc": {"coins": -item["price"]}, "$addToSet": {"owned_items": payload.item_id}},
    )
    if not result.matched_count:
        raise HTTPException(status_code=409, detail="Purchase changed; refresh and try again.")
    new_unlocked = await _ach_recheck_and_persist(nick)
    updated = await _get_player(nick)
    return {"ok": True, "item_id": payload.item_id, "player": _sanitize_player(updated), "new_unlocked": new_unlocked}


@router.get("/daily/state")
async def get_daily_state(nick: str = Depends(require_session)):
    player = await _get_player(nick)
    if not player:
        raise HTTPException(status_code=403, detail="Player not registered.")
    player = await _ensure_daily_window(player)
    now_local = _daily_now_local()
    active_ids = player.get("daily_active") or []
    active_ids = [str(x) for x in active_ids if x]
    quests = [q for q in (DAILY_QUESTS or []) if str(q.get("id")) in set(active_ids)]
    claimed = player.get("daily_claimed") or {}
    claimed_coins = 0
    try:
        for q in quests:
            if claimed.get(q.get("id")):
                claimed_coins += max(0, int(q.get("rewardCoins") or 0))
    except Exception:
        claimed_coins = 0
    return {
        "window_key": player.get("daily_window") or _daily_window_key(now_local),
        "active": active_ids,
        "progress": player.get("daily_progress") or {},
        "claimed": claimed,
        "claimed_coins": claimed_coins,
        "seconds_until_reset": _daily_seconds_until_reset(now_local),
        "quests": quests,
    }


@router.post("/daily/claim")
async def claim_daily(req: DailyClaimRequest, nick: str = Depends(require_session)):
    qid = (req.quest_id or "").strip()
    q = next((x for x in DAILY_QUESTS if x.get("id") == qid), None)
    if not q:
        raise HTTPException(status_code=404, detail="Quest not found.")

    claimed_result = await achievements.claim_daily_atomic(
        runtime.db, _get_player, _ensure_daily_window, nick, q,
        _daily_prev_window_key, _daily_quest_progress,
    )
    coins = claimed_result["coins"]
    new_unlocked = claimed_result["new_unlocked"]
    updated = await _get_player(nick)
    updated = await _ensure_daily_window(updated)
    now_local = _daily_now_local()
    claimed = updated.get("daily_claimed") or {}
    claimed_coins = 0
    try:
        for q2 in DAILY_QUESTS:
            if claimed.get(q2.get("id")):
                claimed_coins += max(0, int(q2.get("rewardCoins") or 0))
    except Exception:
        claimed_coins = 0
    return {
        "ok": True,
        "quest_id": qid,
        "coins_awarded": coins,
        "new_unlocked": new_unlocked,
        "player": _sanitize_player(updated),
        "daily": {
            "window_key": updated.get("daily_window") or _daily_window_key(now_local),
            "progress": updated.get("daily_progress") or {},
            "claimed": claimed,
            "claimed_coins": claimed_coins,
            "seconds_until_reset": _daily_seconds_until_reset(now_local),
        },
    }
