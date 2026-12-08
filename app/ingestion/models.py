"""Document descriptors shared by the ingestion pipeline."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from app.core.periods import Period

DocType = Literal["results", "transcript", "factsheet"]


class DocumentRef(BaseModel):
    doc_type: DocType
    period: str  # quarter-end key, e.g. "2026-09"
    url: str | None = None
    local_path: str | None = None
    text_path: str | None = None
    status: Literal["listed", "downloaded", "parsed", "failed", "skipped"] = "listed"
    pages: int | None = None
    sha256: str | None = None
    note: str | None = None

    @property
    def key(self) -> str:
        return f"{self.doc_type}_{self.period}"

    @property
    def period_obj(self) -> Period:
        return Period.from_key(self.period)

    @property
    def label(self) -> str:
        return self.period_obj.label
