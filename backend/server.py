"""Sappers Arena ASGI entrypoint (uvicorn server:app or backend.server:app)."""
from pathlib import Path
import sys

# Render runs uvicorn from backend/. Both entrypoint styles import the same
# backend package, avoiding duplicate route/runtime state.
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from starlette.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from backend.core import runtime
from backend.routes import (
    system, games, accounts, social, progression, scores, admin, multiplayer, effects,
)


def create_app() -> FastAPI:
    runtime.configure_database()
    app = FastAPI()
    app.state.limiter = runtime.limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    origins = runtime._get_cors_origins()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=runtime._cors_allow_credentials(origins),
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(GZipMiddleware, minimum_size=1000)

    @app.middleware("http")
    async def protect_api_responses(request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api"):
            response.headers["Cache-Control"] = "no-store"
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["Referrer-Policy"] = "no-referrer"
        return response
    for module in (system, games, accounts, social, progression, scores, admin, multiplayer, effects):
        app.include_router(module.router, prefix="/api")

    app.add_event_handler("startup", runtime._ensure_indexes)
    app.add_event_handler("shutdown", runtime.shutdown_database)
    return app


app = create_app()
