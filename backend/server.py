from fastapi import FastAPI, APIRouter, Query, HTTPException, Header, Cookie, Depends, WebSocket, WebSocketDisconnect, Path as FPath, Response, Request
from fastapi.middleware.gzip import GZipMiddleware
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError
from bson import ObjectId
import os, logging, re, random, string, hashlib, secrets
import certifi
from pathlib import Path as PathlibPath
from pydantic import BaseModel, Field, ConfigDict
from typing import List, Optional, Dict, Any
import uuid
from datetime import datetime, timezone, timedelta
import asyncio
import base64
import json
import math
try:
    from .core.auth import hash_password as _hash_password, verify_password as _verify_password, validate_password as _validate_password, generate_random_password as _generate_random_password, password_needs_upgrade, authenticate_session, create_session
    from .core.indexes import ensure_indexes
    from .core.database import mongo_client_options, next_player_num
    from .services.catalogs import ACHIEVEMENTS, DAILY_QUESTS, DAILY_TZ_OFFSET_HOURS, SHOP_CATALOG, STARTER_COINS
    from .services.progression import _ach_blank_stats, _ach_get, _ach_should_unlock, _compute_coins, _compute_ranked_duel_rating_delta, _compute_rating_delta, _daily_blank_state, _daily_now_local, _daily_pick_active_quests, _daily_prev_window_key, _daily_quest_progress, _daily_seconds_until_reset, _daily_window_key, _league_for_rating
except ImportError:
    from core.auth import hash_password as _hash_password, verify_password as _verify_password, validate_password as _validate_password, generate_random_password as _generate_random_password, password_needs_upgrade, authenticate_session, create_session
    from core.indexes import ensure_indexes
    from core.database import mongo_client_options, next_player_num
    from services.catalogs import ACHIEVEMENTS, DAILY_QUESTS, DAILY_TZ_OFFSET_HOURS, SHOP_CATALOG, STARTER_COINS
    from services.progression import _ach_blank_stats, _ach_get, _ach_should_unlock, _compute_coins, _compute_ranked_duel_rating_delta, _compute_rating_delta, _daily_blank_state, _daily_now_local, _daily_pick_active_quests, _daily_prev_window_key, _daily_quest_progress, _daily_seconds_until_reset, _daily_window_key, _league_for_rating
try:
    from . import game_authority as authority
except ImportError:
    import game_authority as authority
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded


logger = logging.getLogger(__name__)


BOT_NICK = "BOT"


ROOT_DIR = PathlibPath(__file__).parent
if not os.environ.get('MONGO_URL') or not os.environ.get('DB_NAME'):
    load_dotenv(ROOT_DIR / '.env', override=False)
# Legacy server.env can be loaded explicitly for local development; never select it implicitly.
if os.environ.get('SAPPERS_ENV_FILE') == 'server.env':
    load_dotenv(ROOT_DIR / 'server.env', override=False)
COOKIE_SECURE = os.environ.get('COOKIE_SECURE', 'true').lower() != 'false'
COOKIE_SAMESITE = 'lax'


def _get_cors_origins() -> List[str]:
    raw = os.environ.get('CORS_ORIGINS', '*')
    if raw is None:
        return ['*']
    raw = str(raw).strip()
    if raw == '' or raw == '*':
        return ['*']
    parts = [p.strip() for p in raw.split(',')]
    parts = [p for p in parts if p]
    return parts or ['*']


def _cors_allow_credentials(origins: List[str]) -> bool:
    # Browsers require a specific Access-Control-Allow-Origin when credentials are enabled.
    # If we allow '*', we must not enable credentials, otherwise CORS will be blocked.
    return not (len(origins) == 1 and origins[0] == '*')


mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url, **mongo_client_options(mongo_url))
db = client[os.environ['DB_NAME']]


async def _ensure_indexes():
    await ensure_indexes(db)


# Rate limiter setup
limiter = Limiter(key_func=get_remote_address)
app = FastAPI()
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

cors_origins = _get_cors_origins()
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=_cors_allow_credentials(cors_origins),
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(GZipMiddleware, minimum_size=1000)
api_router = APIRouter(prefix="/api")


@app.on_event("startup")
async def startup_event():
    await _ensure_indexes()

ADMIN_NICKS = {"limp4"}
ROOT_ADMIN_NICK_LOWER = "limp4"


@api_router.get("/health")
async def health():
    return {
        "ok": True,
        "service": "sappers-arena",
        "commit": os.getenv("RENDER_GIT_COMMIT") or os.getenv("GIT_COMMIT"),
        "build": os.getenv("RENDER_SERVICE_ID"),
    }


def _serialize_cells(cells: set, mines: set, adj: List[List[int]], revealed: set, flags: set, exploded: Optional[tuple] = None) -> List[dict]:
    out: List[dict] = []
    for (r, c) in cells:
        try:
            out.append(_serialize_cell(int(r), int(c), mines, adj, revealed, flags, exploded=exploded))
        except Exception:
            pass
    return out

NICK_PATTERN = re.compile(r"^[\w\-]{3,20}$", re.UNICODE)



# ---------------- Helpers ----------------





def _validate_nick(nick: str) -> str:
    if not NICK_PATTERN.match(nick or ""):
        raise HTTPException(status_code=422, detail="Nickname must be 3-20 characters (letters from any alphabet, digits, _, -).")
    return nick




async def _get_player(nick: str):
    return await db.players.find_one({"nickname_lower": (nick or "").lower()}, {"_id": 0})


async def _next_player_num() -> int:
    return await next_player_num(db)


async def _ensure_player_ids(player: dict) -> dict:
    if not player:
        return player
    nickname = player.get("nickname_lower")
    if not player.get("player_uuid"):
        await db.players.update_one({"nickname_lower": nickname, "player_uuid": player.get("player_uuid")},
                                    {"$set": {"player_uuid": str(uuid.uuid4())}})
    if player.get("player_num") is None:
        await db.players.update_one({"nickname_lower": nickname, "player_num": None},
                                    {"$set": {"player_num": await _next_player_num()}})
    return await _get_player(nickname)


def _is_admin_nick(nick: str) -> bool:
    return (nick or "").lower() in ADMIN_NICKS


def _is_root_admin(nick: str) -> bool:
    return (nick or "").lower() == ROOT_ADMIN_NICK_LOWER


def _sanitize_player(doc: dict) -> dict:
    if not doc: return None
    doc = dict(doc)
    doc.pop("_id", None)
    doc.pop("nickname_lower", None)
    doc.pop("password_hash", None)
    for key in ("settled_games", "auth_version", "session_hash", "session_token"):
        doc.pop(key, None)
    doc.setdefault("player_uuid", None)
    doc.setdefault("player_num", None)
    doc.setdefault("coins", STARTER_COINS)
    doc.setdefault("owned_items", [])
    doc.setdefault("rating", 500)
    doc.setdefault("onboarding_done", False)
    try:
        doc["rating"] = max(0, int(doc.get("rating", 500) if doc.get("rating") is not None else 500))
    except Exception:
        doc["rating"] = 500
    return doc


def _public_player(doc: dict) -> dict:
    player = _sanitize_player(doc)
    public = ("nickname", "player_uuid", "player_num", "is_admin", "rating", "owned_items",
              "league", "ranked_place", "achievements_stats", "achievements_unlocked")
    return {key: player[key] for key in public if key in player}


def _parse_iso_to_epoch_seconds(v: Optional[str]) -> Optional[int]:
    if not v:
        return None
    try:
        dt = datetime.fromisoformat(v.replace('Z', '+00:00'))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp())
    except Exception:
        return None


async def _create_session(nick: str, response: Response) -> str:
    return await create_session(db, nick, response, secure=COOKIE_SECURE, same_site=COOKIE_SAMESITE)


async def require_session(
    x_session_token: Optional[str] = Header(default=None, alias="X-Session-Token"),
    session_token: Optional[str] = Cookie(default=None, alias="session_token"),
) -> str:
    token = x_session_token or session_token
    if not token:
        raise HTTPException(status_code=401, detail="Missing session token.")
    nickname = await authenticate_session(db, token)
    if not nickname:
        raise HTTPException(status_code=401, detail="Invalid or expired session.")
    return nickname




















async def _ach_recheck_and_persist(nick: str):
    try:
        player = await _get_player(nick)
        if not player:
            return
        unlocked, st = _ach_get(player)
        coins_after = int((player.get("coins") or 0))
        player_after = {**player, "achievements_unlocked": unlocked, "achievements_stats": st}
        to_unlock = _ach_should_unlock(player_after, payload=None, coins_balance_after=coins_after)
        if not to_unlock:
            return
        ts = int(datetime.now(timezone.utc).timestamp() * 1000)
        set_doc: Dict[str, Any] = {}
        for aid in to_unlock:
            set_doc[f"achievements_unlocked.{aid}"] = ts
        await db.players.update_one(
            {"nickname_lower": (player.get("nickname_lower") or (nick or "").lower())},
            {"$set": set_doc},
        )
    except Exception:
        return












