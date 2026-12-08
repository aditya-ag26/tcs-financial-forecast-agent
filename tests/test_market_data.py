import json

import httpx

from app.market.yahoo import fetch_snapshot, parse_chart
from app.tools.market_data import build_market_tool


def _payload(closes):
    return {
        "chart": {
            "result": [{
                "meta": {"currency": "INR", "regularMarketPrice": closes[-1], "previousClose": closes[-2],
                         "regularMarketTime": 1765180800},
                "indicators": {"quote": [{"close": closes}]},
            }]
        }
    }


def test_parse_chart_computes_returns_and_range():
    closes = [100.0] * 60 + [110.0] * 10 + [121.0]
    snap = parse_chart("TCS.NS", _payload(closes))
    assert snap.price == 121.0
    assert snap.day_change_pct == 10.0
    assert snap.return_1m_pct == 21.0
    assert snap.return_3m_pct == 21.0
    assert snap.fifty_two_week_high == 121.0 and snap.fifty_two_week_low == 100.0
    assert snap.as_of.startswith("2025-12-08")


def test_fetch_snapshot_degrades_gracefully(monkeypatch):
    def boom(*a, **k):
        raise httpx.ConnectError("no network")

    monkeypatch.setattr(httpx.Client, "get", boom)
    snap = fetch_snapshot("TCS.NS")
    assert snap.available is False and "no network" in snap.error


def test_market_tool_reports_to_sink(monkeypatch):
    seen = []
    monkeypatch.setattr("app.tools.market_data.fetch_snapshot",
                        lambda s: parse_chart(s, _payload([100.0, 102.0])))
    tool = build_market_tool("TCS.NS", sink=seen.append)
    out = json.loads(tool.invoke({}))
    assert out["price"] == 102.0 and seen[0].symbol == "TCS.NS"
