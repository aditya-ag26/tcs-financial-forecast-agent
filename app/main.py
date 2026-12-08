"""FastAPI application factory."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes_documents import router as documents_router
from app.api.routes_forecast import router as forecast_router
from app.api.routes_system import router as system_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.database import init_db

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    try:
        init_db()
        logger.info("Database ready")
    except Exception as exc:
        # Keep serving so /health can report the problem instead of a crash loop.
        logger.error("Database initialisation failed: %s", exc)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description="Agentic qualitative forecasting for TCS from quarterly filings and earnings calls.",
        lifespan=lifespan,
    )
    app.include_router(system_router)
    app.include_router(documents_router)
    app.include_router(forecast_router)
    return app


app = create_app()
