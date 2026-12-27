"""Server-owned achievement catalog evaluation and atomic claim updates.

Achievement IDs/thresholds stay stable. Existing unlock receipts remain permanent.
Individual match feats require server-owned evidence, not client-reported scores.
"""
from datetime import datetime, timedelta, timezone
from typing import Optional, Any

from .catalogs import ACHIEVEMENTS, SHOP_CATALOG
from .secret_achievements import SECRET_IDS, revealed_details
from backend.core.auth import utc_datetime

# Shared definitions prevent a visible achievement from becoming impossible.
# Values are (metric, threshold), with one-off feats represented by a persisted bit.
THRESHOLDS = {
    **{f"games_{n}": ("games_played", n) for n in (1, 10, 50, 200, 1000)},
    "wins_1": ("games_won", 1),
    **{f"streak_{n}": ("win_streak", n) for n in (3, 5, 10, 100)},
    **{f"flags_{n}": ("flags_total", n) for n in (1, 100, 1000)},
    "duels_1": ("duels_played", 1),
    **{f"duel_wins_{n}": ("duels_won", n) for n in (1, 10, 50)},
    "duel_streak_5": ("duel_streak", 5),
    "ranked_10": ("ranked_played", 10),
    "campaign_1": ("campaign_levels_completed", 1),
    "campaign_10": ("campaign_levels_completed", 10),
    "campaign_50": ("campaign_levels_completed", 50),
    "campaign_half": ("campaign_levels_completed", 100),
    "campaign_complete": ("campaign_levels_completed", 200),
    **{f"rating_{n}": ("rating", n) for n in (600, 1000, 5000, 10000, 15000)},
    "coins_earned_total_10000": ("coins_earned_total", 10000),
    "coins_balance_10000": ("coins", 10000),
    "daily_claim_1": ("daily_claims", 1),
    "daily_streak_5": ("daily_claim_streak", 5),
    "skin_quartet": ("skin_categories", 4),
}

COLLECTIONS = {
    "collect_mines_all": "mine", "collect_cells_all": "cell", "collect_fx_all": "explosion",
    "collect_flags_all": "flag", "collect_shop_all": None,
}
FEATS = {"big_board_clear", "precise_25", "flawless_win", "no_flags_win", "hard_lesson", "precise_all_mines", "comeback_1hp",
         *[f"speed_win_{n}" for n in (60, 30, 20, 10)]}

# Existing saved stats are migrated by filling only missing keys.
def _ach_blank_stats():
    return dict.fromkeys(("games_played","games_won","win_streak","flags_total","duels_played",
                         "duels_won","duel_streak","ranked_played","campaign_wins","campaign_highest_level",
                         "coins_earned_total","daily_claims","daily_claim_streak"), 0) | {"daily_claim_last_window": None}


def _as_int(value, default=0):
    try:
        return max(0, int(value)) if value is not None else default
    except (ValueError, TypeError, OverflowError):
        return default


def _ach_get(player: dict) -> tuple[dict, dict]:
    unlocked = player.get("achievements_unlocked")
    stats = player.get("achievements_stats")
    return (dict(unlocked) if isinstance(unlocked, dict) else {},
            {**_ach_blank_stats(), **(stats if isinstance(stats, dict) else {})})


def collection_ids(category):
    return {k for k, v in SHOP_CATALOG.items() if category is None or v.get("category") == category}


def completed_levels(player):
    progress = player.get("campaign_progress") or {}
    if not isinstance(progress, dict):
        return set()
    levels = set()
    for key, entry in progress.items():
        try:
            level = int(key)
        except (ValueError, TypeError):
            continue
        if 1 <= level <= 200 and isinstance(entry, dict) and entry.get("completed") is True:
            levels.add(level)
    return levels


def achievement_defs():
    return [{**d, "target": THRESHOLDS[d["id"]][1] if d["id"] in THRESHOLDS else len(collection_ids(COLLECTIONS[d["id"]])) if d["id"] in COLLECTIONS else 0}
            for d in ACHIEVEMENTS]


SHOP_CATEGORIES = ("mine", "cell", "explosion", "flag")

def skin_category_counts(owned):
    return {category: len(owned & collection_ids(category)) for category in SHOP_CATEGORIES}


def metrics(player, coins_balance_after=None):
    _, stats = _ach_get(player)
    return {**stats,
            "rating": _as_int(player.get("rating"), 500),
            "coins": _as_int(player.get("coins") if coins_balance_after is None else coins_balance_after),
            "campaign_levels_completed": len(completed_levels(player)),
            "skin_categories": sum(count > 0 for count in skin_category_counts(set(player.get("owned_items") or [])).values())}


