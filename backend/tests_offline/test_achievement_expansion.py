"""Regression tests for the 14 new achievements; only mocked server/database."""
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace
import asyncio
import json

from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

from backend.services import achievements as a
from backend.services.catalogs import SHOP_CATALOG
from backend.services.secret_achievements import SECRET_IDS
from backend.core import runtime
from backend.routes import accounts, progression
from test_core_security import seed, server


def result(**updates):
    return SimpleNamespace(**({
        "won": True, "time_seconds": 200, "lives_remaining": 2, "lives_total": 3,
        "flags": 25, "mode": "custom", "level_id": None, "rows":20, "cols":20,
    } | updates))


def test_catalog_adds_exactly_four_visible_ten_opaque_last():
    defs = a.achievement_defs()
    assert len(defs) == 60
    assert [d["id"] for d in defs[-14:-10]] == ["campaign_50", "big_board_clear", "precise_25", "skin_quartet"]
    assert defs[-10:] == [{"id": aid, "secret": True, "target": 0} for aid in SECRET_IDS]
    public = a.public_state({"achievements_unlocked": {"secret_01": 123}})
    private = a.public_state({"achievements_unlocked": {"secret_01": 123}}, include_private_progress=True)
    assert public["unlocked"] == private["unlocked"] == {"secret_01": 123}
    assert "revealed" not in public
    assert set(private["revealed"]) == {"secret_01"}
    assert set(private["revealed"]["secret_01"]) == {"en","ru","uk","cs","es","fr","de","zh"}
    assert "January 1" in private["revealed"]["secret_01"]["en"]["condition"]
    locked = a.public_state({}, include_private_progress=True)
    assert locked["revealed"] == {} and not (set(locked["progress"]) & set(SECRET_IDS))
    assert "January 1" not in json.dumps(defs) + json.dumps(public)


def test_four_visible_and_board_secret_rules_require_real_clear_and_evidence():
    progress = {"campaign_progress": {str(i): {"completed": True} for i in range(1,51)}}
    owned = [next(k for k,v in SHOP_CATALOG.items() if v["category"]==cat) for cat in a.SHOP_CATEGORIES]
    assert "campaign_50" in a._ach_should_unlock(progress)
    assert "campaign_50" not in a._ach_should_unlock({"campaign_progress": {**progress["campaign_progress"], "50":{"completed":False}}})
    assert "skin_quartet" in a._ach_should_unlock({"owned_items": owned})
    assert "skin_quartet" not in a._ach_should_unlock({"owned_items": owned[:-1]})
    board = {"board_cleared":True,"mine_count":80,"correct_flags":25,"flags_placed":25}
    earned = set(a._ach_should_unlock({}, result(), evidence=board))
    assert {"big_board_clear", "precise_25"} <= earned
    assert not ({"big_board_clear", "precise_25"} & set(a._ach_should_unlock({}, result(), evidence={**board,"board_cleared":False})))
    assert "precise_25" not in a._ach_should_unlock({}, result(flags=26), evidence=board)
    assert "big_board_clear" not in a._ach_should_unlock({}, result(rows=19), evidence=board)
    assert "secret_07" in a._ach_should_unlock({}, result(flags=7), evidence={**board,"correct_flags":7})
    assert "secret_07" not in a._ach_should_unlock({}, result(flags=8), evidence={**board,"correct_flags":7})
    assert "secret_08" in a._ach_should_unlock({}, result(lives_remaining=1), evidence=board)
    assert "secret_08" not in a._ach_should_unlock({}, result(lives_remaining=1), evidence={**board,"mine_count":29})
    assert "secret_09" in a._ach_should_unlock({}, result(mode="battle_ranked",lives_remaining=3,flags=0), evidence={**board,"correct_flags":0,"flags_placed":0})
    assert "secret_09" not in a._ach_should_unlock({}, result(mode="battle_ranked",lives_remaining=3,flags=0), evidence={**board,"correct_flags":0,"flags_placed":1})
    both = [k for cat in a.SHOP_CATEGORIES for k in [x for x,v in SHOP_CATALOG.items() if v["category"]==cat][:2]]
    assert "secret_10" in a._ach_should_unlock({"owned_items": both})
    assert "secret_10" not in a._ach_should_unlock({"owned_items": both[:-1]})


