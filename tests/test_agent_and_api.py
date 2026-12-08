"""Agent orchestration, guardrails and the HTTP API, run end to end with a scripted model."""

from __future__ import annotations

import copy
import time

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from app.agent import guardrails
from app.agent.forecast_agent import ForecastAgent
from app.core.periods import Period
from app.db import repository
from app.extraction.service import FinancialDataService
from app.ingestion.corpus import DocumentCorpus
from app.rag.embeddings import HashingEmbeddings
from app.rag.vector_index import TranscriptIndex
from app.schemas.api import ForecastRequest
from app.schemas.forecast import ForecastLLMOutput
from tests.fakes import ScriptedChatModel
from tests.fixtures.samples import FACTSHEET_Q2, STATEMENT_Q2, TRANSCRIPT_Q1, TRANSCRIPT_Q2

Q1, Q2 = Period(2026, 6), Period(2026, 9)

LLM_OUTPUT = {
    "financial_trends": [
        {"metric": "revenue", "direction": "improving", "latest_value": 99999, "unit": "INR crore",
         "commentary": "Revenue grew 1.5% QoQ."},
        {"metric": "operating_margin", "direction": "improving", "latest_value": 24.1, "unit": "%",
         "commentary": "Margin up 30 bps."},
    ],
    "management_outlook": {"summary": "Cautiously optimistic on H2 recovery.", "sentiment": "cautiously_optimistic",
                           "sentiment_score": 0.3, "key_forward_looking_statements": ["Growth to improve in H2"],
                           "recurring_themes": ["AI demand", "Macro caution"]},
    "risks": [{"description": "Currency volatility", "impact": "medium",
               "citations": [{"quarter": "Q2 FY27", "source": "2026-09#002"},
                             {"quarter": "Q2 FY27", "source": "2026-09#999"}]}],
    "opportunities": [{"description": "AI-led deals", "impact": "high",
                       "citations": [{"source": "financials"}]}],
    "forecast": {"horizon": "Q4 FY27", "summary": "Modest growth with stable margins.",
                 "revenue_outlook": "Low single digit QoQ growth.", "margin_outlook": "Stable around 24%.",
                 "expected_revenue_direction": "improving", "expected_margin_direction": "stable",
                 "confidence": "medium", "key_assumptions": ["BFSI recovers"], "watch_items": ["Tariffs"]},
    "analyst_notes": None,
}

FINDINGS = {
    "themes": [], "forward_looking_statements": [], "risks": [], "opportunities": [],
    "sentiment": {"label": "cautiously_optimistic", "score": 0.2, "rationale": "ok"},
}


def _call(name, args, i):
    return AIMessage("", tool_calls=[{"name": name, "args": args, "id": f"c{i}"}])


def good_script():
    return [
        _call("financial_data_extractor", {"quarters": 2}, 1),
        _call("qualitative_analysis", {"query": "demand outlook"}, 2),
        _call("qualitative_analysis", {"query": "margin headwinds"}, 3),
        _call("ForecastLLMOutput", copy.deepcopy(LLM_OUTPUT), 4),
    ]


@pytest.fixture
def corpus():
    c = DocumentCorpus()
    c.add_local_text("results", Q2, STATEMENT_Q2, url="https://bse/q2.pdf")
    c.add_local_text("factsheet", Q2, FACTSHEET_Q2)
    c.add_local_text("transcript", Q2, TRANSCRIPT_Q2)
    c.add_local_text("transcript", Q1, TRANSCRIPT_Q1)
    return c


def make_agent(corpus, script):
    model = ScriptedChatModel(script=script, structured={"_LLMFindings": FINDINGS})
    index = TranscriptIndex(corpus, HashingEmbeddings())
    return ForecastAgent(corpus, FinancialDataService(corpus, llm_factory=None), index, lambda: model), model


