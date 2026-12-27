"""Server-owned Minesweeper state and result receipts.

All public snapshots contain only visible information. Mongo compare-and-swap
serializes concurrent actions. Terminal state is immutable.
"""
import asyncio
from datetime import datetime, timezone, timedelta
from math import floor
from secrets import SystemRandom, token_urlsafe
from typing import Literal, Optional

from fastapi import HTTPException
from pydantic import BaseModel, Field
try:
    from .services.achievements import game_evidence
except ImportError:
    from services.achievements import game_evidence

RNG = SystemRandom()
DIFFICULTIES = {"easy": (9, 9, 10), "medium": (14, 14, 32), "hard": (16, 20, 70)}
MULTIPLIERS = {"easy": 1, "medium": 2.2, "hard": 4, "campaign": 2.5,
               "custom": 2, "battle": 3, "battle_simple": 2.5, "battle_ranked": 4, "lobby": 2.5}


class CreateGame(BaseModel):
    mode: Literal["classic", "campaign", "custom"] = "classic"
    difficulty: Optional[str] = None
    level_id: Optional[int] = Field(None, ge=1, le=200)
    rows: int = Field(9, ge=3, le=40)
    cols: int = Field(9, ge=3, le=40)
    mines: int = Field(10, ge=1, le=500)
    lives: int = Field(3, ge=1, le=99)
    no_flags: bool = False
    random_mode: bool = False
    narc: bool = False


class ClickGame(BaseModel):
    game_id: str = Field(..., min_length=16, max_length=100)
    row: int = Field(..., ge=0, le=39)
    col: int = Field(..., ge=0, le=39)
    action: Literal["open", "flag", "chord"] = "open"


class FinishGame(BaseModel):
    game_id: str = Field(..., min_length=16, max_length=100)


def now():
    return datetime.now(timezone.utc)


def jround(x):
    return floor(x + 0.5)


def level_config(level):
    p = (level - 1) / 199
    milestone = level % 10 == 0
    min_r = 6 if level <= 10 else 8 if level <= 30 else 10 if level <= 60 else 12 if level <= 120 else 14
    min_c = 6 if level <= 10 else 9 if level <= 30 else 12 if level <= 60 else 14 if level <= 120 else 16
    r = max(min_r, min(30, jround(min_r + p * 14 + milestone)))
    c = max(min_c, min(36, jround(min_c + p * 18 + milestone)))
    density = max(.12, min(.24, .12 + p * .10 + (.005 if milestone else 0)))
    min_safe = 30 if level <= 10 else 60 if level <= 30 else 90 if level <= 80 else 120 if level <= 140 else 150
    min_cells = min_safe + max(10, jround(min_safe * .18))
    for _ in range(25):
        if r * c >= min_cells or (r >= 30 and c >= 36):
            break
        r, c = min(30, r + 1), min(36, c + 1)
    count = max(10, min(r * c - 1, jround(r * c * density)))
    if r * c - count < min_safe:
        count = max(10, min(r * c - 1, r * c - min_safe))
    lives = 5 if level <= 10 else 4 if level <= 30 else 3 if level <= 70 else 2 if level <= 130 else 1
    return r, c, count, lives


def neighbors(rows, cols, p):
    r, c = p
    for dr in (-1, 0, 1):
        for dc in (-1, 0, 1):
            if (dr or dc) and 0 <= r + dr < rows and 0 <= c + dc < cols:
                yield r + dr, c + dc


def generate_mines(rows, cols, count, first):
    cells = [(r, c) for r in range(rows) for c in range(cols)]
    excluded = {first, *neighbors(rows, cols, first)}
    available = [p for p in cells if p not in excluded]
    if len(available) < count:  # very dense custom boards still permit a safe first click
        available = [p for p in cells if p != first]
    return set(RNG.sample(available, count))