def test_calendar_rules_utc_and_anniversary_boundary():
    def earned(year, month, day, hour=12, tz=timezone.utc, player=None):
        return set(a._ach_should_unlock(player or {}, visit_at=datetime(year,month,day,hour,tzinfo=tz)))
    assert "secret_01" in earned(2027,1,1)
    assert "secret_01" not in earned(2027,1,2)
    assert "secret_01" not in earned(2027,1,1,0,tz=timezone(timedelta(hours=2))) # still Dec 31 UTC
    assert "secret_02" in earned(2027,10,31)
    assert "secret_03" in earned(2028,2,29)
    assert "secret_04" in earned(2027,8,13)
    assert "secret_04" not in earned(2027,8,14)
    assert "secret_05" in earned(2027,1,2,3) and "secret_05" not in earned(2027,1,2,4)
    assert "secret_06" in earned(2027,6,6,player={"created_at":"2026-06-06T12:50:00+00:00"})
    assert "secret_06" not in earned(2027,6,6,player={"created_at":"2027-06-06T10:00:00+00:00"})
    assert not (set(SECRET_IDS) & set(a._ach_should_unlock({})))


def test_visit_unlock_persisted_once_and_public_read_never_awards():
    db = AsyncMongoMockClient()["achievement_visit_offline"]
    async def get(nick):
        return await db.players.find_one({"nickname_lower":nick.lower()})
    async def scenario():
        await db.players.insert_one({"nickname":"Sample","nickname_lower":"sample","created_at":"2026-06-06T10:00:00+00:00"})
        at=datetime(2027,1,1,12,tzinfo=timezone.utc)
        assert not await a.recheck_and_persist(db,get,"Sample")
        assert "secret_01" in await a.recheck_and_persist(db,get,"Sample",visit_at=at)
        first=(await get("Sample"))["achievements_unlocked"]["secret_01"]
        assert not await a.recheck_and_persist(db,get,"Sample",visit_at=at)
        assert (await get("Sample"))["achievements_unlocked"]["secret_01"]==first
    asyncio.run(scenario())


def test_authenticated_web_entry_me_awards_new_year_once(server, monkeypatch):
    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)

    monkeypatch.setattr(accounts, "datetime", FixedClock)
    async def setup():
        await seed(server, nickname="VisitUser")
        real_now = datetime.now(timezone.utc)
        await runtime.db.sessions.insert_one({
            "nickname": "VisitUser", "token": "local-mock-visit",
            "created_at": real_now, "expires_at": real_now + timedelta(days=1),
            "auth_version":0, "player_uuid":"test-VisitUser",
        })
    asyncio.run(setup())
    with TestClient(server.app) as client:
        before = client.get("/api/achievements/VisitUser")
        assert before.status_code == 200 and "secret_01" not in before.json()["unlocked"]
        assert client.get("/api/me").status_code == 401
        headers = {"X-Session-Token":"local-mock-visit"}
        visit = client.get("/api/me", headers=headers)
        assert visit.status_code == 200, visit.text
        assert "secret_01" in visit.json()["new_unlocked"]
        assert "secret_01" not in client.get("/api/me", headers=headers).json()["new_unlocked"]
        own = client.get("/api/achievements/me", headers=headers).json()
        assert "January 1" in own["revealed"]["secret_01"]["en"]["condition"]
        public = client.get("/api/achievements/VisitUser").json()
        assert "secret_01" in public["unlocked"] and "revealed" not in public
        assert "January 1" not in client.get("/api/achievements/defs").text
