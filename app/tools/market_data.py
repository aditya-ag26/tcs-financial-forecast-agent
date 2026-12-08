"""MarketDataTool (optional bonus): live TCS share price as extra context."""

from __future__ import annotations

from collections.abc import Callable

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from app.market.yahoo import fetch_snapshot
from app.schemas.market import MarketSnapshot

DESCRIPTION = (
    "Fetches the live TCS share price (NSE) with 1-month and 3-month returns and the 52-week range. "
    "Use it as market context, e.g. how the market has priced recent results. It is not evidence about "
    "business fundamentals."
)


class MarketToolInput(BaseModel):
    symbol: str = Field("TCS.NS", description="Yahoo Finance symbol")


def build_market_tool(default_symbol: str, sink: Callable[[MarketSnapshot], None] | None = None) -> StructuredTool:
    def run(symbol: str = default_symbol) -> str:
        snap = fetch_snapshot(symbol or default_symbol)
        if sink:
            sink(snap)
        return snap.model_dump_json(exclude_none=True)

    return StructuredTool.from_function(
        func=run, name="market_data", description=DESCRIPTION, args_schema=MarketToolInput
    )
