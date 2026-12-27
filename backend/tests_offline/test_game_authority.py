"""Offline verified gameplay regression tests, no network/production data."""
import asyncio
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from test_core_security import server, seed, run
from backend import game_authority as authority
from backend.core import runtime, dependencies
from backend.multiplayer import state, service
from backend.services import rewards
from backend.routes import games, multiplayer


def test_server_board_privacy_ownership_and_flagging(server):
    async def case():
        await seed(server)
        await seed(server, "Other")
        a = authority
        snap = await a.create_game(runtime.db, "Player", await dependencies._get_player("Player"),
                                   a.CreateGame(mode="campaign", level_id=1, rows=40, lives=99))
        assert (snap["rows"], snap["cols"], snap["mines"], snap["lives"]) == a.level_config(1)
        assert not any(c["mine"] or c["adj"] for c in snap["cells"])
        gid = snap["game_id"]
        with pytest.raises(HTTPException) as e:
            await a.game_click(runtime.db, "Other", a.ClickGame(game_id=gid, row=0, col=0))
        assert e.value.status_code == 404
        snap = await a.game_click(runtime.db, "Player", a.ClickGame(game_id=gid, row=0, col=0, action="flag"))
        assert snap["flags"] == 1 and not snap["started"]
        snap = await a.game_click(runtime.db, "Player", a.ClickGame(game_id=gid, row=0, col=0, action="flag"))
        assert snap["flags"] == 0
        snap = await a.game_click(runtime.db, "Player", a.ClickGame(game_id=gid, row=0, col=0))
        assert snap["started"] and snap["safe_revealed"] >= 1
        doc = await runtime.db.active_games.find_one({"game_id": gid})
        assert len(doc["mine_positions"]) == snap["mines"] and [0,0] not in doc["mine_positions"]
        assert not any(c["mine"] for c in snap["cells"] if not c["revealed"])
        with pytest.raises(HTTPException) as e:
            await a.game_click(runtime.db, "Player", a.ClickGame(game_id=gid, row=39, col=39))
        assert e.value.status_code == 400
        with pytest.raises(HTTPException):
            await a.verified_game(runtime.db, "Player", gid)
        with pytest.raises(HTTPException):
            await a.create_game(runtime.db, "Player", await dependencies._get_player("Player"),
                                a.CreateGame(mode="campaign", level_id=2))
    run(case())


def test_complete_campaign_settle_twice_no_replay(server):
    async def case():
        await seed(server)
        a = authority
        snap = await a.create_game(runtime.db, "Player", await dependencies._get_player("Player"),
                                   a.CreateGame(mode="campaign", level_id=1))
        gid = snap["game_id"]
        snap = await a.game_click(runtime.db, "Player", a.ClickGame(game_id=gid,row=0,col=0))
        doc = await runtime.db.active_games.find_one({"game_id":gid})
        mines = a.points(doc, "mine_positions")
        # White-box solve for regression; no client-supplied result fields.
        for r in range(doc["rows"]):
            for c in range(doc["cols"]):
                if (r,c) not in mines:
                    snap = await a.game_click(runtime.db, "Player", a.ClickGame(game_id=gid,row=r,col=c))
        assert snap["done"] and snap["won"]
        first, second = await asyncio.gather(rewards._settle_verified_game("Player", gid),
                                              rewards._settle_verified_game("Player", gid))
        assert first["coins_awarded"] == second["coins_awarded"] > 0
        p = await dependencies._get_player("Player")
        assert p["coins"] == 1000 + first["coins_awarded"]
        assert p["achievements_stats"]["campaign_wins"] == 1
        assert p["daily_progress"]["gamesPlayed"] == 1
        assert p["campaign_progress"]["1"]["completed"]
        assert await runtime.db.leaderboard.count_documents({"id":gid}) == 1
        result = await games.submit_campaign_level_result(a.FinishGame(game_id=gid), "Player")
        assert result["progress"]["1"]["completed"]
        assert (await dependencies._get_player("Player"))["coins"] == p["coins"]
    run(case())


