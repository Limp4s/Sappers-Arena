"""Lobby lifecycle and online match coordination, including bots."""
import asyncio
import random
import secrets
import string
from backend.core.dependencies import _get_player
from backend.multiplayer.state import ACTIVE_GAMES, BOT_NICK, WS_HUB, _LobbyGame, _PlayerGame, _freeze_duel, _norm_lobby_code, _rng
from backend.services.rewards import _settle_verified_game
from datetime import datetime, timezone, timedelta
from typing import List, Optional
from backend.core import runtime
from backend import game_authority as authority
import logging


logger = logging.getLogger(__name__)


def _gen_code() -> str:
    return ''.join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(6))


async def _player_rating_and_last_opponent(nick: str) -> tuple[int, tuple[Optional[str], Optional[int]]]:
    try:
        doc = await _get_player(nick)
        if not doc:
            return (500, (None, None))
        rating = int(doc.get("rating", 500) if doc.get("rating") is not None else 500)
        last_opp = doc.get("last_opponent")
        last_opp_at = doc.get("last_opponent_at")
        try:
            last_opp_at = int(last_opp_at) if last_opp_at is not None else None
        except Exception:
            last_opp_at = None
        if isinstance(last_opp, str) and last_opp.strip():
            return (rating, (last_opp, last_opp_at))
        return (rating, (None, None))
    except Exception:
        return (500, (None, None))


def _sanitize_lobby(doc):
    if not doc: return None
    doc = dict(doc)
    doc.pop("_id", None)
    doc.pop("seed", None)
    doc.pop("expires_at", None)
    return doc


async def _ensure_lobby_playing(code: str) -> Optional[dict]:
    """Server-authoritative start (matchmaking only): if lobby is PUBLIC and both players are present and lobby is waiting, start it."""
    code = _norm_lobby_code(code)
    lobby = await runtime.db.lobbies.find_one({"code": code}, {"_id": 0})
    if not lobby:
        return None
    if not lobby.get("public"):
        return lobby

    if lobby.get("status") == "waiting" and lobby.get("guest"):
        await runtime.db.lobbies.update_one(
            {"code": code, "status": "waiting", "guest": lobby["guest"]},
            {"$set": {"status": "playing", "started_at": datetime.now(timezone.utc).isoformat(), "expires_at": datetime.now(timezone.utc) + timedelta(hours=2)}},
        )
        lobby = await runtime.db.lobbies.find_one({"code": code}, {"_id": 0})
    return lobby


