"""In-memory online game state, board primitives and WebSocket hub."""
import asyncio
import random
import secrets
from backend.core.dependencies import _parse_iso_to_epoch_seconds
from datetime import datetime, timezone
from fastapi import WebSocket
from typing import Any, Dict, List, Optional
from backend import game_authority as authority


BOT_NICK = "BOT"


def _serialize_cells(cells: set, mines: set, adj: List[List[int]], revealed: set, flags: set, exploded: Optional[tuple] = None) -> List[dict]:
    out: List[dict] = []
    for (r, c) in cells:
        try:
            out.append(_serialize_cell(int(r), int(c), mines, adj, revealed, flags, exploded=exploded))
        except Exception:
            pass
    return out


def _norm_lobby_code(code: str) -> str:
    return (code or "").strip().upper()


DUEL_TIME_LIMIT_SECONDS = 5 * 60


RANKED_DUEL_TIME_LIMIT_SECONDS = 20 * 60


def _duel_time_limit_seconds(mode: Optional[str]) -> int:
    if (mode or "") == "battle_ranked":
        return RANKED_DUEL_TIME_LIMIT_SECONDS
    return DUEL_TIME_LIMIT_SECONDS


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
        self.flag_history = set()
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
            if len(self.flags) >= self.mines_count:
                return {"ok": False, "reason": "flag_limit"}
            self.flags.add((r, c))
            self.flag_history.add((r, c))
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
        ids = lobby.get("game_ids") or {}
        old_proof = next(iter(ids.values()), "") if isinstance(ids, dict) else ""
        legacy_round = old_proof[:-2] if isinstance(old_proof, str) and old_proof.endswith(("-h", "-g")) else None
        self.round_id = lobby.get("round_id") or legacy_round or secrets.token_urlsafe(24)
        self.game_ids = {}
        self.result_announced = False
        self.bot_nick = BOT_NICK
        self.host = lobby.get("host")
        self.guest = lobby.get("guest")
        self.created_at = lobby.get("created_at") or datetime.now(timezone.utc).isoformat()
        self.started_at = lobby.get("started_at") or datetime.now(timezone.utc).isoformat()
        self.started_at_epoch = _parse_iso_to_epoch_seconds(self.started_at) or int(datetime.now(timezone.utc).timestamp())
        self.finished = False
        self.rematch_votes: set = set()
        self.rematch_vote_expiry: Dict[str, float] = {}
        self.rematch_pending = False
        self.rematch_lock = asyncio.Lock()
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


WS_HUB = _WsHub()


ACTIVE_GAMES: Dict[str, _LobbyGame] = {}
