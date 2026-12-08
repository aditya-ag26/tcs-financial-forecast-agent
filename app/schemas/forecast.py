"""The structured forecast: the agent's final output and the API envelope."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.financial import QuarterMetrics, TrendPoint
from app.schemas.market import MarketSnapshot
from app.schemas.qualitative import SentimentLabel

Direction = Literal["improving", "stable", "deteriorating", "mixed"]
Level = Literal["low", "medium", "high"]


# ---------------------------------------------------------------------------
# Part produced by the LLM (response_format of the agent)
# ---------------------------------------------------------------------------
class FinancialTrend(BaseModel):
    metric: str = Field(..., description="e.g. revenue_growth, operating_margin, net_profit, deal_wins")
    direction: Direction
    latest_value: float | None = Field(None, description="Latest value copied from the extractor output")
    unit: str | None = Field(None, description="e.g. INR crore, %, USD bn")
    commentary: str = Field(..., description="What the numbers show across the quarters, 1-3 sentences")


class Citation(BaseModel):
    quarter: str | None = None
    source: str = Field(..., description="'financials' or a transcript chunk id")


class RiskOrOpportunity(BaseModel):
    description: str
    impact: Level
    citations: list[Citation] = Field(default_factory=list)


class ManagementOutlook(BaseModel):
    summary: str
    sentiment: SentimentLabel
    sentiment_score: float = Field(..., ge=-1, le=1)
    key_forward_looking_statements: list[str] = Field(default_factory=list)
    recurring_themes: list[str] = Field(default_factory=list)


class QualitativeForecast(BaseModel):
    horizon: str = Field(..., description="The upcoming quarter, e.g. Q3 FY27")
    summary: str = Field(..., description="3-5 sentence reasoned outlook for the upcoming quarter")
    revenue_outlook: str
    margin_outlook: str
    expected_revenue_direction: Direction
    expected_margin_direction: Direction
    confidence: Level
    key_assumptions: list[str] = Field(default_factory=list)
    watch_items: list[str] = Field(default_factory=list, description="Signals that would change the view")


class ForecastLLMOutput(BaseModel):
    """Schema the agent must return. Validated by LangChain + Pydantic."""

    financial_trends: list[FinancialTrend]
    management_outlook: ManagementOutlook
    risks: list[RiskOrOpportunity]
    opportunities: list[RiskOrOpportunity]
    forecast: QualitativeForecast
    analyst_notes: str | None = Field(None, description="Caveats about data gaps or conflicting signals")


# ---------------------------------------------------------------------------
# Server-assembled report (LLM output + deterministic data)
# ---------------------------------------------------------------------------
class DataSource(BaseModel):
    doc_type: str
    period: str
    label: str
    url: str | None = None
    local_path: str | None = None


class ForecastReport(ForecastLLMOutput):
    company: str
    ticker: str
    generated_at: datetime
    quarters_analyzed: list[str]
    financial_snapshot: list[QuarterMetrics] = Field(
        default_factory=list, description="Deterministically extracted metrics (not LLM-generated)"
    )
    computed_trends: list[TrendPoint] = Field(default_factory=list)
    market_context: MarketSnapshot | None = None
    data_sources: list[DataSource] = Field(default_factory=list)
    guardrail_events: list[str] = Field(default_factory=list)