async def _ensure_daily_window(player: dict) -> dict:
    if not player:
        return player
    wk = _daily_window_key()
    nickname = player.get("nickname_lower")
    for _ in range(3):
        if player.get("daily_window") == wk:
            break
        patch = _daily_blank_state(wk)
        patch["daily_active"] = _daily_pick_active_quests(wk, nickname or "", 5)
        result = await db.players.update_one(
            {"nickname_lower": nickname, "daily_window": player.get("daily_window")},
            {"$set": patch},
        )
        if result.matched_count:
            player = {**player, **patch}
            break
        player = await _get_player(nickname)
        if not player:
            raise HTTPException(status_code=404, detail="Player not found.")
    if player.get("daily_window") != wk:
        raise HTTPException(status_code=409, detail="Daily window changed; refresh and retry.")
    if not isinstance(player.get("daily_progress"), dict):
        player["daily_progress"] = _daily_blank_state(wk)["daily_progress"]
    if not isinstance(player.get("daily_claimed"), dict):
        player["daily_claimed"] = {}
    if not isinstance(player.get("daily_active"), list) or not player.get("daily_active"):
        active = _daily_pick_active_quests(wk, nickname or "", 5)
        await db.players.update_one(
            {"nickname_lower": nickname, "daily_window": wk, "daily_active": player.get("daily_active")},
            {"$set": {"daily_active": active}},
        )
        player["daily_active"] = active
    return player




# ---------------- Models ----------------

class ScoreCreate(BaseModel):
    player_name: str = Field(..., min_length=3, max_length=20)
    difficulty: str = Field(..., min_length=1, max_length=32)
    mode: str = Field(default="classic", min_length=1, max_length=32)
    level_id: Optional[int] = Field(default=None, ge=0, le=999)
    rows: Optional[int] = Field(default=None, ge=3, le=40)
    cols: Optional[int] = Field(default=None, ge=3, le=40)
    mines: Optional[int] = Field(default=None, ge=1, le=500)
    flags: int = Field(default=0, ge=0, le=500)
    score: int = Field(..., ge=0)
    time_seconds: int = Field(..., ge=0)
    lives_remaining: int = Field(..., ge=0, le=99)
    lives_total: int = Field(default=3, ge=1, le=99)
    won: bool
    lobby_code: Optional[str] = Field(default=None, max_length=16)
    safe_revealed: Optional[int] = Field(default=None, ge=0, le=5000)


class Score(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    player_name: str
    difficulty: str
    mode: str = "classic"
    level_id: Optional[int] = None
    rows: Optional[int] = None
    cols: Optional[int] = None
    mines: Optional[int] = None
    flags: int = 0
    score: int
    time_seconds: int
    lives_remaining: int
    lives_total: int = 3
    won: bool
    lobby_code: Optional[str] = None
    safe_revealed: Optional[int] = None
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    coins_awarded: int = 0


class DailyClaimRequest(BaseModel):
    quest_id: str = Field(..., min_length=1, max_length=40)


class GameCreateRequest(BaseModel):
    rows: int = Field(..., ge=3, le=40)
    cols: int = Field(..., ge=3, le=40)
    mines: int = Field(..., ge=1, le=500)
    lives: int = Field(default=3, ge=1, le=99)
    mode: str = Field(default="battle_ranked", min_length=1, max_length=32)
    lobby_code: Optional[str] = Field(default=None, max_length=16)


class GameClickRequest(BaseModel):
    game_id: str = Field(..., min_length=1, max_length=100)
    row: int = Field(..., ge=0, le=39)
    col: int = Field(..., ge=0, le=39)
    action: str = Field(default="open", pattern="^(open|flag)$")


class RegisterRequest(BaseModel):
    nickname: str = Field(..., min_length=3, max_length=20)
    password: str = Field(..., min_length=8, max_length=100)


class LoginRequest(BaseModel):
    nickname: str = Field(..., min_length=3, max_length=20)
    password: str = Field(..., min_length=1, max_length=100)


class ChangePasswordRequest(BaseModel):
    old_password: str = Field(..., min_length=1, max_length=100)
    new_password: str = Field(..., min_length=8, max_length=100)


class PurchaseRequest(BaseModel):
    item_id: str = Field(..., min_length=1, max_length=40)


class LobbyCreateRequest(BaseModel):
    mode: str = Field(..., min_length=1, max_length=32)   # lobby_friend | battle_simple | battle_ranked
    public: bool = True
    rows: int = Field(..., ge=5, le=20)
    cols: int = Field(..., ge=5, le=20)
    mines: int = Field(..., ge=1, le=500)
    lives: int = Field(default=3, ge=1, le=10)
    narc: bool = False
    random_mode: bool = False
    no_flags: bool = False


class CampaignLevelResultRequest(BaseModel):
    level_id: int = Field(..., ge=1, le=10000)
    stars: int = Field(default=0, ge=0, le=3)
    bestScore: int = Field(default=0, ge=0, le=1_000_000_000)
    bestTime: Optional[int] = Field(default=None, ge=0, le=1_000_000_000)
    completed: bool = False
    won: bool = False
    time_seconds: int = Field(default=0, ge=0, le=1_000_000_000)
    lives_remaining: int = Field(default=0, ge=0, le=10)
    lives_total: int = Field(default=1, ge=1, le=10)
    flags: int = Field(default=0, ge=0, le=1_000_000_000)


# ---------------- Routes ----------------

@api_router.get("/")
async def root():
    return {"message": "Mine Grid API online"}


@api_router.get("/campaign/progress")
async def get_campaign_progress(nick: str = Depends(require_session)):
    player = await _get_player(nick)
    if not player:
        # Backward compatibility for legacy docs that may not have nickname_lower.
        legacy = await db.players.find_one({"nickname": nick}, {"_id": 0})
        if legacy:
            await db.players.update_one(
                {"nickname": nick},
                {"$set": {"nickname_lower": (nick or "").lower()}},
            )
            player = legacy
    if not player:
        raise HTTPException(status_code=404, detail="Player not found.")
    return {"progress": player.get("campaign_progress") or {}}


def _merge_campaign_entry(prev: Optional[dict], incoming: dict) -> dict:
    prev = prev or {}
    stars = max(int(prev.get("stars", 0) or 0), int(incoming.get("stars", 0) or 0))
    best_score = max(int(prev.get("bestScore", 0) or 0), int(incoming.get("bestScore", 0) or 0))

    prev_bt = prev.get("bestTime")
    inc_bt = incoming.get("bestTime")
    best_time = prev_bt
    if inc_bt is not None:
        if prev_bt is None:
            best_time = int(inc_bt)
        else:
            best_time = min(int(prev_bt), int(inc_bt))

    completed = bool(prev.get("completed") or incoming.get("completed"))
    return {
        "stars": stars,
        "bestScore": best_score,
        "bestTime": best_time,
        "completed": completed,
    }


@api_router.post("/campaign/level_result")
async def submit_campaign_level_result(payload: authority.FinishGame, nick: str = Depends(require_session)):
    game = await authority.verified_game(db, nick, payload.game_id)
    if game.get("mode") != "campaign":
        raise HTTPException(400, "Not a campaign game")
    result = await _settle_verified_game(nick, payload.game_id)
    return result

# --- Auth / Players ---

@api_router.get("/players/check")
async def check_nickname(nickname: str = Query(..., min_length=1, max_length=30)):
    try:
        _validate_nick(nickname)
    except HTTPException:
        return {"available": False, "valid": False, "reason": "invalid_format"}
    existing = await _get_player(nickname)
    return {
        "available": existing is None,
        "valid": True,
        "is_admin_nick": _is_admin_nick(nickname),
        "reason": "taken" if existing else "ok",
    }


@api_router.post("/players/register")
@limiter.limit("5/minute")
async def register_player(request: Request, payload: RegisterRequest, response: Response):
    nick = _validate_nick(payload.nickname)
    _validate_password(payload.password)
    if _is_admin_nick(nick) or (nick or "").lower() == ROOT_ADMIN_NICK_LOWER:
        raise HTTPException(status_code=403, detail="This nickname is reserved.")
    if await _get_player(nick):
        raise HTTPException(status_code=409, detail=f"Nickname '{nick}' is already taken.")
    doc = {
        "player_uuid": str(uuid.uuid4()),
        "player_num": await _next_player_num(),
        "nickname": nick,
        "nickname_lower": nick.lower(),
        "password_hash": _hash_password(payload.password),
        "is_admin": False,
        "coins": STARTER_COINS,
        "owned_items": [],
        "rating": 500,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "onboarding_done": False,
    }
    try:
        await db.players.insert_one(doc)
    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail="Nickname already taken.")
    token = await _create_session(nick, response)
    return {"player": _sanitize_player(doc), "token": token}


