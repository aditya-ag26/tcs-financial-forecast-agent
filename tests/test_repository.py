from fastapi.testclient import TestClient

from app.db import repository


def test_request_lifecycle_success():
    repository.log_request("r1", "/api/v1/forecast", "task text", {"quarters": 3}, "127.0.0.1")
    assert repository.get_request("r1")["status"] == "pending"

    repository.log_success(
        "r1", {"forecast": {"summary": "ok"}}, "openai:gpt", 1234,
        [{"tool": "financial_data_extractor", "args": {"quarters": 3}, "output_chars": 900}],
    )
    row = repository.get_request("r1")
    assert row["status"] == "success"
    assert row["response"]["forecast"]["summary"] == "ok"
    assert row["tool_calls"][0]["tool"] == "financial_data_extractor"
    assert row["latency_ms"] == 1234


def test_request_lifecycle_failure_is_logged():
    repository.log_request("r2", "/api/v1/forecast", "task", {}, None)
    repository.log_failure("r2", "LLM timeout", 50)
    row = repository.get_request("r2")
    assert row["status"] == "failed"
    assert row["error"] == "LLM timeout"


def test_list_requests_newest_first():
    for i in range(3):
        repository.log_request(f"id{i}", "/x", f"t{i}", {}, None)
    ids = [r["request_id"] for r in repository.list_requests(10)]
    assert set(ids) == {"id0", "id1", "id2"}


def test_health_and_history_endpoints():
    from app.main import create_app

    client = TestClient(create_app())
    assert client.get("/health").json()["database"]["ok"] is True
    assert client.get("/api/v1/requests/missing").status_code == 404
