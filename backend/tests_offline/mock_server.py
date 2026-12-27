"""Disposable local backend for manual frontend testing. Data exists only in RAM."""
import argparse
import asyncio
import secrets
import os
import sys
from pathlib import Path
from unittest.mock import patch

import uvicorn
from mongomock_motor import AsyncMongoMockClient


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--frontend-port", type=int, default=3000)
    parser.add_argument("--admin-preview", action="store_true", help="Create a disposable test-only admin account and print its password once.")
    parser.add_argument("--email-preview", action="store_true", help="Use a disposable local-only fake email outbox, printing test codes to this console.")
    args = parser.parse_args()
    for port in (args.port, args.frontend_port):
        if not 1024 <= port <= 65535:
            parser.error("Ports must be in 1024..65535")
    # Explicitly ignore the real database configuration. No real network DB.
    os.environ["MONGO_URL"] = "mongodb://127.0.0.1:1"
    os.environ["DB_NAME"] = "sappers_disposable_mock"
    os.environ["COOKIE_SECURE"] = "false"
    os.environ["CORS_ORIGINS"] = f"http://127.0.0.1:{args.frontend_port},http://localhost:{args.frontend_port}"
    os.environ.pop("SAPPERS_ENV_FILE", None)
    # A disposable preview must never deliver mail, even if the operator has
    # Brevo credentials set globally in the shell.
    for key in ("BREVO_API_KEY", "BREVO_SENDER_EMAIL", "EMAIL_CODE_SECRET"):
        os.environ.pop(key, None)
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    with patch("motor.motor_asyncio.AsyncIOMotorClient", return_value=AsyncMongoMockClient()):
        from backend import server
    if args.email_preview:
        from backend.services import email_auth
        # Keep a stable secret for the entire disposable process.
        mock_config = email_auth.EmailSettings(
            "disposable-mock-provider-key", "preview@example.com", secrets.token_hex(32))
        email_auth.settings = lambda: mock_config
        async def fake_send(config, recipient, code, purpose):
            print(f"DISPOSABLE EMAIL PREVIEW [{purpose}] {recipient}: {code}", flush=True)
            return True
        email_auth.send_code = fake_send
    if args.admin_preview:
        from backend.admin_cli import bootstrap_root
        from backend.core import runtime
        password = secrets.token_urlsafe(18)
        asyncio.run(bootstrap_root(runtime.db, password))
        print(f"Disposable admin preview: username=limp4 password={password}", flush=True)
    print("Sappers Arena disposable backend: no production connections, all records are discarded at exit.", flush=True)
    uvicorn.run(server.app, host="127.0.0.1", port=args.port, access_log=False)


if __name__ == "__main__":
    main()