@api_router.post("/players/login")
@limiter.limit("10/minute")
async def login_player(request: Request, payload: LoginRequest, response: Response):
    player = await _get_player(payload.nickname)
    if not player:
        raise HTTPException(status_code=401, detail="Invalid credentials.")
    stored = player.get("password_hash")
    if not _verify_password(payload.password, stored):
        raise HTTPException(status_code=401, detail="Invalid credentials.")
    player = await _ensure_player_ids(player)
    if password_needs_upgrade(stored):
        new_hash = _hash_password(payload.password)
        await db.players.update_one(
            {"nickname_lower": player["nickname_lower"], "password_hash": stored},
            {"$set": {"password_hash": new_hash}}
        )
    token = await _create_session(player["nickname"], response)
    return {"player": _sanitize_player(player), "token": token}


@api_router.post("/players/logout")
async def logout_player(
    x_session_token: Optional[str] = Header(default=None, alias="X-Session-Token"),
    session_token: Optional[str] = Cookie(default=None, alias="session_token"),
    response: Response = None
):
    token = x_session_token or session_token
    if token:
        await db.sessions.delete_one({"token": token})
    if response:
        response.delete_cookie(key="session_token", httponly=True, secure=COOKIE_SECURE, samesite=COOKIE_SAMESITE)
    return {"ok": True}


@api_router.post("/players/onboarding-done")
async def mark_onboarding_done(nick: str = Depends(require_session)):
    """Mark onboarding as done for the current player."""
    await db.players.update_one(
        {"nickname_lower": nick.lower()},
        {"$set": {"onboarding_done": True}}
    )
    return {"ok": True}


@api_router.post("/players/change-password")
async def change_password(payload: ChangePasswordRequest, nick: str = Depends(require_session), response: Response = None):
    player = await _get_player(nick)
    if not player:
        raise HTTPException(status_code=404, detail="Player not found.")
    if not _verify_password(payload.old_password, player.get("password_hash", "")):
        raise HTTPException(status_code=401, detail="Old password incorrect.")
    _validate_password(payload.new_password)
    await db.players.update_one(
        {"nickname_lower": player["nickname_lower"]},
        {"$set": {"password_hash": _hash_password(payload.new_password)}},
    )
    # Invalidate other sessions
    await db.sessions.delete_many({"nickname": nick})
    new_token = await _create_session(nick, response)
    return {"ok": True, "token": new_token}


@api_router.get("/me")
async def me(nick: str = Depends(require_session)):
    await _ach_recheck_and_persist(nick)
    player = await _get_player(nick)
    player = await _ensure_player_ids(player)
    out = _sanitize_player(player)
    try:
        rating = max(0, int(out.get("rating", 500) if out.get("rating") is not None else 500))
        place = (await db.players.count_documents({"rating": {"$gt": rating}})) + 1
        out["league"] = "top500" if (place <= 500 and rating > 10000) else _league_for_rating(rating)
        out["ranked_place"] = int(place) if place <= 500 else None
    except Exception:
        out["league"] = _league_for_rating(max(0, int(out.get("rating", 500) if out.get("rating") is not None else 500)))
        out["ranked_place"] = None
    return out


async def _require_admin(nick: str):
    me_player = await _get_player(nick)
    if not me_player or me_player.get("is_admin") is not True:
        raise HTTPException(status_code=403, detail="Admin privileges required.")
    return me_player


@api_router.get("/players/{nickname}")
async def get_player_public(nickname: str):
    doc = await _get_player(nickname)
    if not doc:
        raise HTTPException(status_code=404, detail="Player not found.")
    return _public_player(doc)