def progress_for(player: dict):
    unlocked, _ = _ach_get(player)
    values = metrics(player)
    owned = set(player.get("owned_items") or [])
    result = {}
    for d in achievement_defs():
        aid, target = d["id"], d["target"]
        if aid in SECRET_IDS:
            continue  # locked secret progress is never transmitted
        if aid in THRESHOLDS:
            current = _as_int(values.get(THRESHOLDS[aid][0]))
        elif aid in COLLECTIONS:
            current = len(owned & collection_ids(COLLECTIONS[aid]))
        else:
            current = int(bool(unlocked.get(aid)))
        result[aid] = target if target and unlocked.get(aid) else min(target, current) if target else current
    return result


# Keep public achievements visible, but do not disclose the exact balance,
# private coin totals, or daily-quest progress of another account.
PUBLIC_PROGRESS_METRICS = {
    "games_played", "games_won", "win_streak", "flags_total", "duels_played",
    "duels_won", "duel_streak", "ranked_played", "campaign_levels_completed", "rating", "skin_categories",
}


def public_state(player, nick=None, *, include_private_progress=False):
    unlocked, _ = _ach_get(player)
    known_ids = {d["id"] for d in ACHIEVEMENTS}
    known = {aid: ts for aid, ts in unlocked.items() if aid in known_ids and ts}
    progress = progress_for(player)
    if not include_private_progress:
        progress = {aid: value for aid, value in progress.items()
                    if aid in known or aid in COLLECTIONS or aid in FEATS
                    or THRESHOLDS.get(aid, (None,))[0] in PUBLIC_PROGRESS_METRICS}
    result = {"nickname": player.get("nickname") or nick, "unlocked": known,
              "unlocked_count": len(known), "progress": progress}
    if include_private_progress:
        result["revealed"] = revealed_details(known)
    return result


def _ach_should_unlock(player_after: dict, payload: Optional[Any] = None,
                       coins_balance_after: Optional[int] = None, *, evidence: Optional[dict] = None,
                       visit_at: Optional[datetime] = None) -> list[str]:
    unlocked, _ = _ach_get(player_after)
    values = metrics(player_after, coins_balance_after)
    earned = {aid for aid, (metric, target) in THRESHOLDS.items() if _as_int(values.get(metric)) >= target}
    owned = set(player_after.get("owned_items") or [])
    for aid, cat in COLLECTIONS.items():
        required = collection_ids(cat)
        if required and required.issubset(owned):
            earned.add(aid)
    if all(count >= 2 for count in skin_category_counts(owned).values()):
        earned.add("secret_10")

    # A visit is supplied by the authenticated server endpoint, never a request
    # value or client clock. Calendar checks do not run during public profile reads.
    visit = utc_datetime(visit_at)
    if visit:
        month_day = (visit.month, visit.day)
        if month_day == (1, 1):
            earned.add("secret_01")
        if month_day == (10, 31):
            earned.add("secret_02")
        if month_day == (2, 29):
            earned.add("secret_03")
        if visit.weekday() == 4 and visit.day == 13:
            earned.add("secret_04")
        if visit.hour < 4:
            earned.add("secret_05")
        created = utc_datetime(player_after.get("created_at"))
        if created and visit.year > created.year and month_day == (created.month, created.day):
            earned.add("secret_06")
    # A duel forfeit/timeout may count as a duel victory, but it does not
    # prove that the player cleared the board, had a clean solve, or marked all mines.
    ev = evidence or {}
    if payload is not None and payload.won and ev.get("board_cleared") is True:
        seconds = _as_int(payload.time_seconds)
        lives, lives_total = _as_int(payload.lives_remaining), _as_int(payload.lives_total)
        earned.update(f"speed_win_{n}" for n in (60,30,20,10) if 0 < seconds < n)
        if lives_total > 0 and lives == lives_total:
            earned.add("flawless_win")
        if "flags_placed" in ev and _as_int(ev["flags_placed"]) == 0:
            earned.add("no_flags_win")
        if lives == 1:
            earned.add("comeback_1hp")
            if payload.mode == "campaign" and _as_int(payload.level_id) >= 150:
                earned.add("hard_lesson")
        total_mines = _as_int(ev.get("mine_count"))
        correct_flags = _as_int(ev.get("correct_flags"))
        flag_count = _as_int(payload.flags)
        rows = _as_int(getattr(payload, "rows", None))
        cols = _as_int(getattr(payload, "cols", None))
        if total_mines >= 80 and rows * cols >= 400:
            earned.add("big_board_clear")
        if correct_flags >= 25 and correct_flags == flag_count:
            earned.add("precise_25")
        if correct_flags == flag_count == 7:
            earned.add("secret_07")
        if lives == 1 and total_mines >= 30:
            earned.add("secret_08")
        if (getattr(payload, "mode", "") in ("battle_simple", "battle_ranked", "lobby", "lobby_friend")
                and lives_total > 0 and lives == lives_total
                and "flags_placed" in ev and _as_int(ev["flags_placed"]) == 0):
            earned.add("secret_09")
        if total_mines > 0 and correct_flags == total_mines and flag_count == total_mines:
            earned.add("precise_all_mines")
    return [d["id"] for d in ACHIEVEMENTS if d["id"] in earned and not unlocked.get(d["id"])]