async def _start_bot_if_needed(code: str):
    code = _norm_lobby_code(code)
    try:
        lobby = await runtime.db.lobbies.find_one({"code": code}, {"_id": 0})
        if not lobby:
            return
        if lobby.get("status") != "playing":
            return
        if lobby.get("guest") != BOT_NICK and lobby.get("host") != BOT_NICK:
            return

        human = lobby["host"] if lobby.get("guest") == BOT_NICK else lobby["guest"]
        if human not in WS_HUB._conns.get(code, {}):
            return
        game = ACTIVE_GAMES.get(code)
        if not game:
            game = _LobbyGame(code, lobby)
            ACTIVE_GAMES[code] = game
        game.ensure_player(game.host)
        game.ensure_player(game.guest)

        # Start only one bot loop per lobby.
        if getattr(game, "bot_task", None):
            return

        async def _bot_loop():
            bot = game.guest if game.host != BOT_NICK else game.host
            human = game.host if bot == game.guest else game.guest

            # Determine difficulty parameters.
            mode = str(lobby.get("mode") or "")
            host_rating = int(lobby.get("host_rating") or 500)

            def _clamp(x: float, a: float, b: float) -> float:
                return max(a, min(b, x))

            def _skill_from_rating(r: int) -> float:
                # 500 -> ~0.1, 15000 -> ~1.0
                return _clamp((float(r) - 500.0) / 14500.0, 0.0, 1.0)

            skill = _skill_from_rating(host_rating)

            if mode == "battle_ranked":
                # Ranked: smarter and adapts to player rating.
                delay_min = 0.60 + (1.0 - skill) * 0.25
                delay_max = 1.40 + (1.0 - skill) * 0.45
                mistake_chance = 0.001 + (1.0 - skill) * 0.004
                use_logic_chance = 0.92 + skill * 0.07
                flag_chance = 0.55 + skill * 0.25
            else:
                # Simple: slower (roughly 2x), not too strong, sometimes errors.
                delay_min = 1.20
                delay_max = 2.40
                mistake_chance = 0.02
                use_logic_chance = 0.90
                flag_chance = 0.45

            r = _rng(int(game.seed) ^ 0xB07B07)

            def _hidden_neighbors(p: _PlayerGame, rr: int, cc: int) -> List[tuple]:
                out = []
                for dr in (-1, 0, 1):
                    for dc in (-1, 0, 1):
                        if dr == 0 and dc == 0:
                            continue
                        rrr = rr + dr
                        ccc = cc + dc
                        if 0 <= rrr < p.rows and 0 <= ccc < p.cols:
                            if (rrr, ccc) not in p.revealed and (rrr, ccc) not in p.flags:
                                out.append((rrr, ccc))
                return out

            def _flagged_neighbors(p: _PlayerGame, rr: int, cc: int) -> int:
                n = 0
                for dr in (-1, 0, 1):
                    for dc in (-1, 0, 1):
                        if dr == 0 and dc == 0:
                            continue
                        rrr = rr + dr
                        ccc = cc + dc
                        if 0 <= rrr < p.rows and 0 <= ccc < p.cols:
                            if (rrr, ccc) in p.flags:
                                n += 1
                return n

            def _pick_logic_move(p: _PlayerGame) -> Optional[tuple[str, int, int]]:
                # Returns (action, r, c)
                for (rr, cc) in list(p.revealed):
                    try:
                        val = int(p.adj[rr][cc])
                    except Exception:
                        continue
                    if val <= 0:
                        continue
                    hidden = _hidden_neighbors(p, rr, cc)
                    if not hidden:
                        continue
                    f = _flagged_neighbors(p, rr, cc)
                    need = max(0, val - f)

                    # If all hidden must be mines, flag one.
                    if need > 0 and need == len(hidden) and not getattr(game, "no_flags", False) and r.random() < flag_chance:
                        tr, tc = hidden[int(r.random() * len(hidden))]
                        return ("flag", tr, tc)

                    # If already have enough flags, remaining hidden are safe.
                    if f >= val:
                        tr, tc = hidden[int(r.random() * len(hidden))]
                        return ("open", tr, tc)
                return None

            def _frontier_hidden(p: _PlayerGame) -> List[tuple[int, int]]:
                # Hidden cells adjacent to revealed ones (feels more human than pure random).
                s = set()
                for (rr, cc) in list(p.revealed):
                    for dr in (-1, 0, 1):
                        for dc in (-1, 0, 1):
                            if dr == 0 and dc == 0:
                                continue
                            rrr = rr + dr
                            ccc = cc + dc
                            if 0 <= rrr < p.rows and 0 <= ccc < p.cols:
                                if (rrr, ccc) not in p.revealed and (rrr, ccc) not in p.flags:
                                    s.add((rrr, ccc))
                return list(s)

            def _risk_for_cell(p: _PlayerGame, cell: tuple[int, int]) -> float:
                # Very rough estimate: look at neighboring revealed numbered cells and compute
                # remaining mines / remaining hidden around them. Lower = safer.
                rr, cc = cell
                best = None
                for dr in (-1, 0, 1):
                    for dc in (-1, 0, 1):
                        if dr == 0 and dc == 0:
                            continue
                        rrr = rr + dr
                        ccc = cc + dc
                        if not (0 <= rrr < p.rows and 0 <= ccc < p.cols):
                            continue
                        if (rrr, ccc) not in p.revealed:
                            continue
                        try:
                            val = int(p.adj[rrr][ccc])
                        except Exception:
                            continue
                        if val <= 0:
                            continue
                        hidden = _hidden_neighbors(p, rrr, ccc)
                        if not hidden:
                            continue
                        f = _flagged_neighbors(p, rrr, ccc)
                        remaining_mines = max(0, val - f)
                        remaining_hidden = max(1, len(hidden))
                        risk = float(remaining_mines) / float(remaining_hidden)
                        if best is None or risk < best:
                            best = risk
                # If we have no info, treat as medium risk.
                return float(best) if best is not None else 0.5

            async def _do_open(pnick: str, rr: int, cc: int):
                res = game.players[pnick].open(rr, cc)
                if not res.get("ok"):
                    return
                winner = None
                if res.get("done") and not game.finished:
                    winner = pnick if res.get("won") else (game.guest if pnick == game.host else game.host)
                    _freeze_duel(game, winner)
                await WS_HUB.broadcast(code, {
                    "type": "player_update",
                    "round_id": game.round_id,
                    "player": pnick,
                    "changes": res.get("changes") or [],
                    "lives": res.get("lives"),
                    "safe": res.get("safe"),
                    "total_safe": game.players[pnick].total_safe(),
                    "done": res.get("done"),
                    "won": res.get("won"),
                })
                if winner:
                    await _finish_duel(code, game, winner)

            async def _do_flag(pnick: str, rr: int, cc: int):
                if getattr(game, "no_flags", False):
                    return
                res = game.players[pnick].flag(rr, cc)
                if not res.get("ok"):
                    return
                await WS_HUB.broadcast(code, {
                    "type": "player_update",
                    "round_id": game.round_id,
                    "player": pnick,
                    "changes": res.get("changes") or [],
                    "flags": res.get("flags"),
                    "lives": game.players[pnick].lives,
                    "safe": game.players[pnick].safe_revealed(),
                    "total_safe": game.players[pnick].total_safe(),
                    "done": game.players[pnick].done,
                    "won": game.players[pnick].won,
                })

            while True:
                await asyncio.sleep(delay_min + (delay_max - delay_min) * r.random())

                # Refresh lobby/game state
                lobby_now = await runtime.db.lobbies.find_one({"code": code}, {"_id": 0, "status": 1})
                if not lobby_now or lobby_now.get("status") not in ("playing", "finished"):
                    return
                if game.finished or ACTIVE_GAMES.get(code) is not game or human not in WS_HUB._conns.get(code, {}):
                    return

                bp = game.players.get(bot)
                hp = game.players.get(human) if human else None
                if not bp or bp.done:
                    return

                # If bot board not started yet, open a random cell to initialize.
                if not bp.started:
                    rr = int(r.random() * bp.rows)
                    cc = int(r.random() * bp.cols)
                    await _do_open(bot, rr, cc)
                    continue

                wrong_flag_chance = 0.005
                if mode == "battle_ranked":
                    # Ranked should be more reliable (still tiny chance to feel human).
                    wrong_flag_chance = max(0.001, 0.004 * (1.0 - skill))

                # Rare wrong flag (human-like), only if flags are allowed.
                if (not getattr(game, "no_flags", False)) and r.random() < wrong_flag_chance:
                    frontier = _frontier_hidden(bp)
                    pool = frontier
                    if not pool:
                        pool = [
                            (rr, cc)
                            for rr in range(bp.rows)
                            for cc in range(bp.cols)
                            if (rr, cc) not in bp.revealed and (rr, cc) not in bp.flags
                        ]
                    if pool:
                        rr, cc = pool[int(r.random() * len(pool))]
                        await _do_flag(bot, rr, cc)
                        continue

                # Optional logic move
                move = None
                if r.random() < use_logic_chance:
                    move = _pick_logic_move(bp)

                # Mistake: pick a riskier cell sometimes (human-like misread)
                if move is None and r.random() < mistake_chance:
                    frontier = _frontier_hidden(bp)
                    pool = frontier
                    if pool:
                        pool.sort(key=lambda x: _risk_for_cell(bp, x), reverse=True)
                        topk = max(1, min(4, len(pool)))
                        rr, cc = pool[int(r.random() * topk)]
                        await _do_open(bot, rr, cc)
                        continue

                # Fallback: random safe-ish exploration
                if move is None:
                    frontier = _frontier_hidden(bp)
                    pool = frontier
                    if pool:
                        # Prefer lowest-risk frontier cell.
                        pool.sort(key=lambda x: _risk_for_cell(bp, x))
                        # Take from the best few to keep it from being too perfect.
                        topk = max(1, min(6, len(pool)))
                        rr, cc = pool[int(r.random() * topk)]
                        move = ("open", rr, cc)
                    else:
                        pool = [
                            (rr, cc)
                            for rr in range(bp.rows)
                            for cc in range(bp.cols)
                            if (rr, cc) not in bp.revealed and (rr, cc) not in bp.flags
                        ]
                        if not pool:
                            # If we have no cells to open (often because we flagged everything), unflag something.
                            if (not getattr(game, "no_flags", False)) and bp.flags:
                                flags_list = list(bp.flags)
                                # Unflag a high-risk flag first.
                                flags_list.sort(key=lambda x: _risk_for_cell(bp, x), reverse=True)
                                rr, cc = flags_list[0]
                                await _do_flag(bot, rr, cc)
                                continue
                            return
                        rr, cc = pool[int(r.random() * len(pool))]
                        move = ("open", rr, cc)

                act, rr, cc = move
                if act == "flag":
                    await _do_flag(bot, rr, cc)
                else:
                    await _do_open(bot, rr, cc)

        game.bot_task = asyncio.create_task(_bot_loop())
    except Exception:
        logger.exception("bot start failed code=%s", code)


