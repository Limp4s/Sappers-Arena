"""Database index definitions (never alter existing user documents)."""

import logging
logger = logging.getLogger(__name__)

INDEXES = (
    ("players", "nickname_lower", {"unique": True}),
    ("players", [("rating", -1)], {}),
    ("players", [("coins", -1)], {}),
    ("leaderboard", [("mode", 1)], {}),
    ("leaderboard", [("player_name", 1)], {}),
    ("leaderboard", [("mode", 1), ("won", -1), ("score", -1)], {}),
    ("sessions", "token", {"unique": True}),
    ("sessions", "nickname", {}),
    ("sessions", "expires_at", {"expireAfterSeconds": 0}),
    ("sessions", "last_seen_at", {}),
    ("active_games", "game_id", {"unique": True}),
    ("active_games", "nickname", {}),
    ("active_games", "expires_at", {"expireAfterSeconds": 0}),
)

async def ensure_indexes(db):
    # _id is already unique, attempting unique=True aborts the old Mongo setup.
    for collection, key, options in INDEXES:
        try:
            await db[collection].create_index(key, **options)
        except Exception as exc:
            logger.warning("Failed to ensure index on %s (%s)", collection, type(exc).__name__)