def test_custom_density_and_no_flags(server):
    async def case():
        await seed(server)
        a = authority
        player = await dependencies._get_player("Player")
        with pytest.raises(HTTPException):
            await a.create_game(runtime.db, "Player", player, a.CreateGame(mode="custom", rows=3, cols=3, mines=8,lives=99))
        assert len(a.generate_mines(3,3,8,(1,1))) == 8
        game = await a.create_game(runtime.db, "Player", player, a.CreateGame(
            mode="custom", rows=5, cols=5, mines=15, lives=1, no_flags=True))
        gid = game["game_id"]
        game = await a.game_click(runtime.db, "Player", a.ClickGame(game_id=gid,row=1,col=1,action="flag"))
        assert game["flags"] == 0
        game = await a.game_click(runtime.db, "Player", a.ClickGame(game_id=gid,row=1,col=1))
        assert game["started"] and game["safe_revealed"] >= 1
        assert not any(c["mine"] for c in game["cells"] if not c["revealed"])
        doc = await runtime.db.active_games.find_one({"game_id":gid})
        assert len(doc["mine_positions"]) == 15
    run(case())


def test_duel_result_and_idempotent_round(server):
    async def case():
        await seed(server)
        await seed(server, "Other")
        a = authority
        lobby = {"code":"TEST123","mode":"battle_ranked","host":"Player","guest":"Other","status":"playing",
                 "config":{"rows":10,"cols":10,"mines":20,"lives":2}}
        await runtime.db.lobbies.insert_one(lobby)
        game = state._LobbyGame("TEST123", lobby)
        game.ensure_player("Player");game.ensure_player("Other")
        p = game.players["Player"]; p.open(0,0)
        mine=next(iter(p.mines))
        old=p.safe_revealed()
        p.open(*mine)
        assert p.safe_revealed() == old  # exploded mines aren't progress
        ids, ids2 = await asyncio.gather(a.persist_duel(runtime.db,"TEST123",game,"Player","battle_ranked"),
                                           a.persist_duel(runtime.db,"TEST123",game,"Other","battle_ranked"))
        assert ids == ids2
        won = await a.verified_game(runtime.db,"Player",ids["Player"])
        lost = await a.verified_game(runtime.db,"Other",ids["Other"])
        assert won["verified_score"]["won"] and not lost["verified_score"]["won"]
        assert await runtime.db.active_games.count_documents({}) == 2
        with pytest.raises(HTTPException):
            await a.verified_game(runtime.db,"Other",ids["Player"])
        assert service._sanitize_lobby({"seed":123,"code":"TEST123"}) == {"code":"TEST123"}
        result = await multiplayer.submit_lobby_result("TEST123", {"won":True,"score":999999999}, "Other")
        assert not result["guest_result"]["won"] and result["guest_result"]["score"] != 999999999
    run(case())


def test_ws_auth_first_message_and_private_lobby(server):
    from datetime import datetime, timezone, timedelta
    from fastapi.testclient import TestClient
    from starlette.websockets import WebSocketDisconnect
    async def setup():
        await seed(server)
        await seed(server, "Other")
        await runtime.db.sessions.insert_one({"token":"membertoken","nickname":"Player",
            "expires_at":datetime.now(timezone.utc)+timedelta(days=1)})
        await runtime.db.sessions.insert_one({"token":"othertoken","nickname":"Other",
            "expires_at":datetime.now(timezone.utc)+timedelta(days=1)})
        await runtime.db.lobbies.insert_one({"code":"PRIV123","host":"Player","guest":None,"status":"waiting",
            "public":False,"mode":"lobby","seed":918273,"config":{"rows":10,"cols":10,"mines":20,"lives":2}})
    run(setup())
    with TestClient(server.app) as client:
        assert client.get("/api/lobbies/PRIV123").status_code == 401
        assert client.get("/api/lobbies/PRIV123",headers={"X-Session-Token":"othertoken"}).status_code == 403
        assert "seed" not in client.get("/api/lobbies/PRIV123",headers={"X-Session-Token":"membertoken"}).json()
        with pytest.raises(WebSocketDisconnect) as e:
            with client.websocket_connect("/api/ws/lobbies/PRIV123?token=membertoken") as ws:
                ws.send_json({"type":"ping"})
                ws.receive_json()
        assert e.value.code == 4401
        with pytest.raises(WebSocketDisconnect) as e:
            with client.websocket_connect("/api/ws/lobbies/PRIV123") as ws:
                ws.send_json({"type":"auth","token":"othertoken"})
                ws.receive_json()
        assert e.value.code == 4403
        with client.websocket_connect("/api/ws/lobbies/PRIV123") as ws:
            ws.send_json({"type":"auth","token":"membertoken"})
            init = ws.receive_json()
            assert init["type"] == "init" and init["you"] == "Player"
            assert "seed" not in init and init["your_cells"] == []
