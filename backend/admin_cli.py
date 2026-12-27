"""Operator-only root administration. Never imported by the HTTP application."""
import argparse
import asyncio
import getpass
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient
from pymongo.errors import DuplicateKeyError

try:
    from .core.auth import hash_password, validate_password
    from .core.database import mongo_client_options
    from .services.catalogs import STARTER_COINS
except ImportError:
    from core.auth import hash_password, validate_password
    from core.database import mongo_client_options
    from services.catalogs import STARTER_COINS

ROOT_NICKNAME = "limp4"

class AdminCliError(RuntimeError):
    pass

async def bootstrap_root(db, password: str, *, rotate: bool = False):
    validate_password(password)
    existing = await db.players.find_one({"nickname_lower": ROOT_NICKNAME})
    if existing is not None:
        if not rotate:
            raise AdminCliError("Root already exists; explicitly pass --rotate.")
        result = await db.players.update_one({"_id": existing["_id"]}, {"$set": {"password_hash": hash_password(password), "is_admin": True}, "$inc": {"auth_version": 1}})
        if result.matched_count != 1:
            raise AdminCliError("Root account changed concurrently.")
        await db.sessions.delete_many({"nickname": existing["nickname"]})
        return "rotated"
    if rotate:
        raise AdminCliError("Root does not exist; omit --rotate to bootstrap it.")
    # Initial number 0 is reserved for the root. Existing data is untouched.
    number = 0 if not await db.players.find_one({"player_num": 0}) else None
    doc = {
        "player_uuid": str(uuid.uuid4()),
        "nickname": ROOT_NICKNAME,
        "nickname_lower": ROOT_NICKNAME,
        "password_hash": hash_password(password),
        "is_admin": True,
        "coins": STARTER_COINS,
        "owned_items": [],
        "rating": 500,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "onboarding_done": False,
    }
    if number is not None:
        doc["player_num"] = number
    try:
        await db.players.create_index("nickname_lower", unique=True)
        await db.players.insert_one(doc)
    except DuplicateKeyError:
        raise AdminCliError("Root account was created concurrently.")
    return "created"

def main():
    parser = argparse.ArgumentParser(description="Create or rotate the reserved root account as a DB operator.")
    parser.add_argument("--db-name", required=True, help="Must match the configured DB_NAME.")
    parser.add_argument("--rotate", action="store_true", help="Explicitly rotate existing root credentials and revoke its sessions.")
    args = parser.parse_args()
    # Do not silently load server.env or print connection strings.
    if not os.environ.get("MONGO_URL") or not os.environ.get("DB_NAME"):
        load_dotenv(Path(__file__).parent / ".env", override=False)
    uri = os.environ.get("MONGO_URL")
    configured_db = os.environ.get("DB_NAME")
    if not uri or configured_db != args.db_name:
        parser.error("MONGO_URL and matching DB_NAME must be configured.")
    confirm = input(f"Type the database name {args.db_name!r} to confirm: ")
    if confirm != args.db_name:
        parser.error("Database confirmation did not match.")
    password = getpass.getpass("New root password: ")
    if password != getpass.getpass("Repeat password: "):
        parser.error("Passwords do not match.")
    try:
        validate_password(password)
    except Exception:
        parser.error("Password must contain 8–100 characters.")
    async def perform():
        client = AsyncIOMotorClient(uri, **mongo_client_options(uri))
        try:
            return await bootstrap_root(client[configured_db], password, rotate=args.rotate)
        finally:
            client.close()
    try:
        status = asyncio.run(perform())
    except AdminCliError as exc:
        # Only the operator-safe messages defined above.
        parser.exit(1, f"Could not administer root: {exc}\n")
    except Exception:
        parser.exit(1, "Could not administer root. Check DB privileges and connection.\n")
    print(f"Root account {status}; existing sessions revoked on rotation.")

if __name__ == "__main__":
    main()
