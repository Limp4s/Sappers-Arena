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


# Keep compatibility exports for modules that import progression rules.
from .achievements import _ach_blank_stats, _ach_get, _ach_should_unlock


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
