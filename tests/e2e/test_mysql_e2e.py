"""End-to-end check against a real MySQL 8.0 server.

Everything real except the external LLM: PDFs are written to disk and parsed by
pdfplumber, transcripts are chunked and embedded, the agent loop runs through
LangChain, and every request is written to MySQL and read back.

Skipped unless E2E_MYSQL_URL is set, e.g.

    E2E_MYSQL_URL="mysql+pymysql://tcs_agent:tcs_agent_pw@127.0.0.1:3306/tcs_forecast" pytest tests/e2e -v
"""

from __future__ import annotations

import copy
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from tests.fakes import ScriptedChatModel
from tests.fixtures.samples import (
    FACTSHEET_Q1, FACTSHEET_Q2, STATEMENT_Q1, STATEMENT_Q2, TRANSCRIPT_Q1, TRANSCRIPT_Q2,
)
from tests.test_agent_and_api import FINDINGS, LLM_OUTPUT, _call
from tests.test_ingestion import _write_pdf

MYSQL_URL = os.getenv("E2E_MYSQL_URL")
pytestmark = pytest.mark.skipif(not MYSQL_URL, reason="E2E_MYSQL_URL not set")


@pytest.fixture
def mysql_app(monkeypatch, tmp_path):
    from app.core.config import get_settings
    from app.db.database import init_db, reset_engine
    from app.services import container as container_mod

    monkeypatch.setenv("DATABASE_URL", MYSQL_URL)
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("EMBEDDING_MODEL", "hashing")
    get_settings.cache_clear()
    reset_engine()
    init_db()

    manual = get_settings().manual_dir
    for name, body in {
        "results_2026-09": STATEMENT_Q2, "factsheet_2026-09": FACTSHEET_Q2, "transcript_2026-09": TRANSCRIPT_Q2,
        "results_2026-06": STATEMENT_Q1, "factsheet_2026-06": FACTSHEET_Q1, "transcript_2026-06": TRANSCRIPT_Q1,
    }.items():
        _write_pdf(manual / f"{name}.pdf", body)

    # screener.in is unreachable in CI: force the manual-file path
    monkeypatch.setattr("app.ingestion.corpus.fetch_text", lambda *a, **k: (_ for _ in ()).throw(OSError("offline")))

    script = [
        _call("financial_data_extractor", {"quarters": 2}, 1),
        _call("qualitative_analysis", {"query": "demand environment and revenue outlook"}, 2),
        _call("qualitative_analysis", {"query": "margin levers and headwinds"}, 3),
        _call("qualitative_analysis", {"query": "risks and uncertainties"}, 4),
        _call("ForecastLLMOutput", copy.deepcopy(LLM_OUTPUT), 5),
    ]
    model = ScriptedChatModel(script=script, structured={"_LLMFindings": FINDINGS})
    monkeypatch.setattr("app.services.container.get_chat_model", lambda: model)
    container_mod.get_container.cache_clear()

    from app.main import create_app

    with TestClient(create_app()) as client:
        yield client
    container_mod.get_container.cache_clear()
    reset_engine()
    get_settings.cache_clear()


def test_full_pipeline_against_mysql(mysql_app):
    client = mysql_app
    assert client.get("/health").json()["database"]["ok"] is True

    docs = client.post("/api/v1/documents/sync?quarters=2").json()
    assert sorted(d["key"] for d in docs if d["status"] == "parsed") == [
        "factsheet_2026-06", "factsheet_2026-09", "results_2026-06", "results_2026-09",
        "transcript_2026-06", "transcript_2026-09",
    ]

    fin = client.get("/api/v1/documents/financials?quarters=2").json()
    assert [q["revenue_cr"] for q in fin["quarters"]] == [65000, 66000]
    assert fin["trends"][-1]["revenue_qoq_pct"] == pytest.approx(1.54, abs=0.01)
    assert "matches" in fin["validation"][0]

    resp = client.post("/api/v1/forecast", json={"quarters": 2, "include_market_data": False})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    report = body["report"]
    assert report["quarters_analyzed"] == ["Q1 FY27", "Q2 FY27"]
    assert report["forecast"]["horizon"] == "Q3 FY27"
    assert report["financial_trends"][0]["latest_value"] == 66000  # grounded
    assert len(body["metadata"]["tool_calls"]) == 4

    # Read the log straight from MySQL
    from app.db.database import get_engine

    with get_engine().connect() as conn:
        row = conn.execute(
            text("SELECT status, JSON_EXTRACT(response_json, '$.report.forecast.horizon') AS h, "
                 "(SELECT COUNT(*) FROM tool_calls t WHERE t.request_id = r.id) AS n "
                 "FROM forecast_requests r WHERE id = :id"),
            {"id": body["request_id"]},
        ).one()
    assert row.status == "success"
    assert row.h.strip('"') == "Q3 FY27"
    assert row.n == 4

    history = client.get("/api/v1/requests").json()
    assert history[0]["request_id"] == body["request_id"]
