"""Ephemeral, opt-in-by-setting visual effects for currently active clients.

Only logged-in foreground clients that recently polled can receive a broadcast.
No event, presence record, text or history is persisted to MongoDB.
"""
from dataclasses import dataclass
from threading import Lock
from time import monotonic
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, UUID4
from backend.core import runtime
from backend.core.dependencies import require_session, _require_admin

router = APIRouter()
EFFECT_MS = 7000
ACTIVE_SECONDS = 12
COOLDOWN_SECONDS = 20
MAX_CLIENTS_PER_PLAYER = 4
MAX_ACTIVE_CLIENTS = 3000
EffectKind = Literal["snow", "confetti", "hearts", "white"]


class PollEffect(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID4
    active: bool


class BroadcastEffect(BaseModel):
    model_config = ConfigDict(extra="forbid")
    effect: EffectKind


@dataclass
class ActiveClient:
    seen: float
    event: dict | None = None


class ActiveEffects:
    def __init__(self):
        self._lock = Lock()
        self._clients: dict[tuple[str, UUID], ActiveClient] = {}
        self._last_send: float | None = None

    def _prune(self, tick):
        for key, client in list(self._clients.items()):
            if tick - client.seen > ACTIVE_SECONDS:
                self._clients.pop(key, None)
            elif client.event and client.event["_expires"] <= tick:
                client.event = None

    def poll(self, nickname, payload):
        tick = monotonic()
        key = nickname.lower(), payload.client_id
        with self._lock:
            self._prune(tick)
            if not payload.active:
                self._clients.pop(key, None)
                return {"event": None}
            client = self._clients.get(key)
            if client is None:
                own = sum(k[0] == key[0] for k in self._clients)
                if own >= MAX_CLIENTS_PER_PLAYER or len(self._clients) >= MAX_ACTIVE_CLIENTS:
                    return {"event": None}
                client = self._clients[key] = ActiveClient(tick)
            client.seen = tick
            event, client.event = client.event, None
            if not event:
                return {"event": None}
            remaining = max(0, min(EFFECT_MS, int((event["_expires"] - tick) * 1000)))
            if remaining <= 0:
                return {"event": None}
            return {"event": {"id": event["id"], "effect": event["effect"], "duration_ms": remaining}}

    def broadcast(self, effect):
        if effect not in ('snow', 'confetti', 'hearts', 'white'):
            raise HTTPException(422, 'Invalid visual effect')
        tick = monotonic()
        with self._lock:
            self._prune(tick)
            if self._last_send is not None and tick - self._last_send < COOLDOWN_SECONDS:
                retry = max(1, int(COOLDOWN_SECONDS - (tick - self._last_send)) + 1)
                raise HTTPException(429, detail="Visual effect cooldown", headers={"Retry-After": str(retry)})
            if not self._clients:
                return {"ok": True, "recipients": 0, "active_clients": 0, "duration_ms": EFFECT_MS, "cooldown_seconds": 0}
            event = {"id": str(uuid4()), "effect": effect, "_expires": tick + EFFECT_MS / 1000}
            for client in self._clients.values():
                # One pending event at a time; no later history replay.
                client.event = event
            self._last_send = tick
            return {"ok": True, "recipients": len({key[0] for key in self._clients}),
                    "active_clients": len(self._clients), "duration_ms": EFFECT_MS,
                    "cooldown_seconds": COOLDOWN_SECONDS}


active_effects = ActiveEffects()


def _require_explicit_token(token):
    # Prevent cookie-only cross-site calls. Existing auth dependency checks validity.
    if not token:
        raise HTTPException(401, "Session token header required")


@router.post("/effects/poll")
@runtime.limiter.limit("300/minute")
async def poll_effect(request: Request, payload: PollEffect, nick: str = Depends(require_session),
                      x_session_token: str | None = Header(default=None, alias="X-Session-Token")):
    _require_explicit_token(x_session_token)
    return active_effects.poll(nick, payload)


@router.post("/admin/effects")
@runtime.limiter.limit("6/minute")
async def broadcast_effect(request: Request, payload: BroadcastEffect, nick: str = Depends(require_session),
                           x_session_token: str | None = Header(default=None, alias="X-Session-Token")):
    _require_explicit_token(x_session_token)
    await _require_admin(nick)
    return active_effects.broadcast(payload.effect)