def elapsed(game):
    start = game.get("started_at")
    if start is None:
        return 0
    end = game.get("finished_at") or now()
    return max(1, int((end.replace(tzinfo=timezone.utc) - start.replace(tzinfo=timezone.utc)).total_seconds()))


def score_value(difficulty, safe, seconds, lives, won):
    m = MULTIPLIERS.get(difficulty, 1)
    return jround(safe * 10 * m + (max(0, jround((600 - seconds) * 3 * m)) + lives * 500 * m if won else 0))


def points(doc, key):
    return {tuple(p) for p in doc.get(key, [])}


def serial(points_):
    return [list(p) for p in sorted(points_)]


def public_snapshot(game):
    mines, revealed, flags = (points(game, k) for k in ("mine_positions", "revealed", "flags"))
    safe = len(revealed - mines)
    seconds = elapsed(game)
    cells = []
    for r in range(game["rows"]):
        for c in range(game["cols"]):
            p = (r, c)
            opened = p in revealed
            mine = p in mines and (opened or game["done"])
            adj = sum(q in mines for q in neighbors(game["rows"], game["cols"], p)) if opened and not mine else 0
            cells.append({"row": r, "col": c, "revealed": opened, "flagged": p in flags,
                          "adj": adj, "adjacent": adj, "mine": mine, "exploded": opened and mine})
    return {"ok": True, **{k: game[k] for k in ("game_id", "rows", "cols", "lives", "lives_total", "started", "done", "won")},
            "mines": game["mine_count"], "cells": cells, "safe_revealed": safe,
            "total_safe": game["rows"] * game["cols"] - game["mine_count"], "flags": len(flags),
            "score": score_value(game["difficulty"], safe, seconds, game["lives"], game["won"]), "time_seconds": seconds}


async def create_game(db, nick, player, payload):
    if not player:
        raise HTTPException(403, "Player not registered")
    # New abandoned attempts expire quickly; completed proofs remain available for retry.
    if await db.active_games.count_documents({"owner": nick.lower(), "done": False, "expires_at": {"$gt": now()}}, limit=50) >= 50:
        raise HTTPException(429, "Too many unfinished games. Finish an existing game or retry later.")
    if payload.mode == "campaign":
        level = payload.level_id
        if not level:
            raise HTTPException(400, "Campaign level required")
        p = player.get("campaign_progress") or {}
        def completed(key):
            entry = p.get(str(key)) or {}
            return bool(entry.get("completed"))
        if level > 1 and not (completed(level - 1) or completed(level)):
            raise HTTPException(403, "Campaign level locked")
        rows, cols, count, lives = level_config(level)
        difficulty = "campaign"
    elif payload.mode == "classic":
        difficulty = payload.difficulty or "easy"
        if difficulty not in DIFFICULTIES:
            raise HTTPException(400, "Invalid difficulty")
        rows, cols, count = DIFFICULTIES[difficulty]
        # Fixed preset parameters: clients cannot increase lives at will.
        lives = 3
        level = None
    else:
        rows, cols, count, lives = payload.rows, payload.cols, payload.mines, payload.lives
        difficulty, level = "custom", None
        # Same bounds as CustomView; clients cannot claim arbitrary inflated
        # lives or create trivially one-safe-cell score-farming configurations.
        if not (5 <= rows <= 30 and 5 <= cols <= 30 and 1 <= lives <= 10):
            raise HTTPException(400, "Invalid custom configuration")
        maximum = max(1, min(500, int(rows * cols * .6), rows * cols - 10))
        if payload.random_mode:
            count = RNG.randint(1, maximum)
        elif count > maximum:
            raise HTTPException(400, "Invalid custom mine count")
    if count >= rows * cols:
        raise HTTPException(400, "Mine count must leave at least one safe cell")
    game = {"game_id": token_urlsafe(24), "nickname": nick, "owner": nick.lower(),
            "mode": payload.mode, "difficulty": difficulty, "level_id": level,
            "rows": rows, "cols": cols, "mine_count": count, "lives": lives, "lives_total": lives,
            "no_flags": payload.no_flags and payload.mode == "custom",
            "mine_positions": [], "revealed": [], "flags": [], "flag_history": [], "started": False, "done": False, "won": False,
            "created_at": now(), "expires_at": now() + timedelta(hours=2), "version": 0}
    await db.active_games.insert_one(game)
    return public_snapshot(game)


