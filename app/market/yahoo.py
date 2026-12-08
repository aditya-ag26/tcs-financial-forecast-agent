"""Live share price from Yahoo Finance's public chart endpoint (no key required)."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

import httpx

from app.ingestion.http import BROWSER_HEADERS
from app.schemas.market import MarketSnapshot

logger = logging.getLogger(__name__)
CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"


def _ret(closes: list[float], days: int) -> float | None:
    if len(closes) <= days:
        return None
    old, new = closes[-days - 1], closes[-1]
    return round(100 * (new - old) / old, 2) if old else None


def parse_chart(symbol: str, payload: dict) -> MarketSnapshot:
    result = payload["chart"]["result"][0]
    meta = result["meta"]
    closes = [c for c in result["indicators"]["quote"][0].get("close", []) if c is not None]
    price = meta.get("regularMarketPrice") or (closes[-1] if closes else None)
    prev = meta.get("previousClose") or meta.get("chartPreviousClose")
    ts = meta.get("regularMarketTime")
    return MarketSnapshot(
        symbol=symbol,
        currency=meta.get("currency"),
        price=price,
        previous_close=prev,
        day_change_pct=round(100 * (price - prev) / prev, 2) if price and prev else None,
        fifty_two_week_high=meta.get("fiftyTwoWeekHigh") or (max(closes) if closes else None),
        fifty_two_week_low=meta.get("fiftyTwoWeekLow") or (min(closes) if closes else None),
        return_1m_pct=_ret(closes, 21),
        return_3m_pct=_ret(closes, 63),
        as_of=datetime.fromtimestamp(ts, tz=timezone.utc).isoformat() if ts else None,
    )


def fetch_snapshot(symbol: str, timeout: float = 15) -> MarketSnapshot:
    try:
        with httpx.Client(timeout=timeout, headers=BROWSER_HEADERS) as client:
            resp = client.get(CHART_URL.format(symbol=symbol), params={"range": "1y", "interval": "1d"})
            resp.raise_for_status()
            return parse_chart(symbol, resp.json())
    except Exception as exc:
        logger.warning("Market data unavailable for %s: %s", symbol, exc)
        return MarketSnapshot(symbol=symbol, available=False, error=str(exc)[:200])
