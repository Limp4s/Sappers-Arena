"""Authorized negative/positive anti-cheat checks on isolated local test app."""
import asyncio
from datetime import datetime, timedelta, timezone
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from test_core_security import server, seed, run
from backend import game_authority as authority
from backend.core import runtime, dependencies
from backend.routes import multiplayer
from backend.models.schemas import LobbyCreateRequest
from backend.multiplayer import state, service
from backend.services import rewards


def auth(nick):
    return {"X-Session-Token": nick+"token"}


async def users(server):
    for nick in ("Player","Other","Third"):
        await seed(server,nick)
        await runtime.db.sessions.insert_one({"token":nick+"token","nickname":nick,
            "expires_at":datetime.now(timezone.utc)+timedelta(days=1)})


def test_api_forgery_ownership_and_start_replay(server):
    async def setup():
        await users(server)
        for code, public, mode in (("CPRIV1",False,"lobby"),("CPUB01",True,"battle_ranked")):
            await runtime.db.lobbies.insert_one({"code":code,"host":"Player","guest":"Other",
                "status":"waiting","mode":mode,"public":public,"config":{"rows":10,"cols":10,"mines":20,"lives":2}})
        await runtime.db.lobbies.insert_one({"code":"RANK01","host":"Other","guest":None,
             "status":"waiting","mode":"battle_ranked","public":True})
    run(setup())
    with TestClient(server.app) as client:
        for code in ("CPRIV1","CPUB01"):
            assert client.post(f"/api/lobbies/{code}/start",headers=auth("Third")).status_code==403
        assert client.post("/api/lobbies/RANK01/join",headers=auth("Player")).status_code==403
        one=client.post("/api/lobbies/CPRIV1/start",headers=auth("Player"))
        two=client.post("/api/lobbies/CPRIV1/start",headers=auth("Player"))
        assert one.status_code==two.status_code==200
        assert one.json()["started_at"]==two.json()["started_at"]
        run(runtime.db.lobbies.update_one({"code":"CPRIV1"},{"$set":{"status":"finished"}}))
        assert client.post("/api/lobbies/CPRIV1/start",headers=auth("Player")).status_code==409
        create=client.post("/api/game/create",json={"mode":"campaign","level_id":1},headers=auth("Player"))
        assert create.status_code==200
        gid=create.json()["game_id"]
        assert client.post("/api/game/click",headers=auth("Other"),json={"game_id":gid,"row":0,"col":0}).status_code==404
        assert client.post("/api/leaderboard",headers=auth("Player"),json={"score":99999999,"won":True}).status_code==422
        assert client.post("/api/leaderboard",headers=auth("Player"),json={"game_id":gid,"score":99999999,"won":True}).status_code==409
        assert client.post("/api/game/click",headers=auth("Player"),json={"game_id":gid,"row":0,"col":0,"action":"win"}).status_code==422
        valid=client.post("/api/game/click",headers=auth("Player"),json={"game_id":gid,"row":0,"col":0})
        assert valid.status_code==200
        assert not any(c["mine"] for c in valid.json()["cells"] if not c["revealed"])


def test_inactive_duel_rewards_and_pair_cooldown(server):
    async def case():
        await users(server)
        lobby={"code":"ABUSE1","host":"Player","guest":"Other","status":"playing","mode":"battle_ranked","config":{"rows":10,"cols":10,"mines":20,"lives":2}}
        await runtime.db.lobbies.insert_one(dict(lobby))
        game=state._LobbyGame(lobby["code"],lobby)
        ids=await authority.persist_duel(runtime.db,lobby["code"],game,"Player","battle_ranked")
        for nick, gid in ids.items():
            first=await rewards._settle_verified_game(nick,gid)
            second=await rewards._settle_verified_game(nick,gid)
            assert first["coins_awarded"]==second["coins_awarded"]==0
            assert first["rating_delta"]==second["rating_delta"]==0
            player=await dependencies._get_player(nick)
            assert player["rating"]==500 and player["coins"]==1000
            assert not player.get("achievements_unlocked")
        assert await runtime.db.leaderboard.count_documents({})==0
        assert await service.ranked_repeat_blocked("Player","Other")
        assert await service.ranked_repeat_blocked("Other","Player")
        assert not await service.ranked_repeat_blocked("Player","Third")
        # A player who actually played can win; an idle forfeiter can't avoid their rating penalty.
        game=state._LobbyGame("ACTV01",{**lobby,"code":"ACTV01"})
        await runtime.db.lobbies.insert_one({**lobby,"code":"ACTV01"})
        game.ensure_player("Player")
        game.players["Player"].open(0,0)
        ids=await authority.persist_duel(runtime.db,"ACTV01",game,"Player","battle_ranked")
        won=await rewards._settle_verified_game("Player",ids["Player"])
        lost=await rewards._settle_verified_game("Other",ids["Other"])
        assert won["coins_awarded"]>0 and won["rating_delta"]>0
        assert lost["coins_awarded"]==0 and lost["rating_delta"]<0
        assert await runtime.db.leaderboard.count_documents({})==1
    run(case())


def test_parallel_lobby_capacity_and_flag_limit(server):
    async def case():
        await users(server)
        payload=LobbyCreateRequest(mode="lobby_friend",public=False,rows=10,cols=10,mines=20)
        result=await asyncio.gather(*(multiplayer.create_lobby(payload,"Player") for _ in range(7)),return_exceptions=True)
        assert sum(isinstance(x,dict) for x in result)==3
        assert sum(isinstance(x,HTTPException) and x.status_code==429 for x in result)==4
        p=state._PlayerGame(5,5,2,2,1)
        assert p.flag(0,0)["ok"] and p.flag(0,1)["ok"]
        assert not p.flag(0,2)["ok"]
        assert p.flag(0,1)["ok"] and p.flag(0,2)["ok"]
    run(case())


def test_websocket_theme_ownership_and_invalid_frame(server):
    async def setup():
        await users(server)
        await runtime.db.lobbies.insert_one({"code":"WSAC01","host":"Player","guest":"Other","status":"playing",
            "public":False,"mode":"lobby","config":{"rows":10,"cols":10,"mines":20,"lives":2}})
    run(setup())
    state.ACTIVE_GAMES.pop("WSAC01",None)
    with TestClient(server.app) as client:
        with client.websocket_connect("/api/ws/lobbies/WSAC01") as ws:
            ws.send_json({"type":"auth","token":"Playertoken"})
            assert ws.receive_json()["type"]=="init"
            ws.send_json({"type":"theme","theme":{"mine":"mine_skull","cell":{"unexpected":"object"}}})
            msg=ws.receive_json()
            assert msg["type"]=="themes"
            assert msg["themes"]["Player"]["mine"]=="mine_default"
            assert msg["themes"]["Player"]["cell"]=="cell_default"
            ws.send_bytes(b"not-json")
            with pytest.raises(WebSocketDisconnect) as e:
                ws.receive_json()
            assert e.value.code==1003
    state.ACTIVE_GAMES.pop("WSAC01",None)
