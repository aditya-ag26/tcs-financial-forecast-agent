from pathlib import Path

import pytest
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from app.core.config import get_settings
from app.core.periods import Period
from app.ingestion.corpus import DocumentCorpus
from app.ingestion.http import DownloadError
from app.ingestion.pdf_text import extract_pages
from app.ingestion.screener import parse_screener_page
from tests.fixtures.samples import SCREENER_HTML, TRANSCRIPT_Q1, TRANSCRIPT_Q2


def _write_pdf(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path), pagesize=A4)
    y = 800
    for line in text.splitlines():
        c.drawString(40, y, line[:110])
        y -= 14
        if y < 40:
            c.showPage()
            y = 800
    c.save()
    return path


def test_screener_parsing_finds_results_transcripts_factsheets():
    refs = parse_screener_page(SCREENER_HTML, "https://www.screener.in/company/TCS/consolidated/")
    keys = {r.key for r in refs}
    assert {"results_2026-03", "results_2026-06", "results_2026-09"} <= keys
    assert {"transcript_2026-09", "transcript_2026-06", "factsheet_2026-09"} <= keys
    results = next(r for r in refs if r.key == "results_2026-09")
    assert results.url == "https://www.screener.in/company/source/quarter/3365/9/2026/"


def test_duplicate_concall_entry_keeps_first():
    refs = parse_screener_page(SCREENER_HTML, "https://www.screener.in/")
    q1 = [r for r in refs if r.key == "transcript_2026-06"]
    assert len(q1) == 1 and q1[0].url.endswith("q1.pdf")


def test_pdf_text_extraction(tmp_path):
    pdf = _write_pdf(tmp_path / "t.pdf", TRANSCRIPT_Q2)
    pages = extract_pages(pdf)
    assert "Earnings Conference Call" in pages[0]


def test_sync_uses_manual_files_when_screener_unreachable(monkeypatch):
    settings = get_settings()
    _write_pdf(settings.manual_dir / "transcript_2026-09.pdf", TRANSCRIPT_Q2)
    _write_pdf(settings.manual_dir / "transcript_2026-06.pdf", TRANSCRIPT_Q1)

    def boom(*a, **k):
        raise DownloadError("offline")

    monkeypatch.setattr("app.ingestion.corpus.fetch_text", boom)
    corpus = DocumentCorpus()
    docs = corpus.sync(quarters=3)
    parsed = {d.key for d in docs if d.status == "parsed"}
    assert parsed == {"transcript_2026-09", "transcript_2026-06"}
    assert corpus.available_periods("transcript") == [Period(2026, 9), Period(2026, 6)]
    assert settings.manifest_path.exists()


def test_sync_skips_transcript_whose_text_is_for_another_quarter(monkeypatch):
    settings = get_settings()
    stale = TRANSCRIPT_Q1.replace("Q1 FY27", "Q1 FY26")
    _write_pdf(settings.manual_dir / "transcript_2026-06.pdf", stale)
    monkeypatch.setattr("app.ingestion.corpus.fetch_text", lambda *a, **k: (_ for _ in ()).throw(DownloadError("x")))
    docs = DocumentCorpus().sync(quarters=3)
    assert docs[0].status == "skipped"
    assert "does not match" in docs[0].note


def test_failed_download_is_recorded_not_raised(monkeypatch):
    monkeypatch.setattr("app.ingestion.corpus.fetch_text", lambda *a, **k: SCREENER_HTML)

    def fail(url, dest, timeout):
        raise DownloadError("HTTP 403")

    monkeypatch.setattr("app.ingestion.corpus.download_pdf", fail)
    docs = DocumentCorpus().sync(quarters=1)
    assert docs and all(d.status == "failed" for d in docs)
    assert "403" in docs[0].note


@pytest.mark.parametrize("name", ["random.pdf", "results_26-09.pdf"])
def test_manual_files_with_bad_names_are_ignored(name):
    settings = get_settings()
    _write_pdf(settings.manual_dir / name, TRANSCRIPT_Q2)
    assert DocumentCorpus()._manual_documents() == []