@api_router.get("/players/by-num/{player_num}")
async def get_player_by_num(player_num: int = FPath(..., ge=0, le=2000000)):
    pn = int(player_num)
    doc = await db.players.find_one({"player_num": pn}, {"_id": 0})
    if not doc:
        doc = await db.players.find_one({"player_num_prev": pn}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Player not found.")
    doc = await _ensure_player_ids(doc)
    return _public_player(doc)


# --- Friends ---

@api_router.get("/friends")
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


@api_router.post("/friends/request")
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
        await db.players.update_one(
            {"nickname_lower": nick.lower()},
            {"$pull": {"friend_requests_pending": target_nick}, "$addToSet": {"friends": target_nick}}
        )
        await db.players.update_one(
            {"nickname_lower": target_nick.lower()},
            {"$pull": {"friend_requests_sent": nick}, "$addToSet": {"friends": nick}}
        )
        return {"ok": True, "auto_accepted": True}

    # Send request
    await db.players.update_one(
        {"nickname_lower": nick.lower()},
        {"$addToSet": {"friend_requests_sent": target_nick}}
    )
    await db.players.update_one(
        {"nickname_lower": target_nick.lower()},
        {"$addToSet": {"friend_requests_pending": nick}}
    )
    return {"ok": True}


@api_router.post("/friends/accept")
async def accept_friend_request(payload: dict, nick: str = Depends(require_session)):
    target_nick = (payload.get("nickname") or "").strip()
    if not target_nick:
        raise HTTPException(status_code=400, detail="Nickname required.")
    player = await _get_player(nick)
    if not player:
        raise HTTPException(status_code=404, detail="Player not found.")

    # Remove from pending and add to friends
    await db.players.update_one(
        {"nickname_lower": nick.lower()},
        {"$pull": {"friend_requests_pending": target_nick}, "$addToSet": {"friends": target_nick}}
    )
    # Add to target's friends and remove from sent
    await db.players.update_one(
        {"nickname_lower": target_nick.lower()},
        {"$pull": {"friend_requests_sent": nick}, "$addToSet": {"friends": nick}}
    )
    return {"ok": True}


@api_router.post("/friends/reject")
async def reject_friend_request(payload: dict, nick: str = Depends(require_session)):
    target_nick = (payload.get("nickname") or "").strip()
    if not target_nick:
        raise HTTPException(status_code=400, detail="Nickname required.")
    player = await _get_player(nick)
    if not player:
        raise HTTPException(status_code=404, detail="Player not found.")

    # Remove from pending
    await db.players.update_one(
        {"nickname_lower": nick.lower()},
        {"$pull": {"friend_requests_pending": target_nick}}
    )
    # Remove from target's sent
    await db.players.update_one(
        {"nickname_lower": target_nick.lower()},
        {"$pull": {"friend_requests_sent": nick}}
    )
    return {"ok": True}


@api_router.post("/friends/remove")
async def remove_friend(payload: dict, nick: str = Depends(require_session)):
    target_nick = (payload.get("nickname") or "").strip()
    if not target_nick:
        raise HTTPException(status_code=400, detail="Nickname required.")
    player = await _get_player(nick)
    if not player:
        raise HTTPException(status_code=404, detail="Player not found.")
    friends = player.get("friends") or []
    friends = [f for f in friends if f.lower() != target_nick.lower()]
    await db.players.update_one(
        {"nickname_lower": nick.lower()},
        {"$set": {"friends": friends}}
    )
    # Also remove from target's friends
    await db.players.update_one(
        {"nickname_lower": target_nick.lower()},
        {"$pull": {"friends": nick}}
    )
    return {"ok": True}


@api_router.get("/achievements/defs")
async def get_achievement_defs():
    return {"achievements": ACHIEVEMENTS}


@api_router.get("/achievements/me")
async def get_my_achievements(nick: str = Depends(require_session)):
    await _ach_recheck_and_persist(nick)
    player = await _get_player(nick)
    if not player:
        raise HTTPException(status_code=404, detail="Player not found.")
    unlocked, _st = _ach_get(player)
    return {
        "nickname": player.get("nickname") or nick,
        "unlocked": unlocked,
        "unlocked_count": len(list(unlocked.keys())),
    }


@api_router.get("/achievements/{nickname}")
async def get_player_achievements_public(nickname: str):
    player = await _get_player(nickname)
    if not player:
        raise HTTPException(status_code=404, detail="Player not found.")
    unlocked, _st = _ach_get(player)
    return {
        "nickname": player.get("nickname") or nickname,
        "unlocked": unlocked,
        "unlocked_count": len(list(unlocked.keys())),
    }


# --- Shop ---

@api_router.get("/shop/items")
async def list_shop_items():
    return [{"id": k, **v} for k, v in SHOP_CATALOG.items()]


@api_router.post("/shop/purchase")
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
    result = await db.players.update_one(
        {"nickname_lower": player["nickname_lower"], "coins": {"$gte": item["price"]},
         "owned_items": {"$ne": payload.item_id}},
        {"$inc": {"coins": -item["price"]}, "$addToSet": {"owned_items": payload.item_id}},
    )
    if not result.matched_count:
        raise HTTPException(status_code=409, detail="Purchase changed; refresh and try again.")
    await _ach_recheck_and_persist(nick)
    updated = await _get_player(nick)
    return {"ok": True, "item_id": payload.item_id, "player": _sanitize_player(updated)}


# --- Leaderboard ---

@api_router.post("/leaderboard")
@limiter.limit("10/second")
async def submit_score(request: Request, payload: authority.FinishGame, nick: str = Depends(require_session)):
    return await _settle_verified_game(nick, payload.game_id)


async def _settle_verified_game(nick: str, game_id: str):
    return await authority.settle_game(db, nick, game_id, score_model=ScoreCreate, entry_model=Score,
        get_player=_get_player, ensure_daily=_ensure_daily_window, compute_coins=_compute_coins,
        compute_rating=_compute_rating_delta, compute_ranked_rating=_compute_ranked_duel_rating_delta,
        ach_get=_ach_get, ach_should_unlock=_ach_should_unlock, merge_campaign=_merge_campaign_entry)

@api_router.get("/daily/state")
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


@api_router.post("/daily/claim")
async def claim_daily(req: DailyClaimRequest, nick: str = Depends(require_session)):
    qid = (req.quest_id or "").strip()
    q = next((x for x in DAILY_QUESTS if x.get("id") == qid), None)
    if not q:
        raise HTTPException(status_code=404, detail="Quest not found.")

    player = await _get_player(nick)
    if not player:
        raise HTTPException(status_code=403, detail="Player not registered.")

    player = await _ensure_daily_window(player)
    active_ids = player.get("daily_active") or []
    if qid not in set([str(x) for x in active_ids if x]):
        raise HTTPException(status_code=409, detail="Quest is not active in this window.")
    qp = _daily_quest_progress(player, q)
    if not qp.get("done"):
        raise HTTPException(status_code=409, detail="Quest not completed.")
    if qp.get("claimed"):
        raise HTTPException(status_code=409, detail="Already claimed.")

    coins = max(0, int(q.get("rewardCoins") or 0))
    update_doc: Dict[str, Any] = {"$set": {f"daily_claimed.{qid}": True}}
    if coins:
        update_doc["$inc"] = {"coins": coins}
    result = await db.players.update_one(
        {"nickname_lower": player["nickname_lower"], "daily_window": player.get("daily_window"),
         "daily_active": qid, f"daily_claimed.{qid}": {"$ne": True}},
        update_doc)
    if not result.matched_count:
        raise HTTPException(status_code=409, detail="Quest already claimed or window changed.")

    # Achievements from daily claim
    new_unlocked: List[str] = []
    try:
        updated0 = await _get_player(nick)
        updated0 = await _ensure_daily_window(updated0)
        unlocked, st = _ach_get(updated0)
        wk = updated0.get("daily_window")
        last_wk = st.get("daily_claim_last_window")
        next_st = dict(st)
        if wk and wk != last_wk:
            next_st["daily_claims"] = int(next_st.get("daily_claims") or 0) + 1
            prev = _daily_prev_window_key(str(wk))
            if last_wk and prev and str(last_wk) == str(prev):
                next_st["daily_claim_streak"] = int(next_st.get("daily_claim_streak") or 0) + 1
            else:
                next_st["daily_claim_streak"] = 1
            next_st["daily_claim_last_window"] = wk
        next_st["coins_earned_total"] = int(next_st.get("coins_earned_total") or 0) + max(0, int(coins or 0))

        coins_after = int((updated0.get("coins") or 0))
        player_after = {**updated0, "achievements_unlocked": unlocked, "achievements_stats": next_st}
        to_unlock = _ach_should_unlock(player_after, payload=None, coins_balance_after=coins_after)
        new_unlocked = list(to_unlock or [])
        set_doc: Dict[str, Any] = {"achievements_stats": next_st}
        if to_unlock:
            ts = int(datetime.now(timezone.utc).timestamp() * 1000)
            for aid in to_unlock:
                set_doc[f"achievements_unlocked.{aid}"] = ts
        await db.players.update_one(
            {"nickname_lower": updated0["nickname_lower"]},
            {"$set": set_doc},
        )
    except Exception:
        pass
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


@api_router.get("/leaderboard", response_model=List[Score])
async def get_leaderboard(
    difficulty: Optional[str] = Query(default=None),
    mode: Optional[str] = Query(default=None),
    level_id: Optional[int] = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
):
    query = {"won": True}
    if difficulty: query["difficulty"] = difficulty
    if mode: query["mode"] = mode
    if level_id is not None: query["level_id"] = level_id
    sort_order = ([("level_id", -1), ("score", -1), ("lives_remaining", -1), ("time_seconds", 1), ("_id", 1)]
                  if mode == "campaign" else [("score", -1), ("time_seconds", 1), ("_id", 1)])
    cursor = db.leaderboard.find(query).sort(sort_order).limit(limit)
    rows = await cursor.to_list(length=limit)
    for r in rows:
        try:
            r["id"] = str(r.get("_id"))
        except Exception:
            r["id"] = None
        r.pop("_id", None)
    return rows


@api_router.get("/leaderboard/recent", response_model=List[Score])
async def get_recent_runs(limit: int = Query(default=10, ge=1, le=50)):
    cursor = db.leaderboard.find({}).sort("created_at", -1).limit(limit)
    rows = await cursor.to_list(length=limit)
    for r in rows:
        try:
            r["id"] = str(r.get("_id"))
        except Exception:
            r["id"] = None
        r.pop("_id", None)
    return rows


@api_router.get("/leaderboard/ranked")
async def get_ranked_leaderboard(limit: int = Query(default=20, ge=1, le=500)):
    # Defensive de-duplication (old DB data might contain duplicate nicknames).
    # We fetch more than needed, then keep only the highest-rated entry per nickname/player_uuid.
    fetch_n = min(2000, max(500, int(limit) * 4))
    cursor = db.players.find(
        {"rating": {"$exists": True}},
        {"_id": 0, "nickname_lower": 0, "password_hash": 0},
    ).sort([("rating", -1), ("nickname", 1), ("_id", 1)]).limit(fetch_n)
    rows = await cursor.to_list(length=fetch_n)
    seen = set()
    out = []
    for p in rows:
        try:
            p["rating"] = max(0, int(p.get("rating", 0) or 0))
        except Exception:
            p["rating"] = 0
        
        # Filter out players with initial rating (500) and no games played
        games_played = 0
        try:
            stats = p.get("achievements_stats") or {}
            games_played = int(stats.get("games_played") or 0)
        except Exception:
            pass
        
        if p["rating"] == 500 and games_played == 0:
            continue
        
        try:
            if p.get("hidden_ranked") and int(p.get("hidden_ranked_rating") or 0) == int(p.get("rating") or 0):
                continue
        except Exception:
            pass
        key = (p.get("player_uuid") or p.get("nickname") or "").lower()
        if not key:
            continue
        if key in seen:
            continue
        seen.add(key)
        row = {key: p.get(key) for key in ("nickname", "player_uuid", "player_num", "rating")}
        row["league"] = _league_for_rating(p["rating"])
        out.append(row)
        if len(out) >= int(limit):
            break
    return out


@api_router.delete("/leaderboard/{entry_id}")
async def delete_leaderboard_entry(entry_id: str, nick: str = Depends(require_session)):
    player = await _get_player(nick)
    if not player or player.get("is_admin") is not True:
        raise HTTPException(status_code=403, detail="Admin privileges required.")
    try:
        oid = ObjectId(entry_id)
        res = await db.leaderboard.delete_one({"_id": oid})
    except Exception:
        res = await db.leaderboard.delete_one({"_id": entry_id})
    if not res or int(getattr(res, "deleted_count", 0) or 0) <= 0:
        raise HTTPException(status_code=404, detail="Leaderboard entry not found.")
    return {"ok": True}


# --- Server-side Game Generation (for online duels/ranked) ---

@api_router.post("/game/create")
@limiter.limit("10/minute")
async def create_game(request: Request, payload: authority.CreateGame, nick: str = Depends(require_session)):
    return await authority.create_game(db, nick, await _get_player(nick), payload)

@api_router.post("/game/click")
@limiter.limit("20/second")
async def game_click(request: Request, payload: authority.ClickGame, nick: str = Depends(require_session)):
    snapshot = await authority.game_click(db, nick, payload)
    if snapshot.get("done"):
        # Persist player reward even if the client disconnects before its finish request.
        await _settle_verified_game(nick, snapshot["game_id"])
    return snapshot


@api_router.get("/game/{game_id}")
async def get_game(game_id: str, nick: str = Depends(require_session)):
    game = await db.active_games.find_one({"game_id": game_id, "owner": nick.lower(), "version": {"$exists": True}, "expires_at": {"$gt": datetime.now(timezone.utc)}})
    if not game:
        raise HTTPException(404, "Game not found")
    return authority.public_snapshot(game)

class AdminPromoteRequest(BaseModel):
    nickname: str = Field(..., min_length=3, max_length=20)


class AdminHideRankedRequest(BaseModel):
    nickname: str = Field(..., min_length=3, max_length=20)


class AdminResetAchievementsRequest(BaseModel):
    nickname: str = Field(..., min_length=3, max_length=20)


@api_router.post("/admin/promote")
async def promote_to_admin(payload: AdminPromoteRequest, nick: str = Depends(require_session)):
    await _require_admin(nick)
    if not _is_root_admin(nick):
        raise HTTPException(status_code=403, detail="Only the root admin can promote admins.")
    target = await _get_player(payload.nickname)
    if not target:
        raise HTTPException(status_code=404, detail="Target player not found.")
    await db.players.update_one({"nickname_lower": target["nickname_lower"]}, {"$set": {"is_admin": True}})
    updated = await _get_player(payload.nickname)
    return {"ok": True, "player": _sanitize_player(updated)}


@api_router.post("/admin/player/reset")
async def admin_reset_player(payload: AdminResetAchievementsRequest, nick: str = Depends(require_session)):
    me_player = await _require_admin(nick)
    target = await _get_player(payload.nickname)
    if not target:
        raise HTTPException(status_code=404, detail="Player not found.")

    me_lower = (me_player.get("nickname_lower") or (nick or "").lower())
    target_nick = target.get("nickname") or payload.nickname
    target_lower = (target.get("nickname_lower") or (target_nick or "").lower())

    if target_lower == me_lower:
        raise HTTPException(status_code=403, detail="Cannot reset your own account.")
    if _is_admin_nick(target.get("nickname")):
        raise HTTPException(status_code=403, detail="Cannot reset the root admin.")
    if target.get("is_admin") and not _is_root_admin(nick):
        raise HTTPException(status_code=403, detail="Cannot reset an admin account.")

    await db.players.update_one(
        {"nickname_lower": target_lower},
        {"$set": {
            "rating": 500,
            "hidden_ranked": False,
            "hidden_ranked_rating": None,
            "achievements_unlocked": {},
            "achievements_stats": {},
        }},
    )
    await db.leaderboard.delete_many({"player_name": target_nick})

    updated = await _get_player(target_nick)
    return {"ok": True, "player": _sanitize_player(updated)}


@api_router.post("/admin/ranked/hide")
async def admin_hide_ranked(payload: AdminHideRankedRequest, nick: str = Depends(require_session)):
    await _require_admin(nick)
    target = await _get_player(payload.nickname)
    if not target:
        raise HTTPException(status_code=404, detail="Player not found.")
    if _is_admin_nick(target.get("nickname")) or (target.get("is_admin") and not _is_root_admin(nick)):
        raise HTTPException(status_code=403, detail="Cannot modify protected admin account.")
    rating = int(target.get("rating", 0) or 0)
    await db.players.update_one(
        {"nickname_lower": target["nickname_lower"]},
        {"$set": {"hidden_ranked": True, "hidden_ranked_rating": rating}},
    )
    return {"ok": True, "nickname": target.get("nickname"), "hidden_ranked": True, "hidden_ranked_rating": rating}


@api_router.get("/admin/players")
async def admin_list_players(limit: int = Query(default=200, ge=1, le=2000), nick: str = Depends(require_session)):
    await _require_admin(nick)
    cursor = db.players.find(
        {},
        {"_id": 0, "password_hash": 0},
    ).sort("player_num", 1).limit(limit)
    players = await cursor.to_list(length=limit)
    out = []
    for p in players:
        p = await _ensure_player_ids(p)
        out.append({
            "nickname": p.get("nickname"),
            "player_num": p.get("player_num"),
            "player_uuid": p.get("player_uuid"),
            "is_admin": bool(p.get("is_admin")),
        })
    return {"players": out}


@api_router.post("/admin/demote")
async def demote_admin(payload: AdminPromoteRequest, nick: str = Depends(require_session)):
    await _require_admin(nick)
    if not _is_root_admin(nick):
        raise HTTPException(status_code=403, detail="Only the root admin can demote admins.")
    if _is_admin_nick(payload.nickname):
        raise HTTPException(status_code=403, detail="Cannot demote the root admin.")
    target = await _get_player(payload.nickname)
    if not target:
        raise HTTPException(status_code=404, detail="Target player not found.")
    await db.players.update_one({"nickname_lower": target["nickname_lower"]}, {"$set": {"is_admin": False}})
    return {"ok": True}


@api_router.post("/admin/reindex-player-nums")
async def admin_reindex_player_nums(limit: int = Query(default=5000, ge=1, le=20000), nick: str = Depends(require_session)):
    await _require_admin(nick)
    if not _is_root_admin(nick):
        raise HTTPException(status_code=403, detail="Only the root admin can reindex IDs.")
    players = await db.players.find(
        {},
        {"nickname_lower": 1, "created_at": 1},
    ).sort([("created_at", 1), ("_id", 1)]).limit(limit).to_list(length=limit)
    if not players:
        return {"ok": True, "updated": 0}

    updated = 0
    seq = 1
    for p in players:
        nl = p.get("nickname_lower")
        if not nl:
            continue
        if nl == ROOT_ADMIN_NICK_LOWER:
            cur = await db.players.find_one({"nickname_lower": nl}, {"player_num": 1})
            prev_num = (cur or {}).get("player_num")
            set_patch: Dict[str, Any] = {"player_num": 0}
            if prev_num is not None and prev_num != 0:
                set_patch["player_num_prev"] = int(prev_num)
            await db.players.update_one({"nickname_lower": nl}, {"$set": set_patch})
            updated += 1
            continue
        cur = await db.players.find_one({"nickname_lower": nl}, {"player_num": 1, "player_num_prev": 1})
        prev_num = (cur or {}).get("player_num")
        set_patch: Dict[str, Any] = {"player_num": seq}
        if prev_num is not None and prev_num != seq:
            set_patch["player_num_prev"] = int(prev_num)
        await db.players.update_one({"nickname_lower": nl}, {"$set": set_patch})
        updated += 1
        seq += 1

    try:
        await db.counters.update_one({"_id": "player_num"}, {"$set": {"seq": seq - 1}}, upsert=True)
    except Exception:
        pass

    return {"ok": True, "updated": updated, "last": seq - 1}


@api_router.post("/admin/ratings/fix-negative")
async def admin_fix_negative_ratings(nick: str = Depends(require_session)):
    await _require_admin(nick)
    res = await db.players.update_many({"rating": {"$lt": 0}}, {"$set": {"rating": 0}})
    return {"ok": True, "fixed": int(res.modified_count or 0)}


@api_router.post("/admin/rating/grant-win")
async def admin_grant_rating_win(nick: str = Depends(require_session)):
    await _require_admin(nick)
    player = await _get_player(nick)
    if not player:
        raise HTTPException(status_code=403, detail="Player not registered.")

    # Mimic a single ranked win (legacy delta).
    delta = int(_compute_rating_delta("battle_ranked", True, 999, 1) or 0)
    if delta == 0:
        delta = 10

    await db.players.update_one(
        {"nickname_lower": player.get("nickname_lower")},
        {"$inc": {"rating": delta}},
    )
    updated = await _get_player(nick)
    return {"ok": True, "rating_delta": delta, "player": _sanitize_player(updated)}


@api_router.post("/admin/coins/grant")
async def admin_grant_coins(amount: int = Query(default=100, ge=1, le=100000), nick: str = Depends(require_session)):
    await _require_admin(nick)
    player = await _get_player(nick)
    if not player:
        raise HTTPException(status_code=403, detail="Player not registered.")

    inc = int(amount or 0)
    await db.players.update_one(
        {"nickname_lower": player.get("nickname_lower")},
        {"$inc": {"coins": inc}},
    )

    updated0 = await _get_player(nick)
    if not updated0:
        raise HTTPException(status_code=404, detail="Player not found.")

    # Count admin-granted coins towards the "earned" statistic too.
    unlocked, st = _ach_get(updated0)
    next_st = dict(st)
    next_st["coins_earned_total"] = int(next_st.get("coins_earned_total") or 0) + max(0, inc)

    coins_after = int((updated0.get("coins") or 0))
    player_after = {**updated0, "achievements_unlocked": unlocked, "achievements_stats": next_st}
    to_unlock = _ach_should_unlock(player_after, payload=None, coins_balance_after=coins_after)

    set_doc: Dict[str, Any] = {"achievements_stats": next_st}
    if to_unlock:
        ts = int(datetime.now(timezone.utc).timestamp() * 1000)
        for aid in to_unlock:
            set_doc[f"achievements_unlocked.{aid}"] = ts
    await db.players.update_one(
        {"nickname_lower": updated0.get("nickname_lower")},
        {"$set": set_doc},
    )

    updated = await _get_player(nick)
    return {"ok": True, "coins_delta": inc, "player": _sanitize_player(updated)}


@api_router.post("/admin/achievements/reset")
async def admin_reset_achievements(payload: AdminResetAchievementsRequest, nick: str = Depends(require_session)):
    await _require_admin(nick)
    target = await _get_player(payload.nickname)
    if not target:
        raise HTTPException(status_code=404, detail="Player not found.")
    if _is_admin_nick(target.get("nickname")) or (target.get("is_admin") and not _is_root_admin(nick)):
        raise HTTPException(status_code=403, detail="Cannot modify protected admin account.")

    await db.players.update_one(
        {"nickname_lower": target.get("nickname_lower")},
        {"$set": {"achievements_unlocked": {}, "achievements_stats": {}}},
    )
    updated = await _get_player(payload.nickname)
    return {"ok": True, "player": _sanitize_player(updated)}


@api_router.delete("/admin/player/{nickname}")
async def admin_delete_player(nickname: str, nick: str = Depends(require_session)):
    await _require_admin(nick)
    target = await _get_player(nickname)
    if not target:
        raise HTTPException(status_code=404, detail="Player not found.")
    if (target.get("nickname_lower") or (target.get("nickname") or "").lower()) == (nick or "").lower():
        raise HTTPException(status_code=403, detail="Cannot delete your own account.")
    if _is_admin_nick(target.get("nickname")):
        raise HTTPException(status_code=403, detail="Cannot delete the root admin.")
    if target.get("is_admin") and not _is_root_admin(nick):
        raise HTTPException(status_code=403, detail="Cannot delete an admin account.")

    target_nick = target.get("nickname")
    target_lower = (target.get("nickname_lower") or (target_nick or "").lower())

    await db.sessions.delete_many({"nickname": target_nick})
    await db.leaderboard.delete_many({"player_name": target_nick})
    await db.lobbies.delete_many({"$or": [{"host": target_nick}, {"guest": target_nick}]})
    await db.players.delete_one({"nickname_lower": target_lower})

    try:
        for code, game in list(ACTIVE_GAMES.items()):
            try:
                if target_nick in getattr(game, 'players', {}):
                    ACTIVE_GAMES.pop(code, None)
            except Exception:
                pass
    except Exception:
        pass

    return {"ok": True, "deleted": target_nick}


class AdminResetPasswordRequest(BaseModel):
    nickname: str = Field(..., min_length=3, max_length=20)




@api_router.post("/admin/player/reset-password")
async def admin_reset_password(payload: AdminResetPasswordRequest, nick: str = Depends(require_session)):
    """Reset player password with random password generation (for admin panel)."""
    await _require_admin(nick)
    target = await _get_player(payload.nickname)
    if not target:
        raise HTTPException(status_code=404, detail="Player not found.")

    # Protect root admin from password reset
    if _is_admin_nick(target.get("nickname")):
        raise HTTPException(status_code=403, detail="Cannot reset the root admin password.")

    if target.get("is_admin") and not _is_root_admin(nick):
        raise HTTPException(status_code=403, detail="Cannot reset an admin password.")
    new_password = _generate_random_password()

    # Use standard PBKDF2 hashing (same as main system)
    new_hash = _hash_password(new_password)

    # Update in database
    await db.players.update_one(
        {"nickname_lower": target["nickname_lower"]},
        {"$set": {"password_hash": new_hash}}
    )

    # Invalidate all sessions for this player so they must re-login with new password
    target_nick = target.get("nickname")
    await db.sessions.delete_many({"nickname": target_nick})

    return {"ok": True, "new_password": new_password}




@api_router.get("/admin/stats")
async def admin_get_stats(nick: str = Depends(require_session)):
    """Get server statistics for admin panel."""
    await _require_admin(nick)
    
    # Count total players
    total_players = await db.players.count_documents({})
    
    # Count active sessions (approximate online players)
    now = datetime.now(timezone.utc)
    active_sessions = len(await db.sessions.distinct("nickname", {
        "last_seen_at": {"$gte": now - timedelta(minutes=30)},
        "expires_at": {"$gt": now},
    }))
    
    # Count active lobbies
    active_lobbies = await db.lobbies.count_documents({"status": "waiting"})
    
    return {
        "online_players": active_sessions,
        "total_players": total_players,
        "active_lobbies": active_lobbies
    }


@api_router.get("/admin/lobbies")
async def admin_get_lobbies(nick: str = Depends(require_session)):
    """Get all active lobbies for admin panel."""
    await _require_admin(nick)
    
    cursor = db.lobbies.find({"status": "waiting"}, {"_id": 0}).sort("created_at", -1)
    lobbies = await cursor.to_list(length=100)
    
    return {"lobbies": lobbies}


@api_router.get("/admin/db-check")
async def admin_db_check(nick: str = Depends(require_session)):
    """Check database status for admin panel."""
    await _require_admin(nick)
    
    # Get database stats
    db_stats = await db.command("dbstats")
    
    # Get collection stats
    players_count = await db.players.count_documents({})
    sessions_count = await db.sessions.count_documents({})
    lobbies_count = await db.lobbies.count_documents({})
    leaderboard_count = await db.leaderboard.count_documents({})
    
    # Get database size
    db_size = db_stats.get("dataSize", "unknown")
    
    return {
        "status": "healthy",
        "db_size": str(db_size),
        "collection_stats": {
            "players": players_count,
            "sessions": sessions_count,
            "lobbies": lobbies_count,
            "leaderboard": leaderboard_count
        }
    }


@api_router.get("/stats/player")
async def get_player_stats(name: str = Query(..., min_length=1, max_length=20)):
    cursor = db.leaderboard.find({"player_name": name}, {"_id": 0})
    runs = await cursor.to_list(length=2000)
    total = len(runs)
    wins = sum(1 for r in runs if r.get("won"))
    campaign_wins = sum(1 for r in runs if r.get("won") and r.get("mode") == "campaign")
    battle_wins = sum(1 for r in runs if r.get("won") and r.get("mode", "").startswith("battle"))
    best_score = max((r.get("score", 0) for r in runs if r.get("won")), default=0)
    best_time = min((r.get("time_seconds", 9999) for r in runs if r.get("won")), default=0) if wins else 0
    total_time = sum(r.get("time_seconds", 0) for r in runs)
    return {
        "player_name": name,
        "total_runs": total,
        "wins": wins,
        "losses": total - wins,
        "campaign_wins": campaign_wins,
        "battle_wins": battle_wins,
        "win_rate": round(wins / total, 3) if total else 0,
        "best_score": best_score,
        "best_time": best_time,
        "total_play_time": total_time,
    }


# --- Lobbies / Multiplayer ---

def _gen_code() -> str:
    return ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))


