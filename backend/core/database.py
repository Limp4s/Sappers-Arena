"""Connection options and collision-resistant player number allocation."""
import certifi
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError
from urllib.parse import urlsplit, parse_qs

def mongo_client_options(uri: str) -> dict:
    # SRV connections use TLS by default; local mongodb:// HTTP-like loopback
    # development instances generally have no TLS certificate.
    parsed = urlsplit(uri)
    opts = {key.lower(): [v.lower() for v in values] for key, values in parse_qs(parsed.query).items()}
    tls = opts.get("tls", opts.get("ssl", []))
    secure = ("true" in tls) if tls else parsed.scheme.lower() == "mongodb+srv"
    return {"tlsCAFile": certifi.where()} if secure else {}

async def next_player_num(db):
    # Some old installs created duplicate/fallback ids before the counter
    # was initialized. Do not silently renumber existing players.
    existing = await db.players.find(
        {"player_num": {"$type": "number"}}, {"player_num": 1}
    ).sort("player_num", -1).limit(1).to_list(length=1)
    max_number = max(0, int(existing[0].get("player_num", 0))) if existing else 0
    try:
        await db.counters.update_one({"_id": "player_num"}, {"$max": {"seq": max_number}}, upsert=True)
    except DuplicateKeyError:
        # A concurrent request initialized the counter.
        await db.counters.update_one({"_id": "player_num"}, {"$max": {"seq": max_number}})
    doc = await db.counters.find_one_and_update(
        {"_id": "player_num"}, {"$inc": {"seq": 1}},
        return_document=ReturnDocument.AFTER,
    )
    if not doc:
        raise RuntimeError("Unable to allocate player number")
    return int(doc["seq"])
