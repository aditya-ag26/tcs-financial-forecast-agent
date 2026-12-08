"""Regex extraction of KPI figures from TCS's quarterly fact sheet / press release.

Fact sheets are slide decks, so layout varies quarter to quarter. These
patterns are best-effort; anything they miss is filled by the LLM pass and
then cross-checked (see reconcile.py).
"""

from __future__ import annotations

import re

_F = r"(-?\d{1,3}(?:\.\d{1,2})?)"


def _first(pattern: str, text: str, flags: int = re.IGNORECASE | re.DOTALL) -> str | None:
    m = re.search(pattern, text, flags)
    return m.group(1) if m else None


def _f(value: str | None) -> float | None:
    return float(value.replace(",", "")) if value else None


def parse_factsheet(text: str) -> dict[str, float | int]:
    t = re.sub(r"[ \t]+", " ", text)
    out: dict[str, float | int | None] = {
        "operating_margin_pct": _f(_first(r"operating margin\D{0,40}?" + _F + r"\s*%", t)),
        "net_margin_pct": _f(_first(r"net margin\D{0,40}?" + _F + r"\s*%", t)),
        "attrition_pct": _f(_first(r"attrition\D{0,80}?" + _F + r"\s*%", t)),
        "tcv_usd_bn": _f(_first(r"(?:TCV|total contract value|order book)\D{0,40}?\$?\s?" + _F + r"\s*(?:bn|billion|b)\b", t)),
        "revenue_usd_mn": _f(_first(r"revenue\D{0,60}?(?:\$|USD|US\$)\s?([\d,]{3,6}(?:\.\d+)?)\s*(?:mn|million|m)\b", t)),
        "cc_growth_yoy_pct": _f(
            _first(r"constant currency\D{0,60}?" + _F + r"\s*%\s*(?:YoY|y-o-y|year[- ]on[- ]year)", t)
            or _first(r"(?:YoY|y-o-y)\D{0,30}constant currency\D{0,20}?" + _F + r"\s*%", t)
        ),
    }
    headcount = _first(r"(?:headcount|workforce|employee (?:base|strength))\D{0,40}?(\d{1,3}(?:,\d{2,3}){1,2})", t)
    if headcount:
        out["headcount"] = int(headcount.replace(",", ""))
    return {k: v for k, v in out.items() if v is not None}
