"""Request lifecycle: log -> run agent -> log result. Also tracks live progress for the UI."""

from __future__ import annotations

import logging
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from app.agent.forecast_agent import AgentOutputError, ForecastAgent, InsufficientDataError
from app.core.llm import model_name
from app.db import repository
from app.schemas.api import ForecastRequest, ForecastResponse, RunMetadata, ToolCallTrace

logger = logging.getLogger(__name__)


class ForecastError(Exception):
    def __init__(self, status_code: int, response: ForecastResponse):
        super().__init__(response.error)
        self.status_code = status_code
        self.response = response


class ProgressRegistry:
    """In-memory progress of running jobs, read by the UI while a forecast runs."""

    def __init__(self) -> None:
        self._jobs: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    def start(self, request_id: str) -> None:
        with self._lock:
            self._jobs[request_id] = {"status": "running", "events": [], "started": time.time(), "result": None}

    def event(self, request_id: str, event: dict[str, Any]) -> None:
        with self._lock:
            job = self._jobs.get(request_id)
            if job is not None:
                job["events"].append({**event, "t": round(time.time() - job["started"], 2)})

    def finish(self, request_id: str, response: ForecastResponse) -> None:
        with self._lock:
            job = self._jobs.get(request_id)
            if job is not None:
                job["status"] = response.status
                job["result"] = response.model_dump(mode="json")

    def get(self, request_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(request_id)
            return {**job, "events": list(job["events"])} if job else None


progress = ProgressRegistry()


def _error_status(exc: Exception) -> int:
    if isinstance(exc, InsufficientDataError):
        return 422
    if isinstance(exc, AgentOutputError):
        return 502
    text = f"{type(exc).__name__} {exc}".lower()
    if any(k in text for k in ("api key", "api_key", "authentication", "unauthorized", "401", "permission")):
        return 503
    return 500


def run_forecast(agent_factory, request: ForecastRequest, client_ip: str | None = None,
                 request_id: str | None = None, endpoint: str = "/api/v1/forecast") -> ForecastResponse:
    request_id = request_id or str(uuid.uuid4())
    created = datetime.now(timezone.utc)
    repository.log_request(request_id, endpoint, request.task, request.model_dump(), client_ip)
    progress.start(request_id)
    start = time.perf_counter()

    def on_event(e: dict[str, Any]) -> None:
        progress.event(request_id, e)

    try:
        agent: ForecastAgent = agent_factory()
        run = agent.run(request, on_event=on_event)
        latency = int((time.perf_counter() - start) * 1000)
        traces = [r.as_trace() for r in run.tracer.records]
        response = ForecastResponse(
            request_id=request_id,
            status="success",
            report=run.report,
            metadata=RunMetadata(model=model_name(), latency_ms=latency, attempts=run.attempts,
                                 tool_calls=[ToolCallTrace(**t) for t in traces],
                                 guardrail_events=run.guardrail_events),
        )
        repository.log_success(request_id, response.model_dump(mode="json"), model_name(), latency, traces)
        progress.finish(request_id, response)
        logger.info("Forecast %s done in %d ms with %d tool calls", request_id, latency, len(traces))
        return response
    except Exception as exc:
        latency = int((time.perf_counter() - start) * 1000)
        logger.exception("Forecast %s failed", request_id)
        message = f"{type(exc).__name__}: {exc}"
        repository.log_failure(request_id, message, latency, model_name())
        response = ForecastResponse(request_id=request_id, status="failed", error=message)
        progress.finish(request_id, response)
        raise ForecastError(_error_status(exc), response) from exc
