"""Friend and social endpoints. Friend requests require consent from both accounts."""
from backend.core.dependencies import _get_player, _public_player, _validate_nick, require_session
from fastapi import APIRouter, Depends, HTTPException
from backend.core import runtime


router = APIRouter()


def _matching_names(values, nickname):
    """Match legacy mixed-case entries without copying user-controlled keys."""
    lower = nickname.lower()
    return [value for value in (values or []) if isinstance(value, str) and value.lower() == lower]


def _target_nickname(payload, nick):
    value = payload.get("nickname")
    if not isinstance(value, str) or not value.strip():
        raise HTTPException(status_code=400, detail="Nickname required.")
    target = _validate_nick(value.strip())
    if target.lower() == nick.lower():
        raise HTTPException(status_code=400, detail="Cannot add yourself as a friend.")
    return target


async def _get_pair(payload, nick):
    target_nick = _target_nickname(payload, nick)
    player = await _get_player(nick)
    target = await _get_player(target_nick)
    if not player or not target:
        raise HTTPException(status_code=404, detail="Player not found.")
    return player, target


async def _accept_pair(player, target):
    """Consume both halves of a real incoming request, then create mutual friendship.

    The conditional writes reject stale or forged accept attempts. If the second
    half disappeared concurrently, roll back the first half's friendship.
    """
    nick, target_nick = player["nickname"], target["nickname"]
    pending = _matching_names(player.get("friend_requests_pending"), target_nick)
    sent = _matching_names(target.get("friend_requests_sent"), nick)
    if not pending or not sent:
        # Keep a repeated successful acceptance idempotent, not permission to
        # create new relationships or repair arbitrary one-sided records.
        if (_matching_names(player.get("friends"), target_nick)
                and _matching_names(target.get("friends"), nick)):
            return {"ok": True, "already_friend": True}
        raise HTTPException(status_code=409, detail="No matching incoming friend request.")

    accepted = await runtime.db.players.update_one(
        {"nickname_lower": nick.lower(), "friend_requests_pending": {"$in": pending}},
        {"$pull": {"friend_requests_pending": {"$in": pending}},
         "$addToSet": {"friends": target_nick}},
    )
    if not accepted.matched_count:
        raise HTTPException(status_code=409, detail="Friend request has changed.")

    paired = await runtime.db.players.update_one(
        {"nickname_lower": target_nick.lower(), "friend_requests_sent": {"$in": sent}},
        {"$pull": {"friend_requests_sent": {"$in": sent}},
         "$addToSet": {"friends": nick}},
    )
    if not paired.matched_count:
        # Never leave a new friendship solely because a client claimed an
        # incoming request that is no longer present on its sender.
        await runtime.db.players.update_one(
            {"nickname_lower": nick.lower()},
            {"$pull": {"friends": {"$in": [target_nick]}}},
        )
        raise HTTPException(status_code=409, detail="Friend request has changed.")
    return {"ok": True}


@router.get("/friends")
async def get_friends(nick: str = Depends(require_session)):
    player = await _get_player(nick)
    if not player:
        raise HTTPException(status_code=404, detail="Player not found.")
    friend_players = []
    seen = set()
    for friend_nick in player.get("friends") or []:
        if not isinstance(friend_nick, str) or friend_nick.lower() in seen:
            continue
        seen.add(friend_nick.lower())
        friend = await _get_player(friend_nick)
        if friend and _matching_names(friend.get("friends"), player["nickname"]):
            # Friends do not gain access to email, private progress, balances,
            # other people's requests or any account/security metadata.
            friend_players.append(_public_player(friend))
    return {"friends": friend_players}


@router.post("/friends/request")
async def send_friend_request(payload: dict, nick: str = Depends(require_session)):
    player, target = await _get_pair(payload, nick)
    nick, target_nick = player["nickname"], target["nickname"]
    if (_matching_names(player.get("friends"), target_nick)
            and _matching_names(target.get("friends"), nick)):
        return {"ok": True, "already_friend": True}

    # A reciprocal invitation counts as explicit acceptance, but only when
    # both stored halves of the incoming request really exist.
    if (_matching_names(player.get("friend_requests_pending"), target_nick)
            and _matching_names(target.get("friend_requests_sent"), nick)):
        result = await _accept_pair(player, target)
        return {**result, "auto_accepted": True}

    if (_matching_names(player.get("friend_requests_sent"), target_nick)
            and _matching_names(target.get("friend_requests_pending"), nick)):
        return {"ok": True, "already_requested": True}

    await runtime.db.players.update_one(
        {"nickname_lower": nick.lower()},
        {"$addToSet": {"friend_requests_sent": target_nick}},
    )
    await runtime.db.players.update_one(
        {"nickname_lower": target_nick.lower()},
        {"$addToSet": {"friend_requests_pending": nick}},
    )
    return {"ok": True}


@router.post("/friends/accept")
async def accept_friend_request(payload: dict, nick: str = Depends(require_session)):
    player, target = await _get_pair(payload, nick)
    return await _accept_pair(player, target)


@router.post("/friends/reject")
async def reject_friend_request(payload: dict, nick: str = Depends(require_session)):
    player, target = await _get_pair(payload, nick)
    nick, target_nick = player["nickname"], target["nickname"]
    pending = _matching_names(player.get("friend_requests_pending"), target_nick)
    sent = _matching_names(target.get("friend_requests_sent"), nick)
    if pending:
        await runtime.db.players.update_one(
            {"nickname_lower": nick.lower()},
            {"$pull": {"friend_requests_pending": {"$in": pending}}},
        )
    if sent:
        await runtime.db.players.update_one(
            {"nickname_lower": target_nick.lower()},
            {"$pull": {"friend_requests_sent": {"$in": sent}}},
        )
    return {"ok": True}


@router.post("/friends/remove")
async def remove_friend(payload: dict, nick: str = Depends(require_session)):
    target_nick = _target_nickname(payload, nick)
    player = await _get_player(nick)
    if not player:
        raise HTTPException(status_code=404, detail="Player not found.")
    own_matches = _matching_names(player.get("friends"), target_nick)
    if own_matches:
        await runtime.db.players.update_one(
            {"nickname_lower": nick.lower()},
            {"$pull": {"friends": {"$in": own_matches}}},
        )
    target = await _get_player(target_nick)
    if target:
        target_matches = _matching_names(target.get("friends"), player["nickname"])
        if target_matches:
            await runtime.db.players.update_one(
                {"nickname_lower": target_nick.lower()},
                {"$pull": {"friends": {"$in": target_matches}}},
            )
    return {"ok": True}