def apply_action(game, r, c, action):
    if not 0 <= r < game["rows"] or not 0 <= c < game["cols"]:
        raise HTTPException(400, "Invalid coordinates")
    if game["done"]:
        return
    rows, cols = game["rows"], game["cols"]
    p = (r, c)
    flags, revealed, mines = (points(game, k) for k in ("flags", "revealed", "mine_positions"))
    if action == "flag":
        if game.get("no_flags") or p in revealed:
            return
        if p in flags:
            flags.remove(p)
        elif len(flags) < game["mine_count"]:
            flags.add(p)
            history = points(game, "flag_history") if "flag_history" in game else set(flags)
            history.add(p)
            game["flag_history"] = serial(history)
        game["flags"] = serial(flags)
        return
    if p in flags:
        return
    if action == "chord":
        if not game["started"] or p not in revealed or p in mines:
            return
        adj = list(neighbors(rows, cols, p))
        if sum(q in mines for q in adj) != sum(q in flags for q in adj):
            return
        stack = list(adj)
    else:
        if p in revealed:
            return
        if not game["started"]:
            mines = generate_mines(rows, cols, game["mine_count"], p)
            game.update(started=True, started_at=now(), mine_positions=serial(mines))
        stack = [p]
    while stack and game["lives"] > 0:
        q = stack.pop()
        if q in revealed or q in flags:
            continue
        revealed.add(q)
        if q in mines:
            game["lives"] -= 1
        else:
            adj = list(neighbors(rows, cols, q))
            if not any(n in mines for n in adj):
                stack.extend(adj)
    game["revealed"] = serial(revealed)
    won = len(revealed - mines) == rows * cols - game["mine_count"]
    if game["lives"] == 0 or won:
        game.update(done=True, won=bool(won and game["lives"] > 0), finished_at=now())


async def game_click(db, nick, payload):
    for _ in range(8):
        game = await db.active_games.find_one({"game_id": payload.game_id, "owner": nick.lower(), "expires_at": {"$gt": now()}})
        if not game:
            raise HTTPException(404, "Game not found")
        if game["done"]:
            return public_snapshot(game)
        version = game["version"]
        apply_action(game, payload.row, payload.col, payload.action)
        game["expires_at"] = now() + (timedelta(days=7) if game["done"] else timedelta(hours=2))
        patch = {k: v for k, v in game.items() if k != "_id"}
        patch["version"] = version + 1
        updated = await db.active_games.update_one({"_id": game["_id"], "version": version}, {"$set": patch})
        if updated.modified_count:
            return public_snapshot(game)
    raise HTTPException(409, "Concurrent action, please retry")


async def verified_game(db, nick, game_id):
    game = await db.active_games.find_one({"game_id": game_id, "owner": nick.lower(), "done": True, "expires_at": {"$gt": now()}})
    if not game:
        raise HTTPException(409, "No completed game belonging to this player")
    return game


def score_payload(game):
    if "verified_score" in game:
        return dict(game["verified_score"])
    snap = public_snapshot(game)
    return {"player_name": game["nickname"], "mode": game["mode"], "difficulty": game["difficulty"],
            "level_id": game["level_id"], "rows": game["rows"], "cols": game["cols"], "mines": snap["mines"],
            "flags": snap["flags"], "score": snap["score"], "time_seconds": snap["time_seconds"],
            "lives_remaining": snap["lives"], "lives_total": snap["lives_total"], "won": snap["won"],
            "safe_revealed": snap["safe_revealed"]}


