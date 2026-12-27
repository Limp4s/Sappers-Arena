"""Lobby, matchmaking and WebSocket API endpoints."""
import asyncio
import secrets
from backend.core.dependencies import _nick_from_token, _parse_iso_to_epoch_seconds, require_session
from backend.models.schemas import LobbyCreateRequest
from backend.multiplayer.service import _bot_autofill_after_timeout, _ensure_lobby_playing, _finish_duel, _gen_code, _player_rating_and_last_opponent, _sanitize_lobby, _start_bot_if_needed
from backend.multiplayer.state import ACTIVE_GAMES, WS_HUB, _LobbyGame, _duel_time_limit_seconds, _freeze_duel, _norm_lobby_code, _serialize_cells
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from typing import Any, Dict, List
from backend.core import runtime
import logging


logger = logging.getLogger(__name__)


router = APIRouter()


@router.post("/lobbies")
async def create_lobby(payload: LobbyCreateRequest, nick: str = Depends(require_session)):
    if payload.mode not in ("lobby", "lobby_friend", "battle_simple", "battle_ranked"):
        raise HTTPException(400, "Invalid lobby mode")
    if payload.mines >= payload.rows * payload.cols:
        raise HTTPException(400, "Invalid mine count")
    if payload.mode in ("battle_simple", "battle_ranked"):
        payload = payload.model_copy(update={"public": True, "rows": 10, "cols": 10, "mines": 20,
            "lives": 2 if payload.mode == "battle_ranked" else 3, "narc": False, "random_mode": False, "no_flags": False})
    for _ in range(8):
        code = _gen_code()
        if not await runtime.db.lobbies.find_one({"code": code}):
            break
    else:
        raise HTTPException(status_code=500, detail="Could not generate unique code.")
    now_ts = int(datetime.now(timezone.utc).timestamp())
    seed = secrets.randbits(63)
    host_rating, _ = await _player_rating_and_last_opponent(nick)
    lobby = {
        "code": code,
        "mode": payload.mode,
        "public": payload.public,
        "host": nick,
        "host_rating": host_rating,
        "guest": None,
        "config": {
            "rows": payload.rows, "cols": payload.cols,
            "mines": payload.mines, "lives": payload.lives,
            "narc": bool(payload.narc),
            "random_mode": bool(payload.random_mode),
            "no_flags": bool(payload.no_flags),
        },
        "seed": seed,
        "status": "waiting",
        "host_result": None,
        "guest_result": None,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "created_at_epoch": now_ts,
    }
    await runtime.db.lobbies.insert_one(lobby)
    # Public matchmaking: if no opponent joins soon, start with a bot.
    try:
        if lobby.get("public") and str(lobby.get("mode") or "") in ("battle_simple", "battle_ranked"):
            asyncio.create_task(_bot_autofill_after_timeout(code, timeout_seconds=15))
    except Exception:
        pass
    return _sanitize_lobby(lobby)


@router.post("/lobbies/{code}/join")
async def join_lobby(code: str, nick: str = Depends(require_session)):
    code = _norm_lobby_code(code)
    lobby = await runtime.db.lobbies.find_one({"code": code})
    if not lobby:
        raise HTTPException(status_code=404, detail="Lobby not found.")
    if lobby["status"] != "waiting":
        raise HTTPException(status_code=409, detail="Lobby already started or finished.")
    if lobby["host"] == nick:
        return _sanitize_lobby(lobby)
    if lobby.get("guest") and lobby["guest"] != nick:
        raise HTTPException(status_code=409, detail="Lobby full.")
    joined = await runtime.db.lobbies.update_one({"code": code, "status": "waiting", "guest": None}, {"$set": {"guest": nick}})
    if not joined.modified_count and lobby.get("guest") != nick:
        raise HTTPException(409, "Lobby full")
    # Auto-start only for PUBLIC matchmaking duels. Friend-code lobbies remain host-started.
    if lobby.get("public"):
        await _ensure_lobby_playing(code)
    return _sanitize_lobby(await runtime.db.lobbies.find_one({"code": code}))


