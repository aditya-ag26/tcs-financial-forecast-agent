"""Post-hoc checks on the agent's output against what the tools actually returned."""

from __future__ import annotations

from app.schemas.financial import FinancialDataResult
from app.schemas.forecast import ForecastLLMOutput

MIN_QUALITATIVE_CALLS = 2

# Which extractor field backs each metric name the LLM may use
METRIC_FIELDS = {
    "revenue": "revenue_cr",
    "revenue_growth": "revenue_cr",
    "net_profit": "net_profit_cr",
    "operating_margin": "operating_margin_pct",
    "net_margin": "net_margin_pct",
    "eps": "eps",
    "headcount": "headcount",
    "attrition": "attrition_pct",
    "deal_wins": "tcv_usd_bn",
    "tcv": "tcv_usd_bn",
    "constant_currency_growth": "cc_growth_yoy_pct",
}


def coverage_problems(tool_names: list[str]) -> list[str]:
    problems = []
    if "financial_data_extractor" not in tool_names:
        problems.append("financial_data_extractor was never called")
    n_qual = tool_names.count("qualitative_analysis")
    if n_qual < MIN_QUALITATIVE_CALLS:
        problems.append(f"qualitative_analysis was called {n_qual} time(s), at least {MIN_QUALITATIVE_CALLS} required")
    return problems


def _field_for(metric: str) -> str | None:
    key = metric.lower().strip().replace(" ", "_").replace("-", "_")
    if key in METRIC_FIELDS:
        return METRIC_FIELDS[key]
    for name, field in METRIC_FIELDS.items():
        if name in key:
            return field
    return None


def ground_numbers(output: ForecastLLMOutput, financials: FinancialDataResult | None) -> list[str]:
    """Overwrite `latest_value` with the extractor's value when they disagree (>1%)."""
    events: list[str] = []
    if not financials or not financials.quarters:
        return events
    latest = financials.quarters[-1]
    for trend in output.financial_trends:
        field = _field_for(trend.metric)
        if field is None or trend.latest_value is None:
            continue
        if "growth" in trend.metric.lower() and field == "revenue_cr":
            continue  # growth % is a different unit from revenue level; left to commentary
        truth = getattr(latest, field, None)
        if truth is None:
            continue
        if abs(trend.latest_value - truth) > 0.01 * max(abs(truth), 1):
            events.append(f"corrected {trend.metric}: model said {trend.latest_value}, extractor has {truth}")
            trend.latest_value = truth
    return events


def ground_citations(output: ForecastLLMOutput, known_excerpts: set[str]) -> list[str]:
    """Remove citations that reference excerpts the agent never retrieved."""
    events: list[str] = []
    for item in [*output.risks, *output.opportunities]:
        valid = [c for c in item.citations if c.source == "financials" or c.source in known_excerpts]
        if len(valid) != len(item.citations):
            events.append(f"removed {len(item.citations) - len(valid)} unknown citation(s) from '{item.description[:50]}'")
        item.citations = valid
    return events


def confidence_cap(output: ForecastLLMOutput, quarters_available: int) -> list[str]:
    if quarters_available < 2 and output.forecast.confidence != "low":
        output.forecast.confidence = "low"
        return ["confidence capped to low: fewer than 2 quarters of data"]
    return []