def test_agent_happy_path_grounds_output(corpus):
    agent, _ = make_agent(corpus, good_script())
    events = []
    run = agent.run(ForecastRequest(quarters=2, include_market_data=False), on_event=events.append)
    r = run.report
    assert run.attempts == 1
    assert run.tracer.names() == ["financial_data_extractor", "qualitative_analysis", "qualitative_analysis"]
    # hallucinated revenue replaced with the extracted figure
    assert r.financial_trends[0].latest_value == 66000
    assert any("corrected revenue" in e for e in r.guardrail_events)
    # unknown citation removed, financials citation kept
    assert [c.source for c in r.risks[0].citations] == ["2026-09#002"]
    assert r.opportunities[0].citations[0].source == "financials"
    # horizon fixed to quarter after latest data; one quarter of financials caps confidence
    assert r.forecast.horizon == "Q3 FY27"
    assert r.forecast.confidence == "low"
    assert r.financial_snapshot[0].revenue_cr == 66000
    assert {s.doc_type for s in r.data_sources} == {"results", "factsheet", "transcript"}
    assert {"tool_start", "tool_end", "stage"} <= {e["type"] for e in events}


def test_agent_retries_when_tools_are_skipped(corpus):
    lazy = [_call("ForecastLLMOutput", copy.deepcopy(LLM_OUTPUT), 0)]
    agent, model = make_agent(corpus, lazy + good_script())
    run = agent.run(ForecastRequest(quarters=2, include_market_data=False))
    assert run.attempts == 2
    assert model.calls == 5
    assert "qualitative_analysis" in run.tracer.names()


def test_agent_refuses_without_documents():
    from app.agent.forecast_agent import InsufficientDataError

    agent, _ = make_agent(DocumentCorpus(), good_script())
    agent.corpus.sync = lambda **k: []  # pretend the network is down
    with pytest.raises(InsufficientDataError):
        agent.run(ForecastRequest())


def test_guardrail_coverage_rules():
    assert guardrails.coverage_problems(["financial_data_extractor", "qualitative_analysis",
                                         "qualitative_analysis"]) == []
    assert len(guardrails.coverage_problems(["qualitative_analysis"])) == 2


def test_llm_output_schema_rejects_bad_enum():
    bad = copy.deepcopy(LLM_OUTPUT)
    bad["forecast"]["confidence"] = "very high"
    with pytest.raises(Exception):
        ForecastLLMOutput.model_validate(bad)


# ----------------------------------------------------------------------------- API
@pytest.fixture
def client(corpus, monkeypatch):
    import app.api.routes_forecast as routes
    from app.main import create_app

    monkeypatch.setattr(routes, "_agent_factory", lambda: make_agent(corpus, good_script())[0])
    return TestClient(create_app())


def test_api_happy_path_logs_request_and_output(client):
    resp = client.post("/api/v1/forecast", json={"quarters": 2, "include_market_data": False})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "success"
    assert body["report"]["forecast"]["horizon"] == "Q3 FY27"
    assert len(body["metadata"]["tool_calls"]) == 3

    row = repository.get_request(body["request_id"])
    assert row["status"] == "success"
    assert row["response"]["report"]["company"] == "Tata Consultancy Services"
    assert [t["tool"] for t in row["tool_calls"]][0] == "financial_data_extractor"


def test_api_unhappy_path_no_documents_is_422_and_logged(monkeypatch):
    import app.api.routes_forecast as routes
    from app.main import create_app

    empty = DocumentCorpus()
    empty.sync = lambda **k: []
    monkeypatch.setattr(routes, "_agent_factory", lambda: make_agent(empty, good_script())[0])
    resp = TestClient(create_app()).post("/api/v1/forecast", json={})
    assert resp.status_code == 422
    body = resp.json()
    assert body["status"] == "failed" and "InsufficientDataError" in body["error"]
    assert repository.get_request(body["request_id"])["status"] == "failed"


def test_api_validation_error_for_bad_payload(client):
    assert client.post("/api/v1/forecast", json={"quarters": 9}).status_code == 422
    assert client.post("/api/v1/forecast", json={"task": "short"}).status_code == 422


def test_api_background_job_reports_progress(client):
    job = client.post("/api/v1/forecast/jobs", json={"quarters": 2, "include_market_data": False}).json()
    for _ in range(100):
        state = client.get(f"/api/v1/forecast/jobs/{job['request_id']}").json()
        if state["status"] != "running":
            break
        time.sleep(0.05)
    assert state["status"] == "success"
    assert any(e["type"] == "tool_end" for e in state["events"])
    assert client.get("/api/v1/forecast/jobs/nope").status_code == 404
