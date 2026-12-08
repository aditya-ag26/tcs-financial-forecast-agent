from __future__ import annotations

from pydantic import BaseModel


class MarketSnapshot(BaseModel):
    symbol: str
    currency: str | None = None
    price: float | None = None
    previous_close: float | None = None
    day_change_pct: float | None = None
    fifty_two_week_high: float | None = None
    fifty_two_week_low: float | None = None
    return_1m_pct: float | None = None
    return_3m_pct: float | None = None
    as_of: str | None = None
    source: str = "Yahoo Finance chart API"
    available: bool = True
    error: str | None = None
