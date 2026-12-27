"""Local authenticated API tests for ephemeral live visual effects."""
from datetime import datetime, timezone, timedelta
from uuid import uuid4

from fastapi.testclient import TestClient
from backend.routes import effects
from backend.core import runtime
from test_core_security import server, seed, run


def test_effect_broadcast_authorization_presence_expiry_and_cooldown(server, monkeypatch):
    room = effects.ActiveEffects()
    monkeypatch.setattr(effects, "active_effects", room)
    now = [1000.0]
    monkeypatch.setattr(effects, "monotonic", lambda: now[0])

    async def setup():
        for nick, admin in (("EffectsAdmin",True),("Player",False),("Away",False),("Later",False)):
            await runtime.db.players.insert_one({"nickname":nick,"nickname_lower":nick.lower(),"is_admin":admin})
            await runtime.db.sessions.insert_one({"token":nick+"token","nickname":nick,
                "expires_at":datetime.now(timezone.utc)+timedelta(days=1)})
    run(setup())
    ids = {n:str(uuid4()) for n in ("player1","player2","away","later","optout")}
    headers=lambda nick: {"X-Session-Token": nick+"token"}
    with TestClient(server.app) as client:
        def poll(nick, cid, active=True):
            return client.post("/api/effects/poll", headers=headers(nick), json={"client_id":ids[cid],"active":active})
        def send(nick, payload):
            return client.post("/api/admin/effects",headers=headers(nick),json=payload)
        assert client.post("/api/effects/poll",json={"client_id":ids["player1"],"active":True}).status_code==401
        assert send("Player",{"effect":"snow"}).status_code==403
        assert send("EffectsAdmin",{"effect":"arbitrary_script"}).status_code==422
        assert send("EffectsAdmin",{"effect":"snow","duration_ms":999999}).status_code==422
        assert poll("Away","away").json()=={"event":None}
        now[0]+=13  # stale away player cannot receive
        assert poll("Player","player1").status_code==200
        assert poll("Player","player2").status_code==200
        assert poll("Player","optout").status_code==200
        assert poll("Player","optout",False).json()=={"event":None}
        result=send("EffectsAdmin",{"effect":"hearts"})
        assert result.status_code==200,result.text
        assert result.json()["recipients"]==1 and result.json()["active_clients"]==2
        # A newly active player and removed instance cannot receive a past effect.
        assert poll("Later","later").json()=={"event":None}
        assert poll("Player","optout").json()=={"event":None}
        first=poll("Player","player1").json()["event"]
        assert first["effect"]=="hearts" and 0<first["duration_ms"]<=7000
        assert poll("Player","player1").json()=={"event":None}
        now[0]+=8
        assert poll("Player","player2").json()=={"event":None}  # expired
        assert poll("Away","away").json()=={"event":None}
        limited=send("EffectsAdmin",{"effect":"white"})
        assert limited.status_code==429 and limited.headers["retry-after"]
        now[0]+=21
        assert poll("Player","player1").json()=={"event":None}
        assert send("EffectsAdmin",{"effect":"snow"}).status_code==200
        assert poll("Player","player1").json()["event"]["effect"]=="snow"