async def claim_settlement(db, game):
    result = await db.active_games.update_one({"_id": game["_id"], "settlement_claimed": {"$ne": True}},
                                             {"$set": {"settlement_claimed": True}})
    return bool(result.modified_count)


def campaign_entry(payload):
    won = bool(payload.won)
    lr, lt = payload.lives_remaining, payload.lives_total
    stars = (3 if lr == lt else 2 if lr >= (lt + 1) // 2 else 1) if won else 0
    return {"stars": stars, "bestScore": payload.score if won else 0,
            "bestTime": payload.time_seconds if won else None, "completed": won}
async def settle_game(db, nick, game_id, *, score_model, entry_model, get_player, ensure_daily,
                      compute_coins, compute_rating, compute_ranked_rating, ach_get, ach_should_unlock, merge_campaign):
    """Atomic per-player receipt and reward. Leaderboard upsert can safely retry."""
    game = await verified_game(db, nick, game_id)
    payload = score_model(**score_payload(game))
    evidence = game_evidence(game)
    board_cleared = evidence.get("board_cleared") is True
    flags_placed = int(evidence.get("flags_placed", payload.flags))
    entry = entry_model(**payload.model_dump())
    entry.id = game_id
    coins = compute_coins(payload.mode, payload.level_id, payload.lives_remaining, payload.lives_total,
                          payload.time_seconds, payload.flags, payload.won)
    rating = compute_rating(payload.mode, payload.won, payload.time_seconds, payload.lives_remaining)
    if payload.mode == "battle_ranked" and game.get("ranked_metrics"):
        rating = compute_ranked_rating(**game["ranked_metrics"])
    inactive = game.get("reward_eligible") is False
    if inactive:
        coins = 0
        rating = min(0, rating) if game.get("penalty_eligible") else 0
        entry.score = 0
    entry.coins_awarded = coins
    # Stable date for repeat receipts after restart.
    end = game.get("finished_at") or game.get("created_at")
    if end:
        entry.created_at = end.replace(tzinfo=timezone.utc).isoformat()
    key = f"settled_games.{game_id}"
    for _ in range(12):
        player = await get_player(nick)
        if not player:
            raise HTTPException(403, "Player not registered")
        if game_id in (player.get("settled_games") or {}):
            receipt = player["settled_games"][game_id]
            break
        if inactive:
            next_rating = max(0, int(player.get("rating", 500) if player.get("rating") is not None else 500) + rating)
            receipt = {"coins_awarded": 0, "rating_delta": next_rating - int(player.get("rating", 500) if player.get("rating") is not None else 500),
                       "new_unlocked": [], "proof_expires_at": game["expires_at"]}
            query = {"nickname_lower": nick.lower(), key: {"$exists": False},
                     "rating": player["rating"] if "rating" in player else {"$exists": False}}
            result = await db.players.update_one(query, {"$set": {"rating": next_rating, key: receipt}})
            if result.modified_count:
                break
            continue
        player = await ensure_daily(player)
        unlocked, stats = ach_get(player)
        st = dict(stats)
        won = payload.won
        mode = payload.mode
        lr, lt, ts, flags = payload.lives_remaining, payload.lives_total, payload.time_seconds, payload.flags
        st["games_played"] = int(st.get("games_played") or 0) + 1
        st["games_won"] = int(st.get("games_won") or 0) + int(won)
        st["win_streak"] = int(st.get("win_streak") or 0) + 1 if won else 0
        st["flags_total"] = int(st.get("flags_total") or 0) + flags_placed
        if mode in ("battle_simple", "battle_ranked", "lobby"):
            st["duels_played"] = int(st.get("duels_played") or 0) + 1
            st["duels_won"] = int(st.get("duels_won") or 0) + int(won)
            st["duel_streak"] = int(st.get("duel_streak") or 0) + 1 if won else 0
        if mode == "battle_ranked":
            st["ranked_played"] = int(st.get("ranked_played") or 0) + 1
        progress = dict(player.get("campaign_progress") or {})
        if mode == "campaign":
            k = str(payload.level_id)
            progress[k] = merge_campaign(progress.get(k), campaign_entry(payload))
            if won:
                st["campaign_wins"] = int(st.get("campaign_wins") or 0) + 1
                st["campaign_highest_level"] = max(int(st.get("campaign_highest_level") or 0), payload.level_id)
        st["coins_earned_total"] = int(st.get("coins_earned_total") or 0) + coins
        next_coins = int(player.get("coins") or 0) + coins
        next_rating = max(0, int(player.get("rating", 500) if player.get("rating") is not None else 500) + rating)
        after = {**player, "coins": next_coins, "rating": next_rating, "campaign_progress": progress,
                 "achievements_stats": st, "achievements_unlocked": unlocked}
        new = list(ach_should_unlock(after, payload=payload, coins_balance_after=next_coins, evidence=evidence) or [])
        patch = {"coins": next_coins, "rating": next_rating, "achievements_stats": st}
        if mode == "campaign":
            patch["campaign_progress"] = progress
        if mode == "battle_ranked" and game.get("opponent") and game.get("finished_at"):
            finished_epoch = int(game["finished_at"].replace(tzinfo=timezone.utc).timestamp())
            if finished_epoch >= int(player.get("last_opponent_at") or 0):
                patch.update(last_opponent=game["opponent"], last_opponent_at=finished_epoch)
        for aid in new:
            patch[f"achievements_unlocked.{aid}"] = int(now().timestamp() * 1000)
        receipt = {"coins_awarded": coins, "rating_delta": next_rating - int(player.get("rating", 500) if player.get("rating") is not None else 500),
                   "new_unlocked": new, "proof_expires_at": game["expires_at"]}
        patch[key] = receipt
        daily = {"gamesPlayed": 1, "gamesWon": int(won), "gamesLost": int(not won),
                 "flagsPlaced": flags_placed, "timePlayedSeconds": ts, "winsUnder60": int(won and board_cleared and 0 < ts < 60),
                 "winsUnder30": int(won and board_cleared and 0 < ts < 30),
                 "winsNoFlags": int(won and board_cleared and evidence.get("flags_placed") == 0),
                 "winsFlawless": int(won and board_cleared and lr >= lt), "winsWith1Life": int(won and board_cleared and lr == 1),
                 "campaignWins": int(won and mode == "campaign"), "safeRevealed": payload.safe_revealed or 0}
        # Serialize rewards, purchases, daily resets and other achievement updates.
        query = {"nickname_lower": nick.lower(), key: {"$exists": False}}
        for field in ("coins", "rating", "campaign_progress", "achievements_stats", "achievements_unlocked", "daily_window", "last_opponent", "last_opponent_at"):
            query[field] = player[field] if field in player else {"$exists": False}
        mutation = {"$set": patch, "$inc": {f"daily_progress.{k}": v for k,v in daily.items()}}
        stale = {}
        cutoff = now() - timedelta(days=1)
        for old_id, old_receipt in (player.get("settled_games") or {}).items():
            exp = old_receipt.get("proof_expires_at")
            if isinstance(exp, datetime) and exp.replace(tzinfo=timezone.utc) < cutoff:
                stale[f"settled_games.{old_id}"] = ""
        if stale:
            mutation["$unset"] = stale
        result = await db.players.update_one(query, mutation)
        if result.modified_count:
            break
    else:
        raise HTTPException(409, "Concurrent settlement, please retry")
    # Unique _id; repeated calls repair a missed leaderboard write without awarding again.
    if not inactive:
        await db.leaderboard.update_one({"_id": game_id}, {"$setOnInsert": entry.model_dump()}, upsert=True)
    updated = await get_player(nick)
    return {"ok": True, "entry": entry.model_dump(),
            **{k: receipt[k] for k in ("coins_awarded", "rating_delta", "new_unlocked")},
            "progress": (updated or {}).get("campaign_progress") or {}}


async def persist_duel(db, code, game, winner, mode):
    """Persist immutable server-derived result for each participant before announcing completion."""
    if not hasattr(game, "finish_lock"):
        game.finish_lock = asyncio.Lock()
    async with game.finish_lock:
        if getattr(game, "game_ids", None):
            return game.game_ids
        # Freeze the decision and timestamp before touching any database.
        if not hasattr(game, "finish_winner"):
            game.finish_winner = winner
            game.finish_at = now()
        winner = game.finish_winner
        for attempt in range(3):
            try:
                return await _persist_frozen_duel(db, code, game, winner, mode)
            except Exception:
                if attempt == 2:
                    raise
                await asyncio.sleep(.05 * (attempt + 1))


async def _persist_frozen_duel(db, code, game, winner, mode):
    game.finished = True
    game.ensure_player(game.host)
    game.ensure_player(game.guest)
    end = game.finish_at
    ts = max(1, int(end.timestamp()) - game.started_at_epoch)
    results, ids = {}, {}
    for nick, p in tuple(game.players.items()):
        other = game.guest if nick == game.host else game.host
        op = game.players[other]
        won = nick == winner
        p.done, p.won = True, won
        safe = p.safe_revealed()
        participated = p.started and safe > 0
        result = {"player": nick, "score": score_value(mode, safe, ts, p.lives, won) if participated else 0, "time_seconds": ts,
                  "won": won, "lives_remaining": p.lives, "safe_revealed": safe, "submitted_at": end.isoformat()}
        results["host_result" if nick == game.host else "guest_result"] = result
        if nick == "BOT" or nick == getattr(game, "bot_nick", None):
            continue
        gid = game.round_id + ("-h" if nick == game.host else "-g")
        ids[nick] = gid
        score = {"player_name": nick, "mode": mode, "difficulty": mode, "level_id": None,
                 "rows": p.rows, "cols": p.cols, "mines": p.mines_count, "flags": len(p.flags),
                 "score": result["score"], "time_seconds": ts, "lives_remaining": p.lives, "lives_total": p.lives_total,
                 "won": won, "lobby_code": code, "safe_revealed": safe}
        metrics = {"won": won, "lives_remaining": p.lives, "lives_total": p.lives_total, "time_seconds": ts,
                   "safe_revealed": safe, "opp_safe_revealed": op.safe_revealed(), "correct_flags": len(p.flags & p.mines),
                   "opp_correct_flags": len(op.flags & op.mines), "mines_total": p.mines_count, "opp_time_seconds": ts}
        evidence = {"board_cleared": bool(won and safe == p.total_safe()), "mine_count": p.mines_count,
                    "correct_flags": len(p.flags & p.mines)}
        if hasattr(p, "flag_history"):
            evidence["flags_placed"] = len(p.flag_history)
        await db.active_games.update_one({"game_id": gid}, {"$setOnInsert": {"game_id": gid, "owner": nick.lower(),
            "nickname": nick, "done": True, "verified_score": score, "ranked_metrics": metrics, "mode": mode,
            "achievement_evidence": evidence, "opponent": other.lower(), "reward_eligible": bool(participated),
            "penalty_eligible": bool(not won and op.started and op.safe_revealed() > 0),
            "created_at": end, "finished_at": end, "expires_at": end + timedelta(days=7)}}, upsert=True)
    # A late retry from an earlier round must never overwrite the new round.
    updated = await db.lobbies.update_one({"code": code,
        "$or": [{"round_id": game.round_id}, {"round_id": {"$exists": False}}]},
        {"$set": {**results, "status": "finished", "game_ids": ids, "round_id": game.round_id,
        "expires_at": end + timedelta(days=7)}})
    if not updated.matched_count:
        raise RuntimeError("Lobby round changed before result persistence")
    game.game_ids = ids
    return ids
