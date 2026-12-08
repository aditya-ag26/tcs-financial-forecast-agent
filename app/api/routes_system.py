"""Health and request-history endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import text

from app.core.config import get_settings
from app.db import repository
from app.db.database import get_engine

router = APIRouter(tags=["system"])


@router.get("/health")
def health() -> dict:
    settings = get_settings()
    db_ok, db_error = True, None
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:  # pragma: no cover - depends on environment
        db_ok, db_error = False, str(exc).splitlines()[0]
    return {
        "status": "ok" if db_ok else "degraded",
        "database": {"ok": db_ok, "error": db_error},
        "llm": {"provider": settings.llm_provider, "model": settings.llm_model},
    }


@router.get("/api/v1/requests")
def list_requests(limit: int = Query(20, ge=1, le=200)) -> list[dict]:
    return repository.list_requests(limit)


@router.get("/api/v1/requests/{request_id}")
def get_request(request_id: str) -> dict:
    row = repository.get_request(request_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Request not found")
    return row