def _norm_lobby_code(code: str) -> str:
    return (code or "").strip().upper()


async def _player_rating_and_last_opponent(nick: str) -> tuple[int, tuple[Optional[str], Optional[int]]]:
    try:
        doc = await _get_player(nick)
        if not doc:
            return (500, (None, None))
        rating = int(doc.get("rating", 500) or 500)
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
    return doc


DUEL_TIME_LIMIT_SECONDS = 5 * 60
RANKED_DUEL_TIME_LIMIT_SECONDS = 20 * 60


def _duel_time_limit_seconds(mode: Optional[str]) -> int:
    if (mode or "") == "battle_ranked":
        return RANKED_DUEL_TIME_LIMIT_SECONDS
    return DUEL_TIME_LIMIT_SECONDS




async def _ensure_lobby_playing(code: str) -> Optional[dict]:
    """Server-authoritative start (matchmaking only): if lobby is PUBLIC and both players are present and lobby is waiting, start it."""
    code = _norm_lobby_code(code)
    lobby = await db.lobbies.find_one({"code": code}, {"_id": 0})
    if not lobby:
        return None
    if not lobby.get("public"):
        return lobby

    if lobby.get("status") == "waiting" and lobby.get("guest"):
        await db.lobbies.update_one(
            {"code": code, "status": "waiting"},
            {"$set": {"status": "playing", "started_at": datetime.now(timezone.utc).isoformat()}},
        )
        lobby = await db.lobbies.find_one({"code": code}, {"_id": 0})
    return lobby


