"""End-to-end rematch protocol checks against the isolated ASGI app."""
from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
import pytest
from test_core_security import server, seed, run
from backend.core import runtime, dependencies
from backend.multiplayer import state
from backend import game_authority as authority


def auth(nick):
    return {"X-Session-Token": nick+"token"}


async def users(server):
    for nick in ("Player","Other"):
        await seed(server,nick)
        await runtime.db.sessions.insert_one({"token":nick+"token","nickname":nick,
            "expires_at":datetime.now(timezone.utc)+timedelta(days=1)})


def read_type(ws, kind):
    for _ in range(40):
        msg=ws.receive_json()
        if msg.get("type")==kind:
            return msg
    pytest.fail("No "+kind+" message")


def login(ws,nick):
    ws.send_json({"type":"auth","token":nick+"token"})
    return read_type(ws,"init")


def send(ws, round_id, typ, **extra):
    ws.send_json({"type":typ,"round_id":round_id,**extra})


def test_two_socket_loss_win_rematch_cancel_and_reconnect(server, monkeypatch):
    run(users(server))
    mines={(2,c) for c in range(5)} | {(4,0),(4,2),(4,4)}
    # Deterministic isolated test board, not a production seed.
    monkeypatch.setattr(state,"_place_mines",lambda *args: set(mines))
    with TestClient(server.app) as client:
        lobby=client.post("/api/lobbies",headers=auth("Player"),json={"mode":"lobby_friend","public":False,"rows":5,"cols":5,"mines":8,"lives":1})
        assert lobby.status_code==200,lobby.text
        code=lobby.json()["code"]
        assert client.post(f"/api/lobbies/{code}/join",headers=auth("Other")).status_code==200
        assert client.post(f"/api/lobbies/{code}/start",headers=auth("Player")).status_code==200
        path=f"/api/ws/lobbies/{code}"
        try:
            with client.websocket_connect(path) as host, client.websocket_connect(path) as guest:
                first=login(host,"Player")["round_id"]
                assert login(guest,"Other")["round_id"]==first
                send(host,first,"open",r=0,c=0)
                assert read_type(host,"player_update")["safe"]>0
                assert read_type(guest,"player_update")["safe"]>0
                send(guest,first,"open",r=0,c=0)
                read_type(host,"player_update");read_type(guest,"player_update")
                send(host,first,"open",r=2,c=0)  # loss
                first_host=read_type(host,"duel_over"); first_guest=read_type(guest,"duel_over")
                assert first_host["winner"]==first_guest["winner"]=="Other"
                assert first_host["round_id"]==first
                old_ids=first_host["game_ids"]
                # Vote then cancel without exiting or resetting the round.
                send(host,first,"rematch")
                assert read_type(host,"rematch_wait")["votes"]==["Player"]
                read_type(guest,"rematch_wait")
                send(host,first,"rematch_cancel")
                assert read_type(host,"rematch_cancelled")["votes"]==[]
                read_type(guest,"rematch_cancelled")
                send(guest,first,"rematch")
                assert read_type(host,"rematch_wait")["votes"]==["Other"]
                read_type(guest,"rematch_wait")
                send(host,first,"rematch")
                h2=read_type(host,"rematch_start"); g2=read_type(guest,"rematch_start")
                second=h2["round_id"]
                assert second==g2["round_id"] and second!=first
                assert h2["previous_round_id"]==first and h2["your_cells"]==[] and h2["your_lives"]==1
                assert client.get(f"/api/lobbies/{code}",headers=auth("Player")).json()["status"]=="playing"
                # Stale click from prior round must not mutate new board.
                send(host,first,"open",r=2,c=0)
                send(host,second,"ping")
                assert read_type(host,"pong")
                assert not state.ACTIVE_GAMES[code].players["Player"].started
                send(host,second,"open",r=0,c=0)
                read_type(host,"player_update");read_type(guest,"player_update")
                # Replace a connection within the active round. Board/counters survive.
                with client.websocket_connect(path) as replacement:
                    init=login(replacement,"Player")
                    assert init["round_id"]==second and init["status"]=="playing" and init["your_safe"]>0
                    send(guest,second,"open",r=0,c=0)
                    read_type(guest,"player_update");read_type(replacement,"player_update")
                    # Win the second round by actually clearing all safe cells.
                    for r in range(5):
                        for c in range(5):
                            pg=state.ACTIVE_GAMES[code].players["Other"]
                            if pg.done:
                                break
                            if (r,c) not in mines and (r,c) not in pg.revealed:
                                send(guest,second,"open",r=r,c=c)
                                read_type(guest,"player_update")
                                read_type(replacement,"player_update")
                    h_end=read_type(replacement,"duel_over")
                    g_end=read_type(guest,"duel_over")
                    assert h_end["winner"]==g_end["winner"]=="Other"
                    assert h_end["round_id"]==second and not set(old_ids.values()) & set(h_end["game_ids"].values())
                    # Old and new settlement receipts both remain idempotent.
                    data={"game_id":old_ids["Other"]}
                    one=client.post("/api/leaderboard",headers=auth("Other"),json=data)
                    two=client.post("/api/leaderboard",headers=auth("Other"),json=data)
                    assert one.status_code==two.status_code==200
                    assert one.json()["coins_awarded"]==two.json()["coins_awarded"]
                    assert run(runtime.db.leaderboard.count_documents({"player_name":"Other"}))==2
        finally:
            state.ACTIVE_GAMES.pop(code,None)


def test_ranked_rematch_rejection_does_not_close_socket(server):
    async def setup():
        await users(server)
        lobby={"code":"RMATCH","host":"Player","guest":"Other","status":"playing","mode":"battle_ranked",
            "public":True,"config":{"rows":10,"cols":10,"mines":20,"lives":2}}
        await runtime.db.lobbies.insert_one(dict(lobby))
        game=state._LobbyGame(lobby["code"],lobby)
        game.ensure_player("Other")
        game.players["Other"].open(0,0)
        await authority.persist_duel(runtime.db,lobby["code"],game,"Other","battle_ranked")
    run(setup())
    try:
        with TestClient(server.app) as client:
            with client.websocket_connect("/api/ws/lobbies/RMATCH") as host, client.websocket_connect("/api/ws/lobbies/RMATCH") as guest:
                first=login(host,"Player")["round_id"]
                read_type(host,"duel_over")
                assert login(guest,"Other")["round_id"]==first
                read_type(guest,"duel_over")
                for ws in (host,guest):
                    send(ws,first,"rematch")
                    msg=read_type(ws,"rematch_rejected")
                    assert msg["reason"]=="ranked_cooldown" and msg["round_id"]==first
                    send(ws,first,"ping")
                    assert read_type(ws,"pong")
                assert client.get("/api/lobbies/RMATCH",headers=auth("Player")).json()["status"]=="finished"
    finally:
        state.ACTIVE_GAMES.pop("RMATCH",None)
