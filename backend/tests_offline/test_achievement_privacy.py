"""Public achievement progress cannot reveal private account state."""
import asyncio

from mongomock_motor import AsyncMongoMockClient

from backend.core import runtime
from backend.routes import progression
from backend.services import achievements


def test_private_economy_and_daily_metrics_hidden_from_public_state():
    player = {
        "nickname": "PrivacyExample", "coins": 1234, "rating": 640,
        "achievements_stats": {
            "coins_earned_total": 4321, "daily_claims": 0,
            "daily_claim_streak": 3, "games_played": 12,
        },
        "achievements_unlocked": {"games_10": 1000},
    }
    public = achievements.public_state(player)
    private = achievements.public_state(player, include_private_progress=True)
    for aid in ("coins_balance_10000", "coins_earned_total_10000", "daily_claim_1", "daily_streak_5"):
        assert aid not in public["progress"]
        assert aid in private["progress"]
    assert private["progress"]["coins_balance_10000"] == 1234
    assert private["progress"]["coins_earned_total_10000"] == 4321
    assert public["unlocked"] == private["unlocked"] == {"games_10": 1000}
    assert public["unlocked_count"] == 1
    assert public["progress"]["games_50"] == 12


def test_public_route_redacts_and_self_route_preserves_full_progress(monkeypatch):
    database = AsyncMongoMockClient()["achievement_privacy_offline"]
    monkeypatch.setattr(runtime, "db", database)
    async def no_write(_nickname):
        return []
    monkeypatch.setattr(progression, "_ach_recheck_and_persist", no_write)

    async def scenario():
        await database.players.insert_one({
            "nickname": "PrivacyExample", "nickname_lower": "privacyexample", "coins": 987,
            "achievements_stats": {"daily_claim_streak": 3},
            "achievements_unlocked": {"daily_claim_1": 12345},
        })
        other = await progression.get_player_achievements_public("PrivacyExample")
        mine = await progression.get_my_achievements("PrivacyExample")
        assert "coins_balance_10000" not in other["progress"]
        assert mine["progress"]["coins_balance_10000"] == 987
        assert "daily_streak_5" not in other["progress"]
        assert mine["progress"]["daily_streak_5"] == 3
        assert other["unlocked"] == mine["unlocked"] == {"daily_claim_1": 12345}
        assert other["progress"]["daily_claim_1"] == 1
    asyncio.run(scenario())