async def _bot_autofill_after_timeout(code: str, timeout_seconds: int = 15):
    code = _norm_lobby_code(code)
    try:
        await asyncio.sleep(max(1, int(timeout_seconds)))
        lobby = await runtime.db.lobbies.find_one({"code": code}, {"_id": 0})
        if not lobby:
            return
        if not lobby.get("public"):
            return
        if lobby.get("status") != "waiting":
            return
        if lobby.get("guest"):
            return

        # Assign BOT as opponent and start duel.
        started_at = datetime.now(timezone.utc).isoformat()
        await runtime.db.lobbies.update_one(
            {"code": code, "status": "waiting", "guest": None},
            {"$set": {"guest": BOT_NICK, "status": "playing", "started_at": started_at, "expires_at": datetime.now(timezone.utc) + (timedelta(hours=2) if WS_HUB._conns.get(code) else timedelta(minutes=2))}},
        )
        lobby = await runtime.db.lobbies.find_one({"code": code}, {"_id": 0})
        if not lobby:
            return

        # Ensure game + start bot loop.
        await _start_bot_if_needed(code)

        # Notify connected host (if already connected).
        try:
            await WS_HUB.broadcast(code, {"type": "lobby_update", "lobby": _sanitize_lobby(lobby)})
        except Exception:
            pass
    except Exception:
        logger.exception("bot autofill failed code=%s", code)


