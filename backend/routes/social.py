"""Friend and social endpoints."""
from backend.core.dependencies import _get_player, _sanitize_player, require_session
from fastapi import APIRouter, Depends, HTTPException
from backend.core import runtime


router = APIRouter()


@router.get("/friends")
async def get_friends(nick: str = Depends(require_session)):
    player = await _get_player(nick)
    if not player:
        raise HTTPException(status_code=404, detail="Player not found.")
    friends = player.get("friends") or []
    friend_players = []
    for friend_nick in friends:
        friend = await _get_player(friend_nick)
        if friend:
            friend_players.append(_sanitize_player(friend))
    return {"friends": friend_players}


@router.post("/friends/request")
async def send_friend_request(payload: dict, nick: str = Depends(require_session)):
    target_nick = (payload.get("nickname") or "").strip()
    if not target_nick:
        raise HTTPException(status_code=400, detail="Nickname required.")
    if target_nick.lower() == nick.lower():
        raise HTTPException(status_code=400, detail="Cannot add yourself as a friend.")
    target = await _get_player(target_nick)
    if not target:
        raise HTTPException(status_code=404, detail="Player not found.")
    player = await _get_player(nick)
    if not player:
        raise HTTPException(status_code=404, detail="Player not found.")

    # Check if already friends
    friends = player.get("friends") or []
    if target_nick.lower() in [f.lower() for f in friends]:
        return {"ok": True, "already_friend": True}

    # Check if request already sent
    sent_requests = player.get("friend_requests_sent") or []
    if target_nick.lower() in [r.lower() for r in sent_requests]:
        return {"ok": True, "already_requested": True}

    # Check if already has pending request from target
    pending_requests = player.get("friend_requests_pending") or []
    if target_nick.lower() in [r.lower() for r in pending_requests]:
        # Auto-accept if there's a pending request from target
        await runtime.db.players.update_one(
            {"nickname_lower": nick.lower()},
            {"$pull": {"friend_requests_pending": target_nick}, "$addToSet": {"friends": target_nick}}
        )
        await runtime.db.players.update_one(
            {"nickname_lower": target_nick.lower()},
            {"$pull": {"friend_requests_sent": nick}, "$addToSet": {"friends": nick}}
        )
        return {"ok": True, "auto_accepted": True}

    # Send request
    await runtime.db.players.update_one(
        {"nickname_lower": nick.lower()},
        {"$addToSet": {"friend_requests_sent": target_nick}}
    )
    await runtime.db.players.update_one(
        {"nickname_lower": target_nick.lower()},
        {"$addToSet": {"friend_requests_pending": nick}}
    )
    return {"ok": True}


@router.post("/friends/accept")
async def accept_friend_request(payload: dict, nick: str = Depends(require_session)):
    target_nick = (payload.get("nickname") or "").strip()
    if not target_nick:
        raise HTTPException(status_code=400, detail="Nickname required.")
    player = await _get_player(nick)
    if not player:
        raise HTTPException(status_code=404, detail="Player not found.")

    # Remove from pending and add to friends
    await runtime.db.players.update_one(
        {"nickname_lower": nick.lower()},
        {"$pull": {"friend_requests_pending": target_nick}, "$addToSet": {"friends": target_nick}}
    )
    # Add to target's friends and remove from sent
    await runtime.db.players.update_one(
        {"nickname_lower": target_nick.lower()},
        {"$pull": {"friend_requests_sent": nick}, "$addToSet": {"friends": nick}}
    )
    return {"ok": True}


@router.post("/friends/reject")
async def reject_friend_request(payload: dict, nick: str = Depends(require_session)):
    target_nick = (payload.get("nickname") or "").strip()
    if not target_nick:
        raise HTTPException(status_code=400, detail="Nickname required.")
    player = await _get_player(nick)
    if not player:
        raise HTTPException(status_code=404, detail="Player not found.")

    # Remove from pending
    await runtime.db.players.update_one(
        {"nickname_lower": nick.lower()},
        {"$pull": {"friend_requests_pending": target_nick}}
    )
    # Remove from target's sent
    await runtime.db.players.update_one(
        {"nickname_lower": target_nick.lower()},
        {"$pull": {"friend_requests_sent": nick}}
    )
    return {"ok": True}


@router.post("/friends/remove")
async def remove_friend(payload: dict, nick: str = Depends(require_session)):
    target_nick = (payload.get("nickname") or "").strip()
    if not target_nick:
        raise HTTPException(status_code=400, detail="Nickname required.")
    player = await _get_player(nick)
    if not player:
        raise HTTPException(status_code=404, detail="Player not found.")
    friends = player.get("friends") or []
    friends = [f for f in friends if f.lower() != target_nick.lower()]
    await runtime.db.players.update_one(
        {"nickname_lower": nick.lower()},
        {"$set": {"friends": friends}}
    )
    # Also remove from target's friends
    await runtime.db.players.update_one(
        {"nickname_lower": target_nick.lower()},
        {"$pull": {"friends": nick}}
    )
    return {"ok": True}
