"""Deterministic parser for the consolidated P&L statement in a results filing.

TCS's BSE filing prints the statement as rows like::

    Revenue from operations   65,799   63,437   64,259   1,29,236 ...

where the first three numeric columns are *three months ended* current
quarter, previous quarter and the same quarter last year. We take those three
columns for every line item we know about. Indian digit grouping (1,29,236)
and negatives in brackets are handled.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_NUM = re.compile(r"\(?-?\d{1,3}(?:,\d{2,3})*(?:\.\d+)?\)?|\(?-?\d+(?:\.\d+)?\)?")

# field -> label patterns, matched at the start of a (normalised) line
LINE_ITEMS: dict[str, list[str]] = {
    "revenue": [r"revenue from operations"],
    "other_income": [r"other income(?:,?\s*\(?net\)?)?"],
    "total_income": [r"total income"],
    "employee_cost": [r"employee benefits? expenses?"],
    "finance_costs": [r"finance costs?"],
    "depreciation": [r"depreciation and amorti[sz]ation(?: expenses?)?"],
    "total_expenses": [r"total expenses"],
    "profit_before_tax": [r"profit before (?:exceptional items? and )?tax"],
    "tax_expense": [r"total tax expenses?", r"tax expenses?"],
    "net_profit": [r"(?:net )?profit for the (?:period|quarter|year)"],
    "eps": [r"(?:basic and diluted|basic)(?: eps| earnings per (?:equity )?share)?(?: \(?(?:₹|rs\.?|inr)\)?)?"],
}


@dataclass
class StatementColumns:
    """Three comparable quarterly columns for each line item."""

    current: dict[str, float] = field(default_factory=dict)
    prior_quarter: dict[str, float] = field(default_factory=dict)
    year_ago: dict[str, float] = field(default_factory=dict)
    unit_scale: float = 1.0  # multiply to convert to INR crore
    page_index: int | None = None


def parse_number(token: str) -> float:
    neg = token.startswith("(") and token.endswith(")")
    value = float(token.strip("()").replace(",", ""))
    return -value if neg else value


def _numbers_after(line: str, label_end: int) -> list[float]:
    tokens = _NUM.findall(line[label_end:])
    values = [parse_number(t) for t in tokens if re.search(r"\d", t)]
    # Drop a leading note reference such as "2" or "13" before the real figures.
    if len(values) >= 4 and values[0] == int(values[0]) and abs(values[0]) < 50 and abs(values[1]) >= 100:
        values = values[1:]
    return values


def detect_unit_scale(text: str) -> float:
    """Return the multiplier that converts the statement's unit into INR crore."""
    t = text.lower()
    if re.search(r"(₹|rs\.?|inr)\s*(in\s*)?crores?|\bcrores?\b", t):
        return 1.0
    if re.search(r"(₹|rs\.?|inr)\s*(in\s*)?(million|mn)\b", t):
        return 0.1
    if re.search(r"(₹|rs\.?|inr)\s*(in\s*)?lakhs?\b", t):
        return 0.01
    return 1.0


def score_statement_page(page: str) -> int:
    head = page[:800].lower()
    body = page.lower()
    score = 0
    score += 4 if "consolidated" in head else 0
    score -= 4 if "standalone" in head else 0
    score += 2 if "revenue from operations" in body else 0
    score += 1 if "profit before tax" in body else 0
    score += 1 if "earnings per" in body else 0
    score += 1 if "three month" in body or "quarter ended" in body else 0
    return score


def pick_statement_pages(pages: list[str]) -> tuple[int, str]:
    """Best-scoring page plus the following one (statements can spill over)."""
    if not pages:
        return -1, ""
    best = max(range(len(pages)), key=lambda i: score_statement_page(pages[i]))
    text = pages[best] + ("\n" + pages[best + 1] if best + 1 < len(pages) else "")
    return best, text


def parse_statement(pages: list[str]) -> StatementColumns:
    idx, text = pick_statement_pages(pages)
    cols = StatementColumns(unit_scale=detect_unit_scale(text), page_index=idx if idx >= 0 else None)
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.splitlines()]
    for fld, patterns in LINE_ITEMS.items():
        for ln in lines:
            low = re.sub(r"^(?:\([a-z]{1,4}\)|[a-z]\)|\d{1,2}[.)]?|[ivx]{1,4}[.)])\s+", "", ln.lower())  # "(a)", "1", "ii)"
            offset = len(ln) - len(low)
            hit = next((re.match(p, low) for p in patterns if re.match(p, low)), None)
            if not hit:
                continue
            values = _numbers_after(ln, offset + hit.end())
            if len(values) < 1:
                continue
            scale = 1.0 if fld == "eps" else cols.unit_scale
            cols.current[fld] = round(values[0] * scale, 2)
            if len(values) >= 2:
                cols.prior_quarter[fld] = round(values[1] * scale, 2)
            if len(values) >= 3:
                cols.year_ago[fld] = round(values[2] * scale, 2)
            break
    return cols