async def _finish_duel(code, game, winner):
    _freeze_duel(game, winner)
    winner = game.finish_winner
    lobby = await runtime.db.lobbies.find_one({"code": code})
    if not lobby:
        return
    mode = lobby.get("mode") or "lobby"
    if mode == "lobby_friend":
        mode = "lobby"
    try:
        ids = await authority.persist_duel(runtime.db, code, game, winner, mode)
    except Exception:
        logger.exception("Duel result pending retry code=%s", code)
        return
    # Client withholding scores (especially losses) never suppresses ranked penalties.
    for pnick, gid in ids.items():
        try:
            await _settle_verified_game(pnick, gid)
        except Exception:
            logger.exception("Duel reward pending retry code=%s", code)
    updated = await runtime.db.lobbies.find_one({"code": code, "round_id": game.round_id}) or {}
    if not updated or ACTIVE_GAMES.get(code) not in (None, game):
        return
    results = {r["player"]: r for r in (updated.get("host_result"), updated.get("guest_result")) if r}
    game.result_announced = True
    await WS_HUB.broadcast(code, {"type": "duel_over", "round_id": game.round_id, "winner": winner, "game_ids": ids, "results": results})


RANKED_REPEAT_SECONDS = 120

async def ranked_repeat_blocked(first, second):
    if not first or not second or BOT_NICK in (first, second):
        return False
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=RANKED_REPEAT_SECONDS)
    active_pair = await runtime.db.lobbies.find_one({"mode": "battle_ranked", "status": "playing",
        "$or": [{"host": first, "guest": second}, {"host": second, "guest": first}],
        "expires_at": {"$gt": datetime.now(timezone.utc)}}, {"_id": 1})
    if active_pair:
        return True
    game = await runtime.db.active_games.find_one({
        "$or": [{"owner": first.lower(), "opponent": second.lower()},
                {"owner": second.lower(), "opponent": first.lower()}],
        "mode": "battle_ranked", "finished_at": {"$gt": cutoff}, "done": True
    }, {"_id": 1})
    return bool(game)


def prune_finished_games():
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=30)
    for code, game in tuple(ACTIVE_GAMES.items()):
        if game.finished and game.game_ids and getattr(game, "finish_at", datetime.now(timezone.utc)) < cutoff and not WS_HUB._conns.get(code):
            ACTIVE_GAMES.pop(code, None)
