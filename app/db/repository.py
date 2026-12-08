"""Small data-access layer for request logging."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

from app.db.database import session_scope
from app.db.models import ForecastRequestLog, ToolCallLog


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def log_request(
    request_id: str, endpoint: str, task: str, payload: dict[str, Any], client_ip: str | None
) -> None:
    """Persist the incoming request *before* any work starts, so failures are logged too."""
    with session_scope() as s:
        s.add(
            ForecastRequestLog(
                id=request_id,
                endpoint=endpoint,
                task=task,
                request_payload=payload,
                client_ip=client_ip,
                status="pending",
            )
        )


def log_success(
    request_id: str,
    response_json: dict[str, Any],
    model: str,
    latency_ms: int,
    tool_calls: list[dict[str, Any]],
) -> None:
    with session_scope() as s:
        row = s.get(ForecastRequestLog, request_id)
        if row is None:
            return
        row.status = "success"
        row.response_json = response_json
        row.llm_model = model
        row.latency_ms = latency_ms
        row.completed_at = _now()
        for i, call in enumerate(tool_calls, 1):
            row.tool_calls.append(
                ToolCallLog(
                    seq=i,
                    tool_name=call.get("tool", "?"),
                    tool_args=call.get("args", {}),
                    output_chars=call.get("output_chars", 0),
                    duration_ms=call.get("duration_ms"),
                    error=call.get("error"),
                )
            )


def log_failure(request_id: str, error: str, latency_ms: int, model: str | None = None) -> None:
    with session_scope() as s:
        row = s.get(ForecastRequestLog, request_id)
        if row is None:
            return
        row.status = "failed"
        row.error = error[:20000]
        row.latency_ms = latency_ms
        row.llm_model = model
        row.completed_at = _now()


def get_request(request_id: str) -> dict[str, Any] | None:
    with session_scope() as s:
        row = s.get(ForecastRequestLog, request_id)
        return _to_dict(row, include_response=True) if row else None


def list_requests(limit: int = 20) -> list[dict[str, Any]]:
    with session_scope() as s:
        rows = s.scalars(
            select(ForecastRequestLog).order_by(ForecastRequestLog.created_at.desc()).limit(limit)
        ).all()
        return [_to_dict(r, include_response=False) for r in rows]


def _to_dict(row: ForecastRequestLog, include_response: bool) -> dict[str, Any]:
    out: dict[str, Any] = {
        "request_id": row.id,
        "created_at": row.created_at.isoformat() if row.created_at else "",
        "status": row.status,
        "task": row.task,
        "model": row.llm_model,
        "latency_ms": row.latency_ms,
        "error": row.error,
    }
    if include_response:
        out["response"] = row.response_json
        out["tool_calls"] = [
            {"seq": t.seq, "tool": t.tool_name, "args": t.tool_args, "output_chars": t.output_chars,
             "duration_ms": t.duration_ms, "error": t.error}
            for t in row.tool_calls
        ]
    return out