@router.get("/lobbies/{code}")
async def get_lobby(code: str, nick: str = Depends(require_session)):
    code = _norm_lobby_code(code)
    lobby = await runtime.db.lobbies.find_one({"code": code}, {"_id": 0})
    if not lobby:
        raise HTTPException(status_code=404, detail="Lobby not found.")
    if nick not in (lobby.get("host"), lobby.get("guest")):
        raise HTTPException(403, "Not in this lobby")
    return _sanitize_lobby(lobby)


@router.post("/lobbies/{code}/start")
async def start_lobby(code: str, nick: str = Depends(require_session)):
    code = _norm_lobby_code(code)
    lobby = await runtime.db.lobbies.find_one({"code": code})
    if not lobby:
        raise HTTPException(status_code=404, detail="Lobby not found.")

    # Public matchmaking lobbies are started by the server automatically.
    if lobby.get("public"):
        lob = await _ensure_lobby_playing(code)
        if not lob:
            raise HTTPException(status_code=404, detail="Lobby not found.")
        if lob.get("status") != "playing":
            raise HTTPException(status_code=409, detail="No opponent yet.")
        return _sanitize_lobby(lob)

    # Private friend-code lobbies: host must start.
    if lobby["host"] != nick:
        raise HTTPException(status_code=403, detail="Only host can start.")
    if not lobby.get("guest"):
        raise HTTPException(status_code=409, detail="No opponent yet.")
    await runtime.db.lobbies.update_one({"code": code}, {"$set": {"status": "playing", "started_at": datetime.now(timezone.utc).isoformat()}})
    return _sanitize_lobby(await runtime.db.lobbies.find_one({"code": code}))


@router.post("/lobbies/{code}/result")
async def submit_lobby_result(code: str, payload: Dict[str, Any], nick: str = Depends(require_session)):
    code = _norm_lobby_code(code)
    lobby = await runtime.db.lobbies.find_one({"code": code})
    if not lobby:
        raise HTTPException(404, "Lobby not found")
    if nick not in (lobby.get("host"), lobby.get("guest")):
        raise HTTPException(403, "Not in this lobby")
    if lobby.get("status") != "finished":
        raise HTTPException(409, "Duel not finished")
    return _sanitize_lobby(lobby)


@router.post("/lobbies/{code}/progress")
async def report_progress(code: str, payload: Dict[str, Any], nick: str = Depends(require_session)):
    code = _norm_lobby_code(code)
    lobby = await runtime.db.lobbies.find_one({"code": code})
    if not lobby:
        raise HTTPException(404, "Lobby not found")
    field = "host_progress" if lobby["host"] == nick else "guest_progress" if lobby.get("guest") == nick else None
    if not field:
        raise HTTPException(403, "Not in this lobby")
    game = ACTIVE_GAMES.get(code)
    if not game or nick not in game.players:
        raise HTTPException(409, "No active server game")
    p = game.players[nick]
    progress = {"safe_revealed": p.safe_revealed(), "total_safe": p.total_safe(), "lives": p.lives,
       "time": max(0, int(datetime.now(timezone.utc).timestamp()) - game.started_at_epoch),
       "flags": len(p.flags), "done": p.done, "updated_at": datetime.now(timezone.utc).isoformat()}
    await runtime.db.lobbies.update_one({"code": code}, {"$set": {field: progress}})
    return {"ok": True}


