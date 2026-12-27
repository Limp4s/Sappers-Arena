"""Campaign progression and server-owned solo game endpoints."""
from backend.core.dependencies import _get_player, require_session
from backend.services.rewards import _settle_verified_game
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request
from backend.core import runtime
from backend import game_authority as authority


router = APIRouter()


@router.get("/campaign/progress")
async def get_campaign_progress(nick: str = Depends(require_session)):
    player = await _get_player(nick)
    if not player:
        # Backward compatibility for legacy docs that may not have nickname_lower.
        legacy = await runtime.db.players.find_one({"nickname": nick}, {"_id": 0})
        if legacy:
            await runtime.db.players.update_one(
                {"nickname": nick},
                {"$set": {"nickname_lower": (nick or "").lower()}},
            )
            player = legacy
    if not player:
        raise HTTPException(status_code=404, detail="Player not found.")
    return {"progress": player.get("campaign_progress") or {}}


@router.post("/campaign/level_result")
async def submit_campaign_level_result(payload: authority.FinishGame, nick: str = Depends(require_session)):
    game = await authority.verified_game(runtime.db, nick, payload.game_id)
    if game.get("mode") != "campaign":
        raise HTTPException(400, "Not a campaign game")
    result = await _settle_verified_game(nick, payload.game_id)
    return result


@router.post("/game/create")
@runtime.limiter.limit("10/minute")
async def create_game(request: Request, payload: authority.CreateGame, nick: str = Depends(require_session)):
    return await authority.create_game(runtime.db, nick, await _get_player(nick), payload)


@router.post("/game/click")
@runtime.limiter.limit("20/second")
async def game_click(request: Request, payload: authority.ClickGame, nick: str = Depends(require_session)):
    snapshot = await authority.game_click(runtime.db, nick, payload)
    if snapshot.get("done"):
        # Persist player reward even if the client disconnects before its finish request.
        await _settle_verified_game(nick, snapshot["game_id"])
    return snapshot


@router.get("/game/{game_id}")
async def get_game(game_id: str, nick: str = Depends(require_session)):
    game = await runtime.db.active_games.find_one({"game_id": game_id, "owner": nick.lower(), "version": {"$exists": True}, "expires_at": {"$gt": datetime.now(timezone.utc)}})
    if not game:
        raise HTTPException(404, "Game not found")
    return authority.public_snapshot(game)
