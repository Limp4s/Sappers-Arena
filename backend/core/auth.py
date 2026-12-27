"""Password verification and expiring sessions; legacy formats remain readable."""

import hashlib
import secrets
import string
from datetime import datetime, timezone, timedelta
from fastapi import HTTPException

PASSWORD_ROUNDS = 600_000
SESSION_LIFETIME = timedelta(days=30)

def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), PASSWORD_ROUNDS).hex()
    return f"pbkdf2_sha256${PASSWORD_ROUNDS}${salt}${digest}"

def verify_password(password: str, stored: str) -> bool:
    if not isinstance(stored, str) or not stored or not isinstance(password, str):
        return False
    try:
        parts = stored.split("$")
        if len(parts) == 4 and parts[0] == "pbkdf2_sha256":
            rounds = int(parts[1])
            if not 120_000 <= rounds <= 2_000_000:
                return False
            digest = hashlib.pbkdf2_hmac("sha256", password.encode(), parts[2].encode(), rounds).hex()
            return secrets.compare_digest(digest, parts[3])
        if len(parts) == 3 and parts[0] == "pbkdf2":
            digest = hashlib.pbkdf2_hmac("sha256", password.encode(), parts[1].encode(), 120_000).hex()
            return secrets.compare_digest(digest, parts[2])
        if len(parts) == 2:
            digest = hashlib.sha256(f"{parts[0]}:{password}".encode()).hexdigest()
            return secrets.compare_digest(digest, parts[1])
        if len(parts) == 1:
            return secrets.compare_digest(hashlib.sha256(password.encode()).hexdigest(), stored)
    except (ValueError, TypeError, OverflowError):
        pass
    return False

def password_needs_upgrade(stored: str) -> bool:
    try:
        return not stored.startswith("pbkdf2_sha256$") or int(stored.split("$")[1]) < PASSWORD_ROUNDS
    except (AttributeError, ValueError, IndexError):
        return True

def validate_password(password: str):
    if not password or len(password) < 8:
        raise HTTPException(422, "Password must be at least 8 characters.")
    if len(password) > 100:
        raise HTTPException(422, "Password too long.")

def generate_random_password(length: int = 16) -> str:
    return ''.join(secrets.choice(string.ascii_letters + string.digits) for _ in range(max(16, length)))

def utc_datetime(value):
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
    return None

async def authenticate_session(db, token: str):
    if not isinstance(token, str) or not token or len(token) > 128:
        return None
    session = await db.sessions.find_one({"token": token})
    if not session or not isinstance(session.get("nickname"), str):
        return None
    created = utc_datetime(session.get("created_at"))
    explicit = session.get("expires_at")
    expiry = utc_datetime(explicit) if explicit is not None else (created + SESSION_LIFETIME if created else None)
    if not expiry:
        return None
    now = datetime.now(timezone.utc)
    if explicit is None or isinstance(explicit, str):
        # Even expired legacy tokens acquire a real date so Mongo TTL can
        # clean them up; expiration is still enforced synchronously here.
        await db.sessions.update_one({"token": token, "expires_at": explicit}, {"$set": {"expires_at": expiry}})
    if expiry <= now:
        return None
    # A deleted account must not retain an authenticated session.
    player = await db.players.find_one({"nickname_lower": session["nickname"].lower()}, {"nickname": 1})
    if not player:
        return None
    last_seen = utc_datetime(session.get("last_seen_at"))
    if not last_seen or last_seen < now - timedelta(minutes=1):
        await db.sessions.update_one({"token": token}, {"$set": {"last_seen_at": now}})
    return player.get("nickname")


async def create_session(db, nickname, response, *, secure=True, same_site="lax"):
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    await db.sessions.insert_one({"token": token, "nickname": nickname, "created_at": now, "last_seen_at": now, "expires_at": now + SESSION_LIFETIME})
    response.set_cookie("session_token", token, httponly=True, secure=secure, samesite=same_site, max_age=int(SESSION_LIFETIME.total_seconds()))
    return token
