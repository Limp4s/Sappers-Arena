"""API health and service root endpoints."""
import os
from fastapi import APIRouter


router = APIRouter()


@router.get("/health")
async def health():
    return {
        "ok": True,
        "service": "sappers-arena",
        "commit": os.getenv("RENDER_GIT_COMMIT") or os.getenv("GIT_COMMIT"),
        "build": os.getenv("RENDER_SERVICE_ID"),
    }


@router.get("/")
async def root():
    return {"message": "Mine Grid API online"}
