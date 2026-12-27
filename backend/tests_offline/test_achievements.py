"""Offline achievement rule tests: no network or production data."""
import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).parents[2]))
from backend.services import achievements as a
from backend.services.catalogs import ACHIEVEMENTS, SHOP_CATALOG
from backend.services.progression import _daily_prev_window_key, _daily_quest_progress
from backend.game_authority import apply_action


def result(**updates):
    return SimpleNamespace(**({"won": True, "time_seconds": 9, "lives_remaining": 1,
        "lives_total": 3, "flags": 0, "mode":"campaign", "level_id":150} | updates))


def test_every_achievement_def_has_a_rule():
    ids = {x["id"] for x in ACHIEVEMENTS}
    assert ids == set(a.THRESHOLDS) | set(a.COLLECTIONS) | a.FEATS | set(a.SECRET_IDS)
    assert len(ACHIEVEMENTS) == len(ids)
    assert a.achievement_defs()[0]["target"] == 1
    assert "precise_all_mines" in ids and "comeback_1hp" in ids


def test_unearned_and_threshold_progress():
    assert not a._ach_should_unlock({})
    p = {"rating":599, "coins":9999, "achievements_stats":{"games_played":9,"win_streak":2,"flags_total":99}}
    got = a._ach_should_unlock(p)
    assert got == ["games_1","flags_1"]
    prog = a.progress_for(p)
    assert prog["games_10"] == 9 and prog["flags_100"] == 99 and prog["rating_600"] == 599
    p["rating"] = 600
    p["coins"] = 10000
    p["achievements_stats"].update(games_played=10, win_streak=3, flags_total=100)
    got = a._ach_should_unlock(p)
    assert set(["games_10", "streak_3", "flags_100","rating_600","coins_balance_10000"]).issubset(got)
    p["achievements_unlocked"] = {"games_10":1000,"unknown":9,"flags_1":0}
    assert "games_10" not in a._ach_should_unlock(p)
    assert a.public_state(p)["unlocked"] == {"games_10":1000}


def test_campaign_requires_distinct_completed_levels():
    p = {"achievements_stats": {"campaign_wins":1000,"campaign_highest_level":200},
         "campaign_progress": {"1":{"completed":True}, "2":{"completed":False}, "200":{"completed":True}, "201":{"completed":True}}}
    got = a._ach_should_unlock(p)
    assert "campaign_1" in got and "campaign_10" not in got and "campaign_complete" not in got
    assert a.progress_for(p)["campaign_complete"] == 2
    p["campaign_progress"] = {str(n):{"completed":True} for n in range(1,201)}
    assert {"campaign_1","campaign_10","campaign_half","campaign_complete"}.issubset(a._ach_should_unlock(p))


def test_full_board_required_and_special_feats():
    p = {}
    assert not a._ach_should_unlock(p,result(),evidence={"board_cleared":False,"flags_placed":0})
    ev = {"board_cleared":True,"flags_placed":0,"mine_count":5,"correct_flags":0}
    got = a._ach_should_unlock(p,result(), evidence=ev)
    assert {"speed_win_10","speed_win_20","speed_win_30","speed_win_60","no_flags_win","comeback_1hp","hard_lesson"}.issubset(got)
    assert "flawless_win" not in got and "precise_all_mines" not in got
    # Removed flags disqualify no-flags even if the final count is zero.
    got = a._ach_should_unlock(p,result(time_seconds=10,lives_total=1), evidence={**ev,"flags_placed":1})
    assert "speed_win_10" not in got and "no_flags_win" not in got and "flawless_win" in got
    got = a._ach_should_unlock(p,result(flags=5), evidence={**ev,"correct_flags":5,"flags_placed":5})
    assert "precise_all_mines" in got
    assert "precise_all_mines" not in a._ach_should_unlock(p,result(flags=6), evidence={**ev,"correct_flags":5,"flags_placed":6})
    assert not a._ach_should_unlock(p,result(won=False),evidence=ev)


def test_flag_history_deduplicates_toggles():
    g = {"mode":"custom","rows":5,"cols":5,"mine_count":5,"lives":2,"flag_history":[],
         "mine_positions":[],"revealed":[],"flags":[],"started":False,"done":False,"won":False}
    for _ in range(10):
        apply_action(g,1,1,"flag")
    apply_action(g,2,2,"flag")
    assert a.game_evidence(g)["flags_placed"] == 2
    assert len(g["flags"]) == 1


def test_collections_match_store():
    p = {"owned_items": list(SHOP_CATALOG)}
    assert set(a.COLLECTIONS).issubset(a._ach_should_unlock(p))
    p["owned_items"].remove(next(iter(a.collection_ids("mine"))))
    assert "collect_mines_all" not in a._ach_should_unlock(p)
    assert "collect_shop_all" not in a._ach_should_unlock(p)
    assert "collect_flags_all" in a._ach_should_unlock(p)


