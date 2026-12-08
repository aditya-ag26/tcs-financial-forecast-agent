"""Schemas for quarterly financial metrics (FinancialDataExtractorTool)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ExtractedFigures(BaseModel):
    """Raw figures pulled from one quarterly results filing (₹ crore unless noted).

    Also used as the structured-output schema for the LLM extraction pass,
    so every field is optional and described.
    """

    revenue: float | None = Field(None, description="Revenue from operations, current quarter, INR crore")
    other_income: float | None = Field(None, description="Other income, current quarter, INR crore")
    total_expenses: float | None = Field(None, description="Total expenses, current quarter, INR crore")
    employee_cost: float | None = Field(None, description="Employee benefit expenses, INR crore")
    finance_costs: float | None = Field(None, description="Finance costs, INR crore")
    depreciation: float | None = Field(None, description="Depreciation and amortisation expense, INR crore")
    profit_before_tax: float | None = Field(None, description="Profit before tax, INR crore")
    tax_expense: float | None = Field(None, description="Total tax expense, INR crore")
    net_profit: float | None = Field(None, description="Profit for the period (consolidated), INR crore")
    eps: float | None = Field(None, description="Basic EPS in INR for the quarter")
    operating_margin_pct: float | None = Field(None, description="Operating (EBIT) margin %, if stated")
    net_margin_pct: float | None = Field(None, description="Net margin %, if stated")
    revenue_usd_mn: float | None = Field(None, description="Revenue in USD million, if stated")
    cc_growth_yoy_pct: float | None = Field(None, description="Constant-currency YoY revenue growth %, if stated")
    headcount: int | None = Field(None, description="Total employee headcount at quarter end")
    attrition_pct: float | None = Field(None, description="LTM voluntary attrition % (IT services)")
    tcv_usd_bn: float | None = Field(None, description="Total contract value of deals won, USD billion")


class QuarterMetrics(BaseModel):
    """Reconciled, validated metrics for a single fiscal quarter."""

    period: str = Field(..., description="Quarter-end key, e.g. 2026-09")
    label: str = Field(..., description="Fiscal label, e.g. Q2 FY27")
    revenue_cr: float | None = None
    net_profit_cr: float | None = None
    operating_profit_cr: float | None = None
    operating_margin_pct: float | None = None
    net_margin_pct: float | None = None
    eps: float | None = None
    employee_cost_pct: float | None = None
    revenue_usd_mn: float | None = None
    cc_growth_yoy_pct: float | None = None
    headcount: int | None = None
    attrition_pct: float | None = None
    tcv_usd_bn: float | None = None
    # Comparative columns printed in the same filing (used for cross-checks / YoY)
    prior_quarter_revenue_cr: float | None = None
    year_ago_revenue_cr: float | None = None
    year_ago_net_profit_cr: float | None = None
    sources: list[str] = Field(default_factory=list, description="Documents the numbers came from")
    extraction_method: dict[str, str] = Field(
        default_factory=dict, description="Per-field method: regex | llm | computed | regex+llm"
    )
    warnings: list[str] = Field(default_factory=list)


class TrendPoint(BaseModel):
    period: str
    label: str
    revenue_qoq_pct: float | None = None
    revenue_yoy_pct: float | None = None
    net_profit_qoq_pct: float | None = None
    net_profit_yoy_pct: float | None = None
    operating_margin_change_bps: float | None = None
    net_margin_change_bps: float | None = None


class FinancialDataResult(BaseModel):
    """What the FinancialDataExtractorTool returns to the agent."""

    company: str
    currency_unit: str = "INR crore"
    quarters: list[QuarterMetrics]
    trends: list[TrendPoint]
    validation: list[str] = Field(default_factory=list, description="Cross-document checks and their outcome")