async def _start_bot_if_needed(code: str):
    code = _norm_lobby_code(code)
    try:
        lobby = await db.lobbies.find_one({"code": code}, {"_id": 0})
        if not lobby:
            return
        if lobby.get("status") != "playing":
            return
        if lobby.get("guest") != BOT_NICK and lobby.get("host") != BOT_NICK:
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
                lobby_now = await db.lobbies.find_one({"code": code}, {"_id": 0, "status": 1})
                if not lobby_now or lobby_now.get("status") not in ("playing", "finished"):
                    return
                if game.finished:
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
        lobby = await db.lobbies.find_one({"code": code}, {"_id": 0})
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
        await db.lobbies.update_one(
            {"code": code, "status": "waiting", "guest": None},
            {"$set": {"guest": BOT_NICK, "status": "playing", "started_at": started_at}},
        )
        lobby = await db.lobbies.find_one({"code": code}, {"_id": 0})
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



@api_router.post("/lobbies")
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
        if not await db.lobbies.find_one({"code": code}):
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
    await db.lobbies.insert_one(lobby)
    # Public matchmaking: if no opponent joins soon, start with a bot.
    try:
        if lobby.get("public") and str(lobby.get("mode") or "") in ("battle_simple", "battle_ranked"):
            asyncio.create_task(_bot_autofill_after_timeout(code, timeout_seconds=15))
    except Exception:
        pass
    return _sanitize_lobby(lobby)