def test_atomic_claim_distinct_quests_and_duplicate_retry():
    async def case():
        db = AsyncMongoMockClient()["achievement_test"]
        await db.players.insert_one({"nickname":"Player","nickname_lower":"player","coins":100,
           "daily_window":"2026-12-27-1","daily_active":["q1","q2"],
           "daily_progress":{"gamesPlayed":5},"daily_claimed":{},
           "achievements_stats":{"daily_claim_last_window":"2026-12-27-0","daily_claim_streak":4},
           "achievements_unlocked":{}})
        async def get(nick):
            return await db.players.find_one({"nickname_lower":nick.lower()})
        async def ensure(p):
            return p
        one={"id":"q1","type":"gamesPlayed","target":1,"rewardCoins":6}
        two={"id":"q2","type":"gamesPlayed","target":2,"rewardCoins":9}
        args=lambda q: (db,get,ensure,"Player",q,_daily_prev_window_key,_daily_quest_progress)
        out=await asyncio.gather(a.claim_daily_atomic(*args(one)), a.claim_daily_atomic(*args(two)),
                                 a.claim_daily_atomic(*args(one)), return_exceptions=True)
        assert sum(isinstance(x,dict) for x in out)==2
        assert sum(isinstance(x,HTTPException) for x in out)==1
        p=await get("Player")
        assert p["coins"]==115 and p["achievements_stats"]["coins_earned_total"]==15
        assert p["achievements_stats"]["daily_claims"]==2
        assert p["achievements_stats"]["daily_claim_streak"]==5
        assert "daily_streak_5" in p["achievements_unlocked"] and "daily_claim_1" in p["achievements_unlocked"]
        ts=p["achievements_unlocked"]["daily_streak_5"]
        assert not await a.recheck_and_persist(db,get,"Player")
        assert (await get("Player"))["achievements_unlocked"]["daily_streak_5"]==ts
    asyncio.run(case())


def test_settlement_uses_server_flag_history_and_disallows_empty_duel_feats(server):
    from backend import game_authority as authority
    from backend.core import runtime, dependencies
    from backend.services import rewards
    from backend.multiplayer import state
    from test_core_security import seed

    async def case():
        await seed(server)
        await seed(server,"Other")
        p = await dependencies._get_player("Player")
        snap = await authority.create_game(runtime.db,"Player",p,authority.CreateGame(mode="campaign",level_id=1))
        gid = snap["game_id"]
        # Add and remove flag before solving, with no final flags remaining.
        for _ in range(2):
            await authority.game_click(runtime.db,"Player",authority.ClickGame(game_id=gid,row=1,col=1,action="flag"))
        await authority.game_click(runtime.db,"Player",authority.ClickGame(game_id=gid,row=0,col=0))
        doc = await runtime.db.active_games.find_one({"game_id":gid})
        mines = authority.points(doc,"mine_positions")
        for r in range(doc["rows"]):
            for c in range(doc["cols"]):
                if (r,c) not in mines:
                    snap=await authority.game_click(runtime.db,"Player",authority.ClickGame(game_id=gid,row=r,col=c))
        assert snap["done"] and snap["won"] and not snap["flags"]
        first=await rewards._settle_verified_game("Player",gid)
        second=await rewards._settle_verified_game("Player",gid)
        assert first["new_unlocked"]==second["new_unlocked"]
        p=await dependencies._get_player("Player")
        assert p["achievements_stats"]["flags_total"]==1
        assert p["daily_progress"]["flagsPlaced"]==1
        assert "no_flags_win" not in p["achievements_unlocked"]
        assert not p["daily_progress"]["winsNoFlags"]
        # Legitimate duel victory due to timeout/forfeit records a win but not a board-clearing feat.
        lobby={"code":"ASH123","host":"Other","guest":"Player","mode":"battle_ranked",
               "status":"playing","config":{"rows":10,"cols":10,"mines":20,"lives":2}}
        await runtime.db.lobbies.insert_one(lobby)
        game=state._LobbyGame(lobby["code"],lobby)
        game.ensure_player("Other")
        game.players["Other"].open(0,0)
        ids=await authority.persist_duel(runtime.db,lobby["code"],game,"Other","battle_ranked")
        await rewards._settle_verified_game("Other",ids["Other"])
        other=await dependencies._get_player("Other")
        assert "duel_wins_1" in other["achievements_unlocked"]
        assert not set(other["achievements_unlocked"]) & a.FEATS
        assert other["daily_progress"]["winsUnder60"]==0 and other["daily_progress"]["winsFlawless"]==0
    asyncio.run(case())
from test_core_security import server