@router.post("/matchmaking/find")
async def matchmaking_find(payload: LobbyCreateRequest, nick: str = Depends(require_session)):
    """Find a public waiting lobby matching mode, else create one."""
    my_rating, last_opp_info = await _player_rating_and_last_opponent(nick)
    last_opp, last_opp_at = last_opp_info if isinstance(last_opp_info, tuple) else (None, None)
    now_ts = int(datetime.now(timezone.utc).timestamp())
    is_ranked = (payload.mode or "") == "battle_ranked"
    cooldown_ok = True if not is_ranked else ((last_opp_at is None) or ((now_ts - int(last_opp_at)) >= 120))
    if not is_ranked:
        # Simple duels: allow immediate rematch with the same opponent.
        last_opp = None

    # Only match against lobbies that were created recently.
    # This prevents pairing with a host who stopped searching (closed page/app) leaving a stale waiting lobby behind.
    MM_LOBBY_TTL_SECONDS = 90

    query = {
        "mode": payload.mode,
        "public": True,
        "status": "waiting",
        "host": {"$ne": nick},
        "guest": None,
        "created_at_epoch": {"$gte": int(now_ts - MM_LOBBY_TTL_SECONDS)},
        "config.rows": payload.rows,
        "config.cols": payload.cols,
        "config.mines": payload.mines,
    }

    candidates: List[dict] = []
    try:
        cursor = runtime.db.lobbies.find(query, {"_id": 0}).limit(50)
        candidates = await cursor.to_list(length=50)
    except Exception:
        candidates = []

    if candidates:
        def _score(l: dict) -> tuple[int, int]:
            host = (l.get("host") or "")
            hr = l.get("host_rating")
            try:
                hrn = int(hr) if hr is not None else 500
            except Exception:
                hrn = 500
            diff = abs(hrn - int(my_rating or 500))
            same_as_last = last_opp and host and str(host).lower() == str(last_opp).lower()
            repeat_penalty = 1 if (same_as_last and not cooldown_ok) else 0
            return (repeat_penalty, diff)

        candidates.sort(key=_score)
        best = candidates[0]
        if last_opp and (best.get("host") or "") and str(best.get("host")).lower() == str(last_opp).lower() and not cooldown_ok:
            # If the best candidate is the same opponent as last time and cooldown hasn't passed, try to pick the next closest.
            for cand in candidates[1:]:
                if str((cand.get("host") or "")).lower() != str(last_opp).lower():
                    best = cand
                    break

        if last_opp and str((best.get("host") or "")).lower() == str(last_opp).lower() and not cooldown_ok:
            # Only the last opponent is available right now and cooldown hasn't passed; wait for someone else.
            return await create_lobby(payload, nick)

        joined = await runtime.db.lobbies.update_one({"code": best["code"], "guest": None, "status": "waiting"}, {"$set": {"guest": nick}})
        if not joined.modified_count:
            return await create_lobby(payload, nick)
        await _ensure_lobby_playing(best["code"])
        return _sanitize_lobby(await runtime.db.lobbies.find_one({"code": best["code"]}))

    return await create_lobby(payload, nick)


@router.post("/lobbies/{code}/cancel")
async def cancel_lobby(code: str, nick: str = Depends(require_session)):
    code = _norm_lobby_code(code)
    lobby = await runtime.db.lobbies.find_one({"code": code})
    if not lobby:
        return {"ok": True}
    if lobby["host"] != nick and lobby.get("guest") != nick:
        raise HTTPException(status_code=403, detail="Not in this lobby.")
    if lobby["host"] == nick and lobby["status"] == "waiting":
        await runtime.db.lobbies.delete_one({"code": code})
    elif lobby.get("guest") == nick and lobby.get("status") == "waiting":
        await runtime.db.lobbies.update_one({"code": code, "status": "waiting", "guest": nick}, {"$set": {"guest": None}})
    return {"ok": True}