@api_router.post("/lobbies/{code}/join")
async def join_lobby(code: str, nick: str = Depends(require_session)):
    code = _norm_lobby_code(code)
    lobby = await db.lobbies.find_one({"code": code})
    if not lobby:
        raise HTTPException(status_code=404, detail="Lobby not found.")
    if lobby["status"] != "waiting":
        raise HTTPException(status_code=409, detail="Lobby already started or finished.")
    if lobby["host"] == nick:
        return _sanitize_lobby(lobby)
    if lobby.get("guest") and lobby["guest"] != nick:
        raise HTTPException(status_code=409, detail="Lobby full.")
    joined = await db.lobbies.update_one({"code": code, "status": "waiting", "guest": None}, {"$set": {"guest": nick}})
    if not joined.modified_count and lobby.get("guest") != nick:
        raise HTTPException(409, "Lobby full")
    # Auto-start only for PUBLIC matchmaking duels. Friend-code lobbies remain host-started.
    if lobby.get("public"):
        await _ensure_lobby_playing(code)
    return _sanitize_lobby(await db.lobbies.find_one({"code": code}))


@api_router.get("/lobbies/{code}")
async def get_lobby(code: str, nick: str = Depends(require_session)):
    code = _norm_lobby_code(code)
    lobby = await db.lobbies.find_one({"code": code}, {"_id": 0})
    if not lobby:
        raise HTTPException(status_code=404, detail="Lobby not found.")
    if nick not in (lobby.get("host"), lobby.get("guest")):
        raise HTTPException(403, "Not in this lobby")
    return _sanitize_lobby(lobby)


@api_router.post("/lobbies/{code}/start")
async def start_lobby(code: str, nick: str = Depends(require_session)):
    code = _norm_lobby_code(code)
    lobby = await db.lobbies.find_one({"code": code})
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
    await db.lobbies.update_one({"code": code}, {"$set": {"status": "playing", "started_at": datetime.now(timezone.utc).isoformat()}})
    return _sanitize_lobby(await db.lobbies.find_one({"code": code}))


@api_router.post("/lobbies/{code}/result")
async def submit_lobby_result(code: str, payload: Dict[str, Any], nick: str = Depends(require_session)):
    code = _norm_lobby_code(code)
    lobby = await db.lobbies.find_one({"code": code})
    if not lobby:
        raise HTTPException(404, "Lobby not found")
    if nick not in (lobby.get("host"), lobby.get("guest")):
        raise HTTPException(403, "Not in this lobby")
    if lobby.get("status") != "finished":
        raise HTTPException(409, "Duel not finished")
    return _sanitize_lobby(lobby)

@api_router.post("/lobbies/{code}/progress")
async def report_progress(code: str, payload: Dict[str, Any], nick: str = Depends(require_session)):
    code = _norm_lobby_code(code)
    lobby = await db.lobbies.find_one({"code": code})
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
    await db.lobbies.update_one({"code": code}, {"$set": {field: progress}})
    return {"ok": True}

@api_router.post("/matchmaking/find")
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
        cursor = db.lobbies.find(query, {"_id": 0}).limit(50)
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

        joined = await db.lobbies.update_one({"code": best["code"], "guest": None, "status": "waiting"}, {"$set": {"guest": nick}})
        if not joined.modified_count:
            return await create_lobby(payload, nick)
        await _ensure_lobby_playing(best["code"])
        return _sanitize_lobby(await db.lobbies.find_one({"code": best["code"]}))

    return await create_lobby(payload, nick)


@api_router.post("/lobbies/{code}/cancel")
async def cancel_lobby(code: str, nick: str = Depends(require_session)):
    code = _norm_lobby_code(code)
    lobby = await db.lobbies.find_one({"code": code})
    if not lobby:
        return {"ok": True}
    if lobby["host"] != nick and lobby.get("guest") != nick:
        raise HTTPException(status_code=403, detail="Not in this lobby.")
    if lobby["host"] == nick and lobby["status"] == "waiting":
        await db.lobbies.delete_one({"code": code})
    elif lobby.get("guest") == nick and lobby.get("status") == "waiting":
        await db.lobbies.update_one({"code": code, "status": "waiting", "guest": nick}, {"$set": {"guest": None}})
    return {"ok": True}


app.include_router(api_router)

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')


# --- WebSocket Multiplayer (server-authoritative boards, separate per player) ---

class _WsHub:
    def __init__(self):
        self._conns: Dict[str, Dict[str, WebSocket]] = {}

    async def connect(self, code: str, nick: str, ws: WebSocket):
        code = _norm_lobby_code(code)
        self._conns.setdefault(code, {})[nick] = ws

    def disconnect(self, code: str, nick: str, ws=None):
        code = _norm_lobby_code(code)
        try:
            room = self._conns.get(code)
            if not room:
                return
            if ws is not None and room.get(nick) is not ws:
                return
            room.pop(nick, None)
            if not room:
                self._conns.pop(code, None)
        except Exception:
            pass

    async def send(self, code: str, nick: str, payload: dict):
        code = _norm_lobby_code(code)
        ws = self._conns.get(code, {}).get(nick)
        if not ws:
            return
        try:
            await ws.send_json(payload)
        except Exception:
            pass

    async def broadcast(self, code: str, payload: dict):
        code = _norm_lobby_code(code)
        room = self._conns.get(code, {})
        for ws in list(room.values()):
            try:
                await ws.send_json(payload)
            except Exception:
                pass


def _rng(seed: int) -> random.Random:
    r = random.Random()
    r.seed(int(seed) & 0xFFFFFFFF)
    return r


def _adj_counts(rows: int, cols: int, mines: set) -> List[List[int]]:
    adj = [[0 for _ in range(cols)] for _ in range(rows)]
    for (mr, mc) in mines:
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                if dr == 0 and dc == 0:
                    continue
                rr = mr + dr
                cc = mc + dc
                if 0 <= rr < rows and 0 <= cc < cols and (rr, cc) not in mines:
                    adj[rr][cc] += 1
    return adj


def _place_mines(rows: int, cols: int, mines_count: int, safe_r: int, safe_c: int, seed: int) -> set:
    return authority.generate_mines(rows, cols, mines_count, (safe_r, safe_c))


def _flood_reveal(rows: int, cols: int, mines: set, adj: List[List[int]], revealed: set, start: tuple, flags=None) -> List[tuple]:
    stack = [start]
    changed = []
    while stack:
        r, c = stack.pop()
        if (r, c) in revealed or (r, c) in (flags or set()):
            continue
        if (r, c) in mines:
            continue
        revealed.add((r, c))
        changed.append((r, c))
        if adj[r][c] == 0:
            for dr in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    if dr == 0 and dc == 0:
                        continue
                    rr = r + dr
                    cc = c + dc
                    if 0 <= rr < rows and 0 <= cc < cols and (rr, cc) not in revealed:
                        stack.append((rr, cc))
    return changed


def _serialize_cell(r: int, c: int, mines: set, adj: List[List[int]], revealed: set, flags: set, exploded: Optional[tuple] = None) -> dict:
    is_revealed = (r, c) in revealed
    is_mine = (r, c) in mines
    return {
        "r": r,
        "c": c,
        "revealed": is_revealed,
        "flagged": (r, c) in flags,
        "mine": bool(is_mine) if is_revealed else False,
        "exploded": bool(exploded == (r, c)),
        "adjacent": int(adj[r][c]) if is_revealed and not is_mine else 0,
    }


