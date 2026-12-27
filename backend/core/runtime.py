"""Shared database connection, environment settings and rate limiter.

Database initialization is explicit at app startup/creation. Route and service
modules safely import this module without opening a connection.
"""
import os
from pathlib import Path
from typing import List

from dotenv import load_dotenv
from motor import motor_asyncio
from slowapi import Limiter
from slowapi.util import get_remote_address

from .database import mongo_client_options
from .indexes import ensure_indexes

db = None
client = None
COOKIE_SECURE = True
COOKIE_SAMESITE = "lax"
limiter = Limiter(key_func=get_remote_address)

def configure_database():
    global db, client, COOKIE_SECURE
    root = Path(__file__).resolve().parents[1]
    if not os.environ.get("MONGO_URL") or not os.environ.get("DB_NAME"):
        load_dotenv(root / ".env", override=False)
    if os.environ.get("SAPPERS_ENV_FILE") == "server.env":
        load_dotenv(root / "server.env", override=False)
    COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "true").lower() != "false"
    uri = os.environ["MONGO_URL"]
    client = motor_asyncio.AsyncIOMotorClient(uri, **mongo_client_options(uri))
    db = client[os.environ["DB_NAME"]]

def _get_cors_origins() -> List[str]:
    raw = os.environ.get('CORS_ORIGINS', '*')
    if raw is None:
        return ['*']
    raw = str(raw).strip()
    if raw == '' or raw == '*':
        return ['*']
    parts = [p.strip() for p in raw.split(',')]
    parts = [p for p in parts if p]
    return parts or ['*']

def _cors_allow_credentials(origins: List[str]) -> bool:
    # Browsers require a specific Access-Control-Allow-Origin when credentials are enabled.
    # If we allow '*', we must not enable credentials, otherwise CORS will be blocked.
    return not (len(origins) == 1 and origins[0] == '*')

async def _ensure_indexes():
    await ensure_indexes(db)

def shutdown_database():
    if client is not None:
        client.close()
