"""Wrap tools so every call is timed, recorded and reported to a progress listener."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from langchain_core.tools import StructuredTool

logger = logging.getLogger(__name__)


@dataclass
class ToolRecord:
    tool: str
    args: dict[str, Any]
    output: str = ""
    duration_ms: int = 0
    error: str | None = None

    def as_trace(self) -> dict[str, Any]:
        return {"tool": self.tool, "args": self.args, "output_chars": len(self.output),
                "duration_ms": self.duration_ms, "error": self.error}


@dataclass
class ToolTracer:
    on_event: Callable[[dict[str, Any]], None] | None = None
    records: list[ToolRecord] = field(default_factory=list)

    def names(self) -> list[str]:
        return [r.tool for r in self.records]

    def outputs(self, tool: str) -> list[dict]:
        out = []
        for r in self.records:
            if r.tool == tool and not r.error:
                try:
                    out.append(json.loads(r.output))
                except json.JSONDecodeError:
                    pass
        return out

    def _emit(self, event: dict[str, Any]) -> None:
        if self.on_event:
            try:
                self.on_event(event)
            except Exception:  # a broken listener must never break the agent
                logger.exception("progress listener failed")

    def wrap(self, tool: StructuredTool) -> StructuredTool:
        inner = tool.func

        def traced(**kwargs):
            record = ToolRecord(tool=tool.name, args=kwargs)
            self._emit({"type": "tool_start", "tool": tool.name, "args": kwargs})
            start = time.perf_counter()
            try:
                record.output = inner(**kwargs)
            except Exception as exc:
                logger.exception("Tool %s failed", tool.name)
                record.error = f"{type(exc).__name__}: {exc}"
                record.output = json.dumps({"error": record.error})
            record.duration_ms = int((time.perf_counter() - start) * 1000)
            self.records.append(record)
            self._emit({"type": "tool_end", "tool": tool.name, "args": kwargs,
                        "duration_ms": record.duration_ms, "error": record.error,
                        "output_chars": len(record.output)})
            return record.output

        return StructuredTool.from_function(
            func=traced, name=tool.name, description=tool.description, args_schema=tool.args_schema
        )
