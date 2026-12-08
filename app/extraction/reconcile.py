"""Merge regex, fact-sheet and LLM figures into one validated QuarterMetrics.

Priority per field: statement regex > fact-sheet regex > LLM. When two
sources disagree by more than a tolerance we keep the higher-priority value
and record a warning, so the disagreement is visible in the API output.
"""

from __future__ import annotations

from app.core.periods import Period
from app.extraction.statement_parser import StatementColumns
from app.schemas.financial import ExtractedFigures, QuarterMetrics

REL_TOL = 0.01  # 1% for money
PP_TOL = 1.0  # 1 percentage point for margins


def _agree(a: float, b: float, pct_field: bool) -> bool:
    if pct_field:
        return abs(a - b) <= PP_TOL
    return abs(a - b) <= REL_TOL * max(abs(a), abs(b), 1e-9)


def _pick(
    name: str,
    candidates: list[tuple[str, float | int | None]],
    metrics: QuarterMetrics,
    pct_field: bool = False,
) -> float | int | None:
    present = [(src, v) for src, v in candidates if v is not None]
    if not present:
        return None
    src, value = present[0]
    agreeing = [s for s, v in present[1:] if _agree(float(value), float(v), pct_field)]
    for s, v in present[1:]:
        if s not in agreeing:
            metrics.warnings.append(f"{name}: {src}={value} vs {s}={v}; kept {src}")
    metrics.extraction_method[name] = "+".join([src, *agreeing])
    return value


def reconcile(
    period: Period,
    statement: StatementColumns | None,
    factsheet: dict | None,
    llm: ExtractedFigures | None,
    sources: list[str],
) -> QuarterMetrics:
    st = statement.current if statement else {}
    fs = factsheet or {}
    lm = llm.model_dump() if llm else {}
    m = QuarterMetrics(period=period.key, label=period.label, sources=sources)

    m.revenue_cr = _pick("revenue_cr", [("regex", st.get("revenue")), ("llm", lm.get("revenue"))], m)
    m.net_profit_cr = _pick("net_profit_cr", [("regex", st.get("net_profit")), ("llm", lm.get("net_profit"))], m)
    m.eps = _pick("eps", [("regex", st.get("eps")), ("llm", lm.get("eps"))], m)

    total_exp = st.get("total_expenses", lm.get("total_expenses"))
    finance = st.get("finance_costs", lm.get("finance_costs")) or 0.0
    employee = st.get("employee_cost", lm.get("employee_cost"))

    # Operating (EBIT) profit as TCS reports it: revenue - operating expenses,
    # i.e. excluding other income and finance costs.
    computed_om = None
    if m.revenue_cr and total_exp is not None:
        m.operating_profit_cr = round(m.revenue_cr - (total_exp - finance), 2)
        computed_om = round(100 * m.operating_profit_cr / m.revenue_cr, 2)
    m.operating_margin_pct = _pick(
        "operating_margin_pct",
        [("factsheet", fs.get("operating_margin_pct")), ("computed", computed_om),
         ("llm", lm.get("operating_margin_pct"))],
        m, pct_field=True,
    )

    computed_nm = round(100 * m.net_profit_cr / m.revenue_cr, 2) if m.revenue_cr and m.net_profit_cr else None
    m.net_margin_pct = _pick(
        "net_margin_pct",
        [("computed", computed_nm), ("factsheet", fs.get("net_margin_pct")), ("llm", lm.get("net_margin_pct"))],
        m, pct_field=True,
    )
    if m.revenue_cr and employee:
        m.employee_cost_pct = round(100 * employee / m.revenue_cr, 2)
        m.extraction_method["employee_cost_pct"] = "computed"

    for fld in ("revenue_usd_mn", "cc_growth_yoy_pct", "headcount", "attrition_pct", "tcv_usd_bn"):
        setattr(m, fld, _pick(fld, [("factsheet", fs.get(fld)), ("llm", lm.get(fld))], m,
                              pct_field=fld.endswith("_pct")))

    if statement:
        m.prior_quarter_revenue_cr = statement.prior_quarter.get("revenue")
        m.year_ago_revenue_cr = statement.year_ago.get("revenue")
        m.year_ago_net_profit_cr = statement.year_ago.get("net_profit")

    _sanity(m)
    return m


def _sanity(m: QuarterMetrics) -> None:
    if m.revenue_cr is not None and m.revenue_cr <= 0:
        m.warnings.append("revenue_cr not positive; discarded")
        m.revenue_cr = None
    if m.revenue_cr and m.net_profit_cr and m.net_profit_cr > m.revenue_cr:
        m.warnings.append("net profit exceeds revenue; discarded net profit")
        m.net_profit_cr = None
        m.net_margin_pct = None
    for fld in ("operating_margin_pct", "net_margin_pct"):
        v = getattr(m, fld)
        if v is not None and not -50 <= v <= 80:
            m.warnings.append(f"{fld}={v} outside plausible range; discarded")
            setattr(m, fld, None)
