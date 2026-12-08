"""Document corpus endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Query

from app.schemas.api import DocumentOut
from app.services.container import get_container

router = APIRouter(prefix="/api/v1/documents", tags=["documents"])


def _out(d) -> DocumentOut:
    return DocumentOut(key=d.key, doc_type=d.doc_type, period_label=d.label, url=d.url,
                       local_path=d.local_path, status=d.status, pages=d.pages, note=d.note)


@router.get("", response_model=list[DocumentOut])
def list_documents() -> list[DocumentOut]:
    return [_out(d) for d in get_container().corpus.documents()]


@router.post("/sync", response_model=list[DocumentOut])
def sync_documents(quarters: int = Query(3, ge=1, le=4), refresh: bool = False) -> list[DocumentOut]:
    """Discover, download and parse the latest filings, fact sheets and transcripts."""
    return [_out(d) for d in get_container().corpus.sync(quarters=quarters, refresh=refresh)]


@router.get("/financials")
def financials(quarters: int = Query(3, ge=1, le=4)) -> dict:
    """Run only the FinancialDataExtractorTool, which is handy for checking extraction quality."""
    return get_container().financial_service.get_financials(quarters).model_dump()
