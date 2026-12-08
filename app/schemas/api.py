"""Request/response envelopes for the HTTP API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.forecast import ForecastReport

DEFAULT_TASK = (
    "Analyze the financial reports and transcripts for the last three quarters and provide a "
    "qualitative forecast for the upcoming quarter. Your forecast must identify key financial "
    "trends (e.g., revenue growth, margin pressure), summarize management's stated outlook, and "
    "highlight any significant risks or opportunities mentioned."
)


class ForecastRequest(BaseModel):
    task: str = Field(default=DEFAULT_TASK, min_length=10, max_length=4000)
    quarters: int = Field(default=3, ge=1, le=4, description="How many recent quarters to analyse")
    include_market_data: bool = True
    refresh_documents: bool = Field(default=False, description="Re-download documents before running")


class ToolCallTrace(BaseModel):
    tool: str
    args: dict[str, Any] = Field(default_factory=dict)
    output_chars: int = 0
    duration_ms: int | None = None
    error: str | None = None


class RunMetadata(BaseModel):
    model: str
    latency_ms: int
    attempts: int
    tool_calls: list[ToolCallTrace] = Field(default_factory=list)
    guardrail_events: list[str] = Field(default_factory=list)


class ForecastResponse(BaseModel):
    request_id: str
    status: Literal["success", "failed"]
    report: ForecastReport | None = None
    metadata: RunMetadata | None = None
    error: str | None = None


class RequestLogOut(BaseModel):
    request_id: str
    created_at: str
    status: str
    task: str
    model: str | None
    latency_ms: int | None
    error: str | None
    response: dict[str, Any] | None = None


class DocumentOut(BaseModel):
    key: str
    doc_type: str
    period_label: str
    url: str | None
    local_path: str | None
    status: str
    pages: int | None = None
    note: str | None = None
