"""Deterministic trend maths, so the LLM never has to do arithmetic."""

from __future__ import annotations

from app.core.periods import Period
from app.schemas.financial import QuarterMetrics, TrendPoint


def pct_change(new: float | None, old: float | None) -> float | None:
    if new is None or old in (None, 0):
        return None
    return round(100 * (new - old) / abs(old), 2)


def bps_change(new: float | None, old: float | None) -> float | None:
    if new is None or old is None:
        return None
    return round(100 * (new - old), 0)


def compute_trends(quarters: list[QuarterMetrics]) -> list[TrendPoint]:
    """`quarters` oldest -> newest. Uses the filing's own comparative columns when a
    neighbouring quarter is missing from the corpus."""
    by_key = {q.period: q for q in quarters}
    points: list[TrendPoint] = []
    for q in quarters:
        prev = by_key.get(Period.from_key(q.period).prev().key)
        prev_rev = prev.revenue_cr if prev else q.prior_quarter_revenue_cr
        points.append(
            TrendPoint(
                period=q.period,
                label=q.label,
                revenue_qoq_pct=pct_change(q.revenue_cr, prev_rev),
                revenue_yoy_pct=pct_change(q.revenue_cr, q.year_ago_revenue_cr),
                net_profit_qoq_pct=pct_change(q.net_profit_cr, prev.net_profit_cr if prev else None),
                net_profit_yoy_pct=pct_change(q.net_profit_cr, q.year_ago_net_profit_cr),
                operating_margin_change_bps=bps_change(q.operating_margin_pct, prev.operating_margin_pct if prev else None),
                net_margin_change_bps=bps_change(q.net_margin_pct, prev.net_margin_pct if prev else None),
            )
        )
    return points


def cross_document_checks(quarters: list[QuarterMetrics]) -> list[str]:
    """Each filing restates the previous quarter. If it disagrees with that quarter's own
    filing, either the parse is wrong or the figures were restated: worth flagging."""
    notes = []
    by_key = {q.period: q for q in quarters}
    for q in quarters:
        prev = by_key.get(Period.from_key(q.period).prev().key)
        if not prev or prev.revenue_cr is None or q.prior_quarter_revenue_cr is None:
            continue
        diff = pct_change(q.prior_quarter_revenue_cr, prev.revenue_cr)
        if diff is not None and abs(diff) > 0.5:
            notes.append(
                f"{q.label} filing shows prior-quarter revenue {q.prior_quarter_revenue_cr} vs "
                f"{prev.label} filing {prev.revenue_cr} ({diff:+.2f}%): check for restatement or parse error"
            )
        else:
            notes.append(f"{q.label} vs {prev.label}: prior-quarter revenue matches across filings")
    return notes