class _PlayerGame:
    def __init__(self, rows: int, cols: int, mines_count: int, lives: int, seed: int):
        self.rows = rows
        self.cols = cols
        self.mines_count = mines_count
        self.lives_total = lives
        self.lives = lives
        self.seed = seed
        self.started = False
        self.flags = set()
        self.revealed = set()
        self.mines = set()
        self.adj = [[0 for _ in range(cols)] for _ in range(rows)]
        self.exploded = None
        self.done = False
        self.won = False

    def _ensure_board(self, safe_r: int, safe_c: int):
        if self.started:
            return
        self.mines = _place_mines(self.rows, self.cols, self.mines_count, safe_r, safe_c, self.seed)
        self.adj = _adj_counts(self.rows, self.cols, self.mines)
        self.started = True

    def total_safe(self) -> int:
        return self.rows * self.cols - self.mines_count

    def safe_revealed(self) -> int:
        return len(self.revealed - self.mines)

    def open(self, r: int, c: int) -> Dict[str, Any]:
        if self.done:
            return {"ok": False, "reason": "finished"}
        if not (0 <= r < self.rows and 0 <= c < self.cols):
            return {"ok": False, "reason": "oob"}
        if (r, c) in self.revealed or (r, c) in self.flags:
            return {"ok": False, "reason": "ignored"}

        self._ensure_board(r, c)

        if (r, c) in self.mines:
            self.revealed.add((r, c))
            self.exploded = (r, c)
            self.lives = max(0, self.lives - 1)
            changes = [
                _serialize_cell(r, c, self.mines, self.adj, self.revealed, self.flags, exploded=self.exploded)
            ]
            if self.lives <= 0:
                self.done = True
                self.won = False
            return {"ok": True, "type": "mine", "changes": changes, "lives": self.lives, "safe": self.safe_revealed(), "done": self.done, "won": self.won}

        changed = _flood_reveal(self.rows, self.cols, self.mines, self.adj, self.revealed, (r, c), self.flags)
        changes = [
            _serialize_cell(rr, cc, self.mines, self.adj, self.revealed, self.flags)
            for (rr, cc) in changed
        ]
        if self.safe_revealed() >= self.total_safe():
            self.done = True
            self.won = True
        return {"ok": True, "type": "safe", "changes": changes, "lives": self.lives, "safe": self.safe_revealed(), "done": self.done, "won": self.won}

    def chord(self, r: int, c: int) -> Dict[str, Any]:
        if self.done or not (0 <= r < self.rows and 0 <= c < self.cols):
            return {"ok": False}
        if (r, c) not in self.revealed or (r, c) in self.mines:
            return {"ok": False}
        adjacent = list(authority.neighbors(self.rows, self.cols, (r, c)))
        if sum(q in self.flags for q in adjacent) != self.adj[r][c]:
            return {"ok": False}
        changes = []
        for rr, cc in adjacent:
            if self.done:
                break
            result = self.open(rr, cc)
            changes.extend(result.get("changes") or [])
        return {"ok": bool(changes), "changes": changes, "lives": self.lives,
                "safe": self.safe_revealed(), "done": self.done, "won": self.won}

    def flag(self, r: int, c: int) -> Dict[str, Any]:
        if self.done:
            return {"ok": False, "reason": "finished"}
        if not (0 <= r < self.rows and 0 <= c < self.cols):
            return {"ok": False, "reason": "oob"}
        if (r, c) in self.revealed:
            return {"ok": False, "reason": "ignored"}
        if (r, c) in self.flags:
            self.flags.remove((r, c))
        else:
            self.flags.add((r, c))
        return {
            "ok": True,
            "changes": [_serialize_cell(r, c, self.mines, self.adj, self.revealed, self.flags)],
            "flags": len(self.flags),
        }


class _LobbyGame:
    def __init__(self, code: str, lobby: dict):
        self.code = _norm_lobby_code(code)
        cfg = lobby.get("config") or {}
        self.rows = int(cfg.get("rows") or 10)
        self.cols = int(cfg.get("cols") or 10)
        # Optional modifiers
        self.narc = bool(cfg.get("narc"))
        self.random_mode = bool(cfg.get("random_mode"))
        self.no_flags = bool(cfg.get("no_flags"))

        mines_req = int(cfg.get("mines") or 10)
        if self.random_mode:
            # Deterministic random mines derived from the lobby seed.
            try:
                total = self.rows * self.cols
                max_mines = max(1, min(int(total * 0.6), total - 10))
                r = _rng(int(lobby.get("seed") or 0) ^ 0xA11CE)
                mines_req = max(1, min(max_mines, 1 + int(r.random() * max_mines)))
            except Exception:
                mines_req = int(cfg.get("mines") or 10)
        self.mines = max(1, min(mines_req, self.rows * self.cols - 1))
        self.lives = int(cfg.get("lives") or 1)
        self.seed = secrets.randbits(128)
        self.round_id = secrets.token_urlsafe(24)
        self.game_ids = {}
        self.bot_nick = BOT_NICK
        self.host = lobby.get("host")
        self.guest = lobby.get("guest")
        self.created_at = lobby.get("created_at") or datetime.now(timezone.utc).isoformat()
        self.started_at = lobby.get("started_at") or datetime.now(timezone.utc).isoformat()
        self.started_at_epoch = _parse_iso_to_epoch_seconds(self.started_at) or int(datetime.now(timezone.utc).timestamp())
        self.finished = False
        self.rematch_votes: set = set()
        self.players: Dict[str, _PlayerGame] = {}
        self.themes: Dict[str, dict] = {}

    def role_of(self, nick: str) -> str:
        if nick == self.host:
            return "host"
        if nick == self.guest:
            return "guest"
        return "spectator"

    def ensure_player(self, nick: str):
        if nick in self.players:
            return
        role = self.role_of(nick)
        base = secrets.randbits(128)
        role_salt = 1337 if role == "host" else 7331 if role == "guest" else 9999
        self.players[nick] = _PlayerGame(self.rows, self.cols, self.mines, self.lives, (base ^ role_salt) & 0xFFFFFFFF)


def _freeze_duel(game, winner):
    if not hasattr(game, "finish_winner"):
        game.finish_winner = winner
        game.finish_at = datetime.now(timezone.utc)
    game.finished = True
    for pnick in (game.host, game.guest):
        game.ensure_player(pnick)
        game.players[pnick].done = True
        game.players[pnick].won = pnick == game.finish_winner


async def _finish_duel(code, game, winner):
    _freeze_duel(game, winner)
    winner = game.finish_winner
    lobby = await db.lobbies.find_one({"code": code})
    if not lobby:
        return
    mode = lobby.get("mode") or "lobby"
    if mode == "lobby_friend":
        mode = "lobby"
    try:
        ids = await authority.persist_duel(db, code, game, winner, mode)
    except Exception:
        logger.exception("Duel result pending retry code=%s", code)
        return
    # Client withholding scores (especially losses) never suppresses ranked penalties.
    for pnick, gid in ids.items():
        try:
            await _settle_verified_game(pnick, gid)
        except Exception:
            logger.exception("Duel reward pending retry code=%s", code)
    updated = await db.lobbies.find_one({"code": code}) or {}
    results = {r["player"]: r for r in (updated.get("host_result"), updated.get("guest_result")) if r}
    await WS_HUB.broadcast(code, {"type": "duel_over", "winner": winner, "game_ids": ids, "results": results})


WS_HUB = _WsHub()
ACTIVE_GAMES: Dict[str, _LobbyGame] = {}


async def _nick_from_token(token: str) -> Optional[str]:
    return await authenticate_session(db, token)


@app.websocket("/api/ws/lobbies/{code}")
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

    lobby = await db.lobbies.find_one({"code": code}, {"_id": 0})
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
                    lobby = await db.lobbies.find_one({"code": code}, {"_id": 0})
                    if not lobby:
                        await WS_HUB.broadcast(code, {"type": "error", "error": "Lobby not found"})
                        continue
                    lobby["status"] = "playing"
                    lobby["started_at"] = datetime.now(timezone.utc).isoformat()
                    lobby["seed"] = secrets.randbits(63)
                    await db.lobbies.update_one({"code": code}, {"$set": {"status": "playing", "started_at": lobby["started_at"], "host_result": None, "guest_result": None, "game_ids": {}, "seed": lobby["seed"]}})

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
            lobby = await db.lobbies.find_one({"code": code}, {"_id": 0, "status": 1})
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
@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()