@router.websocket("/ws/lobbies/{code}")
async def ws_lobby(code: str, websocket: WebSocket):
    code = _norm_lobby_code(code)
    await websocket.accept()
    try:
        auth = await asyncio.wait_for(websocket.receive_json(), timeout=5.0)
        token = auth.get("token") if isinstance(auth, dict) and auth.get("type") == "auth" else None
        nick = await _nick_from_token(token) if isinstance(token, str) else None
    except Exception:
        nick = None
    if not nick:
        await websocket.close(code=4401, reason="Unauthorized")
        return

    lobby = await runtime.db.lobbies.find_one({"code": code}, {"_id": 0})
    if not lobby:
        await websocket.close(code=4404, reason="Lobby not found")
        return

    if nick != lobby.get("host") and nick != lobby.get("guest"):
        await websocket.close(code=4403, reason="Forbidden")
        return

    previous = WS_HUB._conns.get(code, {}).get(nick)
    await WS_HUB.connect(code, nick, websocket)
    if previous and previous is not websocket:
        try:
            await previous.close(code=4409)
        except Exception:
            pass

    try:
        # Server-authoritative start for PUBLIC matchmaking duels only.
        lobby = await _ensure_lobby_playing(code) or lobby

        game = ACTIVE_GAMES.get(code)
        if not game and lobby.get("status") == "playing":
            game = _LobbyGame(code, lobby)
            ACTIVE_GAMES[code] = game
        if game:
            game.ensure_player(nick)
            # If this lobby has BOT, ensure bot loop is running.
            await _start_bot_if_needed(code)

        your_cells: List[dict] = []
        opp_cells: List[dict] = []
        p = op = None
        try:
            if game and nick in game.players:
                p = game.players[nick]
                your_union = set(p.revealed) | set(p.flags)
                your_cells = _serialize_cells(your_union, p.mines, p.adj, p.revealed, p.flags, exploded=p.exploded)
                other = (game.guest if nick == game.host else game.host)
                if other in game.players:
                    op = game.players[other]
                    opp_union = set(op.revealed) | set(op.flags)
                    opp_cells = _serialize_cells(opp_union, op.mines, op.adj, op.revealed, op.flags, exploded=op.exploded)
        except Exception:
            pass

        await WS_HUB.send(code, nick, {
            "type": "init",
            "code": code,
            "mode": lobby.get("mode"),
            "status": lobby.get("status"),
            "you": nick,
            "role": (game.role_of(nick) if game else ("host" if nick == lobby.get("host") else "guest")),
            "opponent": (lobby.get("guest") if nick == lobby.get("host") else lobby.get("host")),
            "config": {**(lobby.get("config") or {}), **({"mines":game.mines} if game else {})},
            "server_now": int(datetime.now(timezone.utc).timestamp()),
            "started_at": int((game.started_at_epoch if game else (_parse_iso_to_epoch_seconds(lobby.get('started_at')) or int(datetime.now(timezone.utc).timestamp())))),
            "your_cells": your_cells,
            "opp_cells": opp_cells,
            "your_lives": p.lives if p else (game.lives if game else (lobby.get("config") or {}).get("lives", 1)),
            "your_safe": p.safe_revealed() if p else 0,
            "your_flags": len(p.flags) if p else 0,
            "opp_lives": op.lives if op else (game.lives if game else (lobby.get("config") or {}).get("lives", 1)),
            "opp_safe": op.safe_revealed() if op else 0,
            "opp_flags": len(op.flags) if op else 0,
            "themes": (getattr(game, "themes", {}) if game else {}),
        })

        if lobby.get("status") == "finished" and lobby.get("game_ids"):
            winner = (lobby.get("host_result") or {}).get("player") if (lobby.get("host_result") or {}).get("won") else lobby.get("guest")
            results = {r["player"]: r for r in (lobby.get("host_result"), lobby.get("guest_result")) if r}
            await WS_HUB.send(code, nick, {"type": "duel_over", "winner": winner, "game_ids": lobby["game_ids"], "results": results})

        while True:
            msg = await websocket.receive_json()
            if WS_HUB._conns.get(code, {}).get(nick) is not websocket:
                return
            if not isinstance(msg, dict):
                continue
            mtype = msg.get("type")
            if mtype in ("open", "flag", "chord") and (type(msg.get("r")) is not int or type(msg.get("c")) is not int):
                continue

            if await _nick_from_token(token) != nick:
                await websocket.close(code=4401, reason="Session expired")
                return
            lobby = await _ensure_lobby_playing(code)
            if not lobby:
                await WS_HUB.send(code, nick, {"type": "error", "error": "Lobby not found"})
                continue

            if nick not in (lobby.get("host"), lobby.get("guest")):
                await websocket.close(code=4403)
                return
            if lobby.get("status") != "playing" and mtype not in ("ping", "rematch"):
                await WS_HUB.send(code, nick, {"type": "error", "error": "Lobby not playing"})
                continue

            game = ACTIVE_GAMES.get(code)
            if not game:
                game = _LobbyGame(code, lobby)
                game.finished = lobby.get("status") == "finished"
                game.game_ids = lobby.get("game_ids") or {}
                ACTIVE_GAMES[code] = game
            game.ensure_player(nick)

            if game.finished and not game.game_ids and hasattr(game, "finish_winner"):
                await _finish_duel(code, game, game.finish_winner)
                continue
            if game.finished and mtype not in ("ping", "rematch"):
                continue

            if mtype == "theme":
                try:
                    th = msg.get("theme") or {}
                    if isinstance(th, dict):
                        # Expect keys mine/cell/fx/flag, ignore anything else.
                        patch = {
                            "mine": th.get("mine"),
                            "cell": th.get("cell"),
                            "fx": th.get("fx"),
                            "flag": th.get("flag"),
                        }
                        game.themes[nick] = patch
                        await WS_HUB.broadcast(code, {"type": "themes", "themes": game.themes})
                except Exception:
                    pass
                continue

            # Time limit: resolve duel if it took too long.
            try:
                now_epoch = int(datetime.now(timezone.utc).timestamp())
                started_epoch = int(getattr(game, "started_at_epoch", 0) or 0)
                time_limit = _duel_time_limit_seconds(lobby.get("mode"))
                if started_epoch and not game.finished and (now_epoch - started_epoch) >= time_limit:
                    host_p = game.players.get(game.host)
                    guest_p = game.players.get(game.guest)
                    host_safe = host_p.safe_revealed() if host_p else 0
                    guest_safe = guest_p.safe_revealed() if guest_p else 0
                    host_lives = host_p.lives if host_p else 0
                    guest_lives = guest_p.lives if guest_p else 0

                    # Winner: more safe cells; tie-breaker: more lives; final tie: host wins.
                    if (host_safe, host_lives) >= (guest_safe, guest_lives):
                        winner = game.host
                        loser = game.guest
                    else:
                        winner = game.guest
                        loser = game.host

                    game.finished = True
                    if loser in game.players:
                        game.players[loser].done = True
                        game.players[loser].won = False
                    if winner in game.players:
                        game.players[winner].done = True
                        game.players[winner].won = True
                    await _finish_duel(code, game, winner)
                    continue
            except Exception:
                pass

            if mtype in ("open", "chord"):
                r = int(msg.get("r"))
                c = int(msg.get("c"))
                res = (game.players[nick].chord(r, c) if mtype == "chord" else game.players[nick].open(r, c))
                if not res.get("ok"):
                    continue
                winner = None
                if res.get("done") and not game.finished:
                    winner = nick if res.get("won") else (game.guest if nick == game.host else game.host)
                    _freeze_duel(game, winner)

                await WS_HUB.broadcast(code, {
                    "type": "player_update",
                    "player": nick,
                    "changes": res.get("changes") or [],
                    "lives": res.get("lives"),
                    "safe": res.get("safe"),
                    "total_safe": game.players[nick].total_safe(),
                    "done": res.get("done"),
                    "won": res.get("won"),
                })
                if winner:
                    await _finish_duel(code, game, winner)
                    continue

            elif mtype == "flag":
                if game and getattr(game, "no_flags", False):
                    continue
                r = int(msg.get("r"))
                c = int(msg.get("c"))
                res = game.players[nick].flag(r, c)
                if not res.get("ok"):
                    continue
                await WS_HUB.send(code, nick, {
                    "type": "player_update",
                    "player": nick,
                    "changes": res.get("changes") or [],
                    "flags": res.get("flags"),
                    "lives": game.players[nick].lives,
                    "safe": game.players[nick].safe_revealed(),
                    "total_safe": game.players[nick].total_safe(),
                    "done": game.players[nick].done,
                    "won": game.players[nick].won,
                })

            elif mtype == "ping":
                await WS_HUB.send(code, nick, {"type": "pong"})

            elif mtype == "rematch":
                if game and not game.finished:
                    await WS_HUB.send(code, nick, {"type": "error", "error": "Game not finished"})
                    continue
                if not game or nick not in (game.host, game.guest):
                    await WS_HUB.send(code, nick, {"type": "error", "error": "Forbidden"})
                    continue
                game.rematch_votes.add(nick)
                await WS_HUB.broadcast(code, {"type": "rematch_wait", "who": nick})
                if game.host in game.rematch_votes and game.guest in game.rematch_votes:
                    lobby = await runtime.db.lobbies.find_one({"code": code}, {"_id": 0})
                    if not lobby:
                        await WS_HUB.broadcast(code, {"type": "error", "error": "Lobby not found"})
                        continue
                    lobby["status"] = "playing"
                    lobby["started_at"] = datetime.now(timezone.utc).isoformat()
                    lobby["seed"] = secrets.randbits(63)
                    await runtime.db.lobbies.update_one({"code": code}, {"$set": {"status": "playing", "started_at": lobby["started_at"], "host_result": None, "guest_result": None, "game_ids": {}, "seed": lobby["seed"]}})

                    new_game = _LobbyGame(code, lobby)
                    ACTIVE_GAMES[code] = new_game
                    new_game.ensure_player(new_game.host)
                    new_game.ensure_player(new_game.guest)
                    await WS_HUB.broadcast(code, {
                        "type": "rematch_start",
                        "server_now": int(datetime.now(timezone.utc).timestamp()),
                        "started_at": int(new_game.started_at_epoch),
                        "status": "playing",
                        "config": {**(lobby.get("config") or {}), "mines": new_game.mines},
                    })

            else:
                await WS_HUB.send(code, nick, {"type": "error", "error": "Unknown message"})

            # Resolve duel outcome
            host_done = False
            guest_done = False
            host_won = False
            guest_won = False
            if game and game.host in game.players:
                host_done = game.players[game.host].done
                host_won = game.players[game.host].won
            if game and game.guest in game.players:
                guest_done = game.players[game.guest].done
                guest_won = game.players[game.guest].won

            if game and not game.finished and (host_done or guest_done):
                winner = None
                if host_done and host_won:
                    winner = game.host
                elif guest_done and guest_won:
                    winner = game.guest
                elif host_done and not host_won:
                    winner = game.guest
                elif guest_done and not guest_won:
                    winner = game.host
                if winner:
                    game.finished = True
                    loser = game.guest if winner == game.host else game.host
                    if loser in game.players:
                        game.players[loser].done = True
                        game.players[loser].won = False
                    await _finish_duel(code, game, winner)

    except WebSocketDisconnect:
        # A replaced connection is not a forfeit.
        if WS_HUB._conns.get(code, {}).get(nick) is not websocket:
            return
        try:
            lobby = await runtime.db.lobbies.find_one({"code": code}, {"_id": 0, "status": 1})
            if not lobby or lobby.get("status") != "playing":
                return
            game = ACTIVE_GAMES.get(code)
            if game and not game.finished and nick in (game.host, game.guest):
                winner = game.guest if nick == game.host else game.host
                game.finished = True
                if winner in game.players:
                    game.players[winner].done = True
                    game.players[winner].won = True
                if nick in game.players:
                    game.players[nick].done = True
                    game.players[nick].won = False
                await _finish_duel(code, game, winner)
        except Exception:
            pass
    except Exception:
        logger.exception("ws_lobby crashed code=%s nick=%s", code, nick)
        try:
            await websocket.close(code=1011)
        except Exception:
            pass
    finally:
        WS_HUB.disconnect(code, nick, websocket)
