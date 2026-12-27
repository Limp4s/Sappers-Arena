"""Brevo transactional email and Mongo-backed one-time code challenges."""
import asyncio
import hashlib
import hmac
import os
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import requests
from email_validator import EmailNotValidError, validate_email
from fastapi import HTTPException
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from backend.core.auth import utc_datetime

BREVO_URL = "https://api.brevo.com/v3/smtp/email"
CODE_LIFETIME = timedelta(minutes=10)
RESEND_COOLDOWN = timedelta(seconds=60)
MAX_ATTEMPTS = 5
RECIPIENT_DAILY_LIMIT = 5
EMAIL_INDEX_NAME = "verified_email_unique"
EMAIL_INDEX_OPTIONS = {"unique": True, "name": EMAIL_INDEX_NAME,
                       "partialFilterExpression": {"email_verified": True, "email_normalized": {"$type": "string"}}}


@dataclass(frozen=True)
class EmailSettings:
    api_key: str
    sender: str
    secret: str
    sender_name: str = "Sappers Arena"
    daily_limit: int = 250

    @property
    def enabled(self):
        return bool(self.api_key and self.sender and len(self.secret) >= 32)

    @property
    def required(self):
        return bool(self.api_key or self.sender or self.secret)


def settings():
    try:
        cap = min(300, max(10, int(os.getenv("BREVO_DAILY_LIMIT", "250"))))
    except ValueError:
        cap = 250
    return EmailSettings(os.getenv("BREVO_API_KEY", "").strip(), os.getenv("BREVO_SENDER_EMAIL", "").strip(),
                         os.getenv("EMAIL_CODE_SECRET", ""), os.getenv("BREVO_SENDER_NAME", "").strip() or "Sappers Arena", cap)


def require_enabled():
    config = settings()
    if not config.enabled:
        raise HTTPException(503, "Email service is not configured.")
    return config


