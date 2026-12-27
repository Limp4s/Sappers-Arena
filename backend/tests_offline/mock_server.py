"""Disposable local backend for manual frontend testing. Data exists only in RAM."""
import argparse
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
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    with patch("motor.motor_asyncio.AsyncIOMotorClient", return_value=AsyncMongoMockClient()):
        import server
    print("Sappers Arena disposable backend: no production connections, all records are discarded at exit.", flush=True)
    uvicorn.run(server.app, host="127.0.0.1", port=args.port, access_log=False)


if __name__ == "__main__":
    main()
