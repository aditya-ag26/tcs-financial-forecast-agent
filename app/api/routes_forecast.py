"""Forecast endpoints: synchronous (primary) and background job (used by the UI)."""

from __future__ import annotations

import threading
import uuid

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from app.schemas.api import ForecastRequest, ForecastResponse
from app.services.container import get_container
from app.services.forecast_service import ForecastError, progress, run_forecast

router = APIRouter(prefix="/api/v1", tags=["forecast"])


def _agent_factory():
    return get_container().agent()


@router.post("/forecast", response_model=ForecastResponse,
             responses={422: {"model": ForecastResponse}, 500: {"model": ForecastResponse},
                        502: {"model": ForecastResponse}, 503: {"model": ForecastResponse}})
def create_forecast(body: ForecastRequest, request: Request):
    """Run the agent and return the structured forecast. Blocks until done (typically 1-3 min)."""
    try:
        return run_forecast(_agent_factory, body, request.client.host if request.client else None)
    except ForecastError as err:
        return JSONResponse(status_code=err.status_code, content=err.response.model_dump(mode="json"))


@router.post("/forecast/jobs", status_code=202)
def start_forecast_job(body: ForecastRequest, request: Request) -> dict:
    """Start a forecast in the background. Poll /forecast/jobs/{id} for live progress."""
    request_id = str(uuid.uuid4())
    ip = request.client.host if request.client else None

    def work():
        try:
            run_forecast(_agent_factory, body, ip, request_id=request_id, endpoint="/api/v1/forecast/jobs")
        except ForecastError:
            pass  # already logged and stored in progress

    progress.start(request_id)
    threading.Thread(target=work, daemon=True, name=f"forecast-{request_id[:8]}").start()
    return {"request_id": request_id, "status": "running"}


@router.get("/forecast/jobs/{request_id}")
def get_forecast_job(request_id: str) -> dict:
    job = progress.get(request_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Unknown job (jobs are kept in memory until restart)")
    return job