def normalize_email(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 254:
        raise HTTPException(422, "Invalid email address.")
    try:
        result = validate_email(value.strip(), check_deliverability=False, allow_smtputf8=False)
        return result.normalized.lower()
    except EmailNotValidError:
        raise HTTPException(422, "Invalid email address.") from None


def _digest(secret, label, value):
    return hmac.new(secret.encode("utf-8"), f"{label}:{value}".encode("utf-8"), hashlib.sha256).hexdigest()


def _code_digest(config, challenge_id, purpose, code):
    return _digest(config.secret, "code", f"{challenge_id}:{purpose}:{code}")


async def send_code(config, recipient, code, purpose):
    """Call only the official HTTPS transactional API. Never log response body or secrets."""
    title = {"register": "Confirm your registration", "bind": "Confirm your email",
             "reset": "Reset your password", "change_password": "Confirm your password change"}[purpose]
    body = (f"Sappers Arena: {title}. " + "\n\n" +
            f"Your confirmation code: {code}" + "\n\n" +
            "The code expires in 10 minutes. Do not share it. "
            "If you did not request this, ignore this message.")
    payload = {"sender": {"email": config.sender, "name": config.sender_name},
               "to": [{"email": recipient}], "subject": f"Sappers Arena — {title}", "textContent": body}
    try:
        response = await asyncio.to_thread(requests.post, BREVO_URL,
            headers={"api-key": config.api_key, "accept": "application/json"},
            json=payload, timeout=(5, 10), allow_redirects=False)
        return response.status_code == 201
    except requests.RequestException:
        return False


async def ensure_email_index(db):
    try:
        await db.players.create_index("email_normalized", **EMAIL_INDEX_OPTIONS)
    except Exception:
        # Without the unique index concurrent bindings could grant access to
        # several accounts using one mailbox. Fail closed, not just log.
        raise HTTPException(503, "Email service temporarily unavailable.") from None


async def _reserve_budget(db, config, email, *, delivery):
    now = datetime.now(timezone.utc)
    day = now.date().isoformat()
    end = now + timedelta(days=2)
    recipient_key = "recipient:" + _digest(config.secret, "recipient", email) + ":" + day

    async def ensure(key):
        try:
            await db.email_limits.update_one({"_id": key}, {"$setOnInsert": {
                "count": 0, "last_sent": now - RESEND_COOLDOWN, "expires_at": end}}, upsert=True)
        except DuplicateKeyError:
            pass

    await ensure(recipient_key)
    reserved = await db.email_limits.update_one(
        {"_id": recipient_key, "count": {"$lt": RECIPIENT_DAILY_LIMIT},
         "last_sent": {"$lte": now - RESEND_COOLDOWN}},
        {"$inc": {"count": 1}, "$set": {"last_sent": now}})
    if not reserved.matched_count:
        raise HTTPException(429, "Too many email requests. Please wait and try again.")
    if delivery:
        global_key = f"global:{day}"
        await ensure(global_key)
        result = await db.email_limits.update_one(
            {"_id": global_key, "count": {"$lt": config.daily_limit}},
            {"$inc": {"count": 1}, "$set": {"last_sent": now}})
        if not result.matched_count:
            raise HTTPException(429, "Email delivery limit reached. Try again later.")


async def issue_challenge(db, config, *, purpose, email, fields=None, decoy=False, generic=False, background_tasks=None):
    """Create a pending registration/bind/reset. Generic reset hides account existence."""
    challenge_id = secrets.token_urlsafe(32)
    throttled = False
    try:
        await _reserve_budget(db, config, email, delivery=not decoy)
    except HTTPException:
        if not generic:
            raise
        # A generic password-reset response must remain non-enumerating but
        # still support a subsequent resend once the cooldown has expired.
        throttled = True
    code = f"{secrets.randbelow(1_000_000):06d}"
    now = datetime.now(timezone.utc)
    doc = {"_id": challenge_id, "purpose": purpose, "email_normalized": email,
           "code_digest": _code_digest(config, challenge_id, purpose, code),
           "attempts": MAX_ATTEMPTS, "created_at": now, "last_sent": now,
           "expires_at": now + CODE_LIFETIME, "consumed_at": None, "decoy": decoy,
           "target": fields or {}, "delivery_failed": throttled}
    await db.email_challenges.insert_one(doc)
    async def deliver():
        delivered = await send_code(config, email, code, purpose)
        if not delivered:
            await db.email_challenges.update_one({"_id": challenge_id}, {"$set": {"delivery_failed": True}})
        return delivered
    if not decoy and not throttled:
        # Forgot-password returns before network delivery, avoiding obvious
        # response-time enumeration caused by waiting on Brevo only for real accounts.
        if background_tasks is not None:
            background_tasks.add_task(deliver)
        elif not await deliver() and not generic:
            raise HTTPException(503, "Email delivery failed. Please try again later.")
    return challenge_id


async def resend_challenge(db, config, challenge_id):
    """Return a generic outcome even for unknown reset ids; never enumerate accounts."""
    doc = await db.email_challenges.find_one({"_id": challenge_id})
    now = datetime.now(timezone.utc)
    if not doc or doc.get("consumed_at") is not None or not utc_datetime(doc.get("expires_at")):
        return
    if utc_datetime(doc["expires_at"]) <= now or utc_datetime(doc.get("last_sent")) > now - RESEND_COOLDOWN:
        return
    try:
        await _reserve_budget(db, config, doc["email_normalized"], delivery=not doc.get("decoy"))
    except HTTPException:
        return
    code = f"{secrets.randbelow(1_000_000):06d}"
    expiry = min(now + CODE_LIFETIME, utc_datetime(doc["created_at"]) + timedelta(minutes=30))
    if expiry <= now:
        return
    result = await db.email_challenges.update_one(
        {"_id": challenge_id, "last_sent": doc["last_sent"], "consumed_at": None,
         "expires_at": {"$gt": now}},
        {"$set": {"code_digest": _code_digest(config, challenge_id, doc["purpose"], code),
                  "last_sent": now, "expires_at": expiry, "attempts": MAX_ATTEMPTS,
                  "delivery_failed": False}})
    if result.matched_count and not doc.get("decoy"):
        if not await send_code(config, doc["email_normalized"], code, doc["purpose"]):
            await db.email_challenges.update_one({"_id": challenge_id, "last_sent": now}, {"$set": {"delivery_failed": True}})


async def consume_challenge(db, config, challenge_id, code, purposes):
    """Atomic one-time verification; wrong guesses decrement remaining attempts."""
    error = HTTPException(400, "Invalid or expired confirmation code.")
    doc = await db.email_challenges.find_one({"_id": challenge_id, "purpose": {"$in": purposes}})
    if not doc:
        raise error
    now = datetime.now(timezone.utc)
    active = {"_id": challenge_id, "purpose": doc["purpose"], "consumed_at": None,
              "attempts": {"$gt": 0}, "expires_at": {"$gt": now},
              "code_digest": doc.get("code_digest"), "delivery_failed": False}
    digest = _code_digest(config, challenge_id, doc["purpose"], code)
    if doc.get("decoy") or not hmac.compare_digest(str(doc.get("code_digest", "")), digest):
        await db.email_challenges.update_one(active, {"$inc": {"attempts": -1}})
        raise error
    result = await db.email_challenges.find_one_and_update(
        active, {"$set": {"consumed_at": now}, "$unset": {"code_digest": ""}},
        return_document=ReturnDocument.BEFORE)
    if not result:
        raise error
    # Delete pending password hash only after returned snapshot is in memory.
    await db.email_challenges.update_one({"_id": challenge_id, "consumed_at": now}, {"$unset": {"target": ""}})
    return result
