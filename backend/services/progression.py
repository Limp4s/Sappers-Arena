"""Pure game economy, achievement and daily progression rules.

Database IO is deliberately left at the API boundary.
"""
from datetime import datetime, timezone, timedelta
from typing import Any, List, Optional
import hashlib
import random

from .catalogs import SHOP_CATALOG, DAILY_TZ_OFFSET_HOURS, DAILY_QUESTS

def _compute_coins(mode: str, level_id, lives_remaining: int, lives_total: int, time_seconds: int, flags: int, won: bool) -> int:
    """Always-award coins after campaign games (win or lose)."""
    if mode == "campaign" and level_id is not None:
        lvl = int(level_id)
        lvl_win = int(lvl * 0.6)
        lvl_lose = int(lvl * 0.2)
        base_win = (8 + lvl_win + lives_remaining * 3) if won else 0
        base_lose = (2 + lvl_lose) if not won else 0
        time_bonus = 0
        if won and time_seconds > 0:
            target = max(45, lvl * 6)
            time_bonus = max(0, (target - time_seconds) // 12)
        flag_bonus = min(10, flags)
        return min(50, base_win + base_lose + time_bonus + flag_bonus)
    # Online duels: keep rewards small (about 3x lower than before), with a hard cap.
    if mode == "battle_ranked":
        return min(15, (8 + lives_remaining * 2) if won else 1)
    if mode == "battle_simple":
        return min(15, (6 + lives_remaining * 2) if won else 1)
    if mode == "lobby":
        return min(15, (5 + lives_remaining * 2) if won else 1)
    return 0


def _compute_rating_delta(mode: str, won: bool, time_seconds: int, lives_remaining: int) -> int:
    # Kept for backward compatibility (non-lobby ranked runs without lobby_code).
    if mode != "battle_ranked":
        return 0
    if won:
        return 10
    return -10


def _compute_ranked_duel_rating_delta(
    *,
    won: bool,
    lives_remaining: int,
    lives_total: int,
    time_seconds: int,
    safe_revealed: int,
    opp_safe_revealed: int,
    correct_flags: int,
    opp_correct_flags: int,
    mines_total: int,
    opp_time_seconds: Optional[int],
) -> int:
    # Winner: up to +50. Loser: at least -10.
    # Factors: progress (safe cells), correct flags, lives, speed vs opponent, perfect run bonus.
    lr = max(0, int(lives_remaining or 0))
    lt = max(1, int(lives_total or 1))
    sr = max(0, int(safe_revealed or 0))
    osr = max(0, int(opp_safe_revealed or 0))
    cf = max(0, int(correct_flags or 0))
    ocf = max(0, int(opp_correct_flags or 0))
    mt = max(1, int(mines_total or 1))

    progress_adv = sr - osr
    flag_adv = cf - ocf

    life_score = int(round((lr / lt) * 6))  # 0..6
    progress_score = max(-10, min(10, progress_adv // 4))
    flags_score = max(-10, min(10, flag_adv))

    speed_score = 0
    if opp_time_seconds is not None:
        try:
            dt = int(opp_time_seconds) - int(time_seconds)
            if dt > 0:
                speed_score = min(6, dt // 10)
        except Exception:
            speed_score = 0

    perfect = (cf >= mt) and (lr >= lt)
    perfect_speed = (opp_time_seconds is not None) and (speed_score > 0)
    perfect_bonus = 8 if (perfect and perfect_speed) else (4 if perfect else 0)

    if won:
        raw = 22 + life_score + max(0, progress_score) + max(0, flags_score) + speed_score + perfect_bonus
        return int(min(50, max(10, raw)))

    raw_loss = 12 + max(0, -progress_score) + max(0, -flags_score) + max(0, 6 - life_score)
    loss = int(min(50, max(10, raw_loss)))
    return -loss


def _daily_pick_active_quests(window_key: str, nickname_lower: str, n: int = 5) -> List[str]:
    ids = [q.get("id") for q in (DAILY_QUESTS or []) if q.get("id")]
    ids = [str(x) for x in ids if x]
    if not ids:
        return []
    n = max(1, min(int(n), len(ids)))
    try:
        seed = hashlib.sha256(f"{window_key}|{nickname_lower}".encode("utf-8")).digest()
        rnd = random.Random(int.from_bytes(seed[:8], "big", signed=False))
        rnd.shuffle(ids)
    except Exception:
        pass
    return ids[:n]


def _ach_blank_stats() -> dict:
    return {
        "games_played": 0,
        "games_won": 0,
        "win_streak": 0,
        "flags_total": 0,
        "duels_played": 0,
        "duels_won": 0,
        "duel_streak": 0,
        "ranked_played": 0,
        "campaign_wins": 0,
        "campaign_highest_level": 0,
        "coins_earned_total": 0,
        "daily_claims": 0,
        "daily_claim_streak": 0,
        "daily_claim_last_window": None,
    }


def _ach_get(player: dict) -> tuple[dict, dict]:
    unlocked = player.get("achievements_unlocked")
    if not isinstance(unlocked, dict):
        unlocked = {}
    stats = player.get("achievements_stats")
    if not isinstance(stats, dict):
        stats = _ach_blank_stats()
    else:
        base = _ach_blank_stats()
        base.update(stats)
        stats = base
    return unlocked, stats


def _ach_should_unlock(player_after: dict, payload: Optional[Any] = None, coins_balance_after: Optional[int] = None) -> list[str]:
    unlocked, st = _ach_get(player_after)
    ids: list[str] = []

    def add(i: str):
        if i and not unlocked.get(i):
            ids.append(i)

    gp = int(st.get("games_played") or 0)
    gw = int(st.get("games_won") or 0)
    ws = int(st.get("win_streak") or 0)
    ft = int(st.get("flags_total") or 0)
    dw = int(st.get("duels_won") or 0)
    dp = int(st.get("duels_played") or 0)
    dstreak = int(st.get("duel_streak") or 0)
    rp = int(st.get("ranked_played") or 0)
    cw = int(st.get("campaign_wins") or 0)
    chl = int(st.get("campaign_highest_level") or 0)
    ce = int(st.get("coins_earned_total") or 0)
    rating = int((player_after or {}).get("rating", 500) or 500)
    if coins_balance_after is None:
        coins_balance_after = int((player_after or {}).get("coins", 0) or 0)

    if gp >= 1: add("games_1")
    if gp >= 10: add("games_10")
    if gp >= 50: add("games_50")
    if gp >= 200: add("games_200")
    if gp >= 1000: add("games_1000")
    if gw >= 1: add("wins_1")

    if ws >= 3: add("streak_3")
    if ws >= 5: add("streak_5")
    if ws >= 10: add("streak_10")
    if ws >= 100: add("streak_100")

    if ft >= 1: add("flags_1")
    if ft >= 100: add("flags_100")
    if ft >= 1000: add("flags_1000")

    if dp >= 1: add("duels_1")
    if dw >= 1: add("duel_wins_1")
    if dw >= 10: add("duel_wins_10")
    if dw >= 50: add("duel_wins_50")
    if dstreak >= 5: add("duel_streak_5")
    if rp >= 10: add("ranked_10")

    if chl >= 1: add("campaign_1")
    if chl >= 10: add("campaign_10")
    if chl >= 100: add("campaign_half")
    if chl >= 200: add("campaign_complete")

    if rating >= 600: add("rating_600")
    if rating >= 1000: add("rating_1000")
    if rating >= 5000: add("rating_5000")
    if rating >= 10000: add("rating_10000")
    if rating >= 15000: add("rating_15000")

    if ce >= 10000: add("coins_earned_total_10000")
    if int(coins_balance_after or 0) >= 10000: add("coins_balance_10000")

    try:
        owned = set([str(x) for x in (player_after.get("owned_items") or []) if x])
        owned |= {"mine_default", "cell_default", "fx_default", "flag_default"}

        def _cat_ids(cat: str) -> set[str]:
            return set([k for k, v in (SHOP_CATALOG or {}).items() if (v or {}).get("category") == cat])

        if _cat_ids("mine") and _cat_ids("mine").issubset(owned):
            add("collect_mines_all")
        if _cat_ids("cell") and _cat_ids("cell").issubset(owned):
            add("collect_cells_all")
        if _cat_ids("explosion") and _cat_ids("explosion").issubset(owned):
            add("collect_fx_all")
        if _cat_ids("flag") and _cat_ids("flag").issubset(owned):
            add("collect_flags_all")

        all_shop = set([k for k in (SHOP_CATALOG or {}).keys() if k])
        if all_shop and all_shop.issubset(owned):
            add("collect_shop_all")
    except Exception:
        pass

    dc = int(st.get("daily_claims") or 0)
    dcs = int(st.get("daily_claim_streak") or 0)
    if dc >= 1: add("daily_claim_1")
    if dcs >= 5: add("daily_streak_5")

    if payload is not None:
        try:
            won = bool(payload.won)
            if won:
                ts = int(payload.time_seconds or 0)
                if ts > 0 and ts < 60: add("speed_win_60")
                if ts > 0 and ts < 30: add("speed_win_30")
                if ts > 0 and ts < 20: add("speed_win_20")
                if ts > 0 and ts < 10: add("speed_win_10")

                lr = int(payload.lives_remaining or 0)
                lt = int(payload.lives_total or 1)
                if lt > 0 and lr >= lt:
                    add("flawless_win")

                if int(payload.flags or 0) <= 0:
                    add("no_flags_win")

                if payload.mode == "campaign":
                    lvl = payload.level_id
                    if lvl is not None and int(lvl) >= 150 and lr == 1:
                        add("hard_lesson")
        except Exception:
            pass

    return list(dict.fromkeys(ids))


def _daily_now_local() -> datetime:
    return datetime.now(timezone.utc) + timedelta(hours=DAILY_TZ_OFFSET_HOURS)


def _daily_window_key(now_local: Optional[datetime] = None) -> str:
    d = now_local or _daily_now_local()
    w = 0 if d.hour < 12 else 1
    return f"{d.year:04d}-{d.month:02d}-{d.day:02d}-{w}"


def _daily_seconds_until_reset(now_local: Optional[datetime] = None) -> int:
    d = now_local or _daily_now_local()
    next_hour = 12 if d.hour < 12 else 24
    if next_hour == 24:
        nxt = datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=d.tzinfo) + timedelta(days=1)
    else:
        nxt = datetime(d.year, d.month, d.day, 12, 0, 0, tzinfo=d.tzinfo)
    return max(0, int((nxt - d).total_seconds()))


def _daily_blank_state(window_key: str) -> dict:
    return {
        "daily_window": window_key,
        "daily_active": [],
        "daily_progress": {
            "gamesPlayed": 0,
            "gamesWon": 0,
            "gamesLost": 0,
            "flagsPlaced": 0,
            "safeRevealed": 0,
            "timePlayedSeconds": 0,
            "winsUnder60": 0,
            "winsUnder30": 0,
            "winsNoFlags": 0,
            "winsFlawless": 0,
            "winsWith1Life": 0,
            "campaignWins": 0,
        },
        "daily_claimed": {},
    }


def _daily_prev_window_key(window_key: str) -> Optional[str]:
    try:
        parts = str(window_key).split("-")
    except Exception:
        parts = None
    if not parts or len(parts) != 4:
        return None
    try:
        y = int(parts[0])
        m = int(parts[1])
        d = int(parts[2])
        w = int(parts[3])
    except Exception:
        return None
    try:
        if w == 1:
            return f"{y:04d}-{m:02d}-{d:02d}-0"
        dt = datetime(y, m, d, 0, 0, 0, tzinfo=timezone.utc) - timedelta(days=1)
        return f"{dt.year:04d}-{dt.month:02d}-{dt.day:02d}-1"
    except Exception:
        return None


def _daily_quest_progress(state: dict, quest: dict) -> dict:
    st = state or {}
    q = quest or {}
    prog = st.get("daily_progress") or {}
    cur = int(prog.get(q.get("type"), 0) or 0)
    target = max(1, int(q.get("target", 1) or 1))
    done = cur >= target
    claimed = bool((st.get("daily_claimed") or {}).get(q.get("id")))
    return {"cur": cur, "target": target, "done": done, "claimed": claimed}


def _league_for_rating(rating: int) -> str:
    r = int(rating or 0)
    if r < 1000:
        return "wood"
    if r < 1500:
        return "stone"
    if r < 2500:
        return "bronze"
    if r < 4500:
        return "iron"
    if r < 8500:
        return "gold"
    if r <= 10000:
        return "diamond"
    return "top"