def game_evidence(game):
    """Use only the server's own board/flag state, never arbitrary client fields."""
    if "verified_score" in game:
        return dict(game.get("achievement_evidence") or {})
    mines = {tuple(p) for p in game.get("mine_positions", [])}
    revealed = {tuple(p) for p in game.get("revealed", [])}
    flags = {tuple(p) for p in game.get("flags", [])}
    history = game.get("flag_history")
    data = {"board_cleared": bool(game.get("won") and len(revealed-mines) == game["rows"]*game["cols"]-game["mine_count"]),
            "mine_count": game["mine_count"], "correct_flags": len(flags & mines)}
    if history is not None:
        data["flags_placed"] = len({tuple(p) for p in history})
    return data


def apply_daily_claim(player, coins, previous_window):
    """Compute achievement stats atomically with the corresponding daily claim."""
    _, st = _ach_get(player)
    wk = player.get("daily_window")
    last = st.get("daily_claim_last_window")
    st["daily_claims"] = _as_int(st.get("daily_claims")) + 1
    if wk and last != wk:
        st["daily_claim_streak"] = _as_int(st.get("daily_claim_streak")) + 1 if last and last == previous_window else 1
        st["daily_claim_last_window"] = wk
    st["coins_earned_total"] = _as_int(st.get("coins_earned_total")) + _as_int(coins)
    return st


def cas_fields(player, fields):
    return {field: player[field] if field in player else {"$exists": False} for field in fields}


def unlock_fields(ids, timestamp=None):
    ts = timestamp if timestamp is not None else int(datetime.now(timezone.utc).timestamp()*1000)
    return {f"achievements_unlocked.{aid}": ts for aid in ids}


async def recheck_and_persist(db, get_player, nick, *, visit_at=None):
    """Persist only real newly earned unlocks, never overwrite a first timestamp."""
    for _ in range(8):
        player = await get_player(nick)
        if not player:
            return []
        new = _ach_should_unlock(player, visit_at=visit_at)
        if not new:
            return []
        query = {"nickname_lower": player["nickname_lower"],
                 **cas_fields(player, ("achievements_unlocked","achievements_stats","owned_items","coins","rating","campaign_progress"))}
        result = await db.players.update_one(query, {"$set": unlock_fields(new)})
        if result.modified_count:
            return new
    return []


async def claim_daily_atomic(db, get_player, ensure_daily, nick, quest, previous_window, quest_progress):
    """Claim the daily reward and accompanying achievement stats in one player CAS.

    The caller returns the updated state, and uses the returned IDs for its toast.
    Claims on the expired window fail instead of silently consuming a new day's quest.
    """
    from fastapi import HTTPException
    qid = quest["id"]
    coins = _as_int(quest.get("rewardCoins"))
    original_window = None
    for _ in range(12):
        player = await get_player(nick)
        if not player:
            raise HTTPException(403, "Player not registered.")
        player = await ensure_daily(player)
        window = player.get("daily_window")
        if original_window is None:
            original_window = window
        if original_window != window:
            raise HTTPException(409, "Quest window changed.")
        if qid not in (player.get("daily_active") or []):
            raise HTTPException(409, "Quest is not active in this window.")
        qp = quest_progress(player, quest)
        if not qp["done"] or qp["claimed"]:
            raise HTTPException(409, "Quest not completed or already claimed.")
        st = apply_daily_claim(player, coins, previous_window(window))
        after = {**player, "achievements_stats": st, "coins": _as_int(player.get("coins")) + coins}
        new = _ach_should_unlock(after)
        query = {"nickname_lower": player["nickname_lower"], "daily_window": window,
                 "daily_active": qid, f"daily_claimed.{qid}": {"$ne": True},
                 **cas_fields(player, ("coins","achievements_stats","achievements_unlocked","daily_progress",
                                        "campaign_progress","rating","owned_items"))}
        patch = {f"daily_claimed.{qid}": True, "coins": after["coins"], "achievements_stats": st, **unlock_fields(new)}
        result = await db.players.update_one(query, {"$set": patch})
        if result.modified_count:
            return {"coins": coins, "new_unlocked": new}
    raise HTTPException(409, "Concurrent claim, please retry.")
