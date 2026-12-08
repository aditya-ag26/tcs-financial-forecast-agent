"""Calendar <-> Indian fiscal quarter helpers.

TCS follows an April-March fiscal year:
    quarter ending Jun -> Q1, Sep -> Q2, Dec -> Q3, Mar -> Q4.
    FY27 = April 2026 .. March 2027.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

MONTHS = {
    m: i
    for i, m in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1
    )
}
QUARTER_END_MONTHS = (3, 6, 9, 12)


@dataclass(frozen=True, order=True)
class Period:
    """A fiscal quarter identified by its calendar quarter-end (year, month)."""

    year: int
    month: int  # 3, 6, 9 or 12

    def __post_init__(self) -> None:
        if self.month not in QUARTER_END_MONTHS:
            raise ValueError(f"Not a quarter-end month: {self.month}")

    @property
    def key(self) -> str:
        """Stable id used in file names and metadata, e.g. '2026-09'."""
        return f"{self.year}-{self.month:02d}"

    @property
    def fiscal_year(self) -> int:
        return self.year + 1 if self.month >= 4 else self.year

    @property
    def fiscal_quarter(self) -> int:
        return {6: 1, 9: 2, 12: 3, 3: 4}[self.month]

    @property
    def label(self) -> str:
        """Human label, e.g. 'Q2 FY27'."""
        return f"Q{self.fiscal_quarter} FY{self.fiscal_year % 100:02d}"

    def shift(self, quarters: int) -> "Period":
        idx = self.year * 4 + QUARTER_END_MONTHS.index(self.month) + quarters
        return Period(idx // 4, QUARTER_END_MONTHS[idx % 4])

    def next(self) -> "Period":
        return self.shift(1)

    def prev(self) -> "Period":
        return self.shift(-1)

    @classmethod
    def from_key(cls, key: str) -> "Period":
        y, m = key.split("-")
        return cls(int(y), int(m))


def parse_month_year(text: str) -> tuple[int, int]:
    """'Sep 2026' -> (2026, 9)."""
    m = re.search(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{4})", text.strip())
    if not m:
        raise ValueError(f"Cannot parse month/year from {text!r}")
    return int(m.group(2)), MONTHS[m.group(1).lower()]


def period_for_results_month(year: int, month: int) -> Period:
    """Results table columns are already labelled by quarter-end month."""
    return Period(year, month)


def period_for_concall_month(year: int, month: int) -> Period:
    """Earnings calls happen in the month after quarter end (Oct call -> Sep quarter).

    A call in a quarter-end month itself (rare) is treated as covering the
    previous quarter as well.
    """
    idx = year * 12 + (month - 1) - 1  # step back one month
    y, m = divmod(idx, 12)
    m += 1
    while m not in QUARTER_END_MONTHS:
        idx -= 1
        y, m = divmod(idx, 12)
        m += 1
    return Period(y, m)


_FY_MENTION = re.compile(
    r"\bQ([1-4])\s*(?:FY\s?'?(\d{2,4})|(?:of\s+)?(?:fiscal\s+)?(20\d\d)\s*[-–]\s*(\d{2,4}))",
    re.IGNORECASE,
)


def mentioned_periods(text: str) -> dict[str, int]:
    """Count 'Q2 FY27' / 'Q2 2026-27' style mentions in text, keyed by label."""
    counts: dict[str, int] = {}
    for m in _FY_MENTION.finditer(text):
        q = int(m.group(1))
        if m.group(2):
            fy = int(m.group(2)) % 100
        else:
            fy = int(m.group(4)) % 100
        label = f"Q{q} FY{fy:02d}"
        counts[label] = counts.get(label, 0) + 1
    return counts


def verify_period_in_text(text: str, expected: Period) -> bool | None:
    """True if the dominant quarter mentioned in `text` is `expected`.

    Returns None when the text mentions no quarter at all (cannot decide).
    Used to catch source-listing mistakes, e.g. an old transcript linked
    under a newer quarter.
    """
    counts = mentioned_periods(text)
    if not counts:
        return None
    dominant = max(counts, key=counts.get)
    return dominant == expected.label or counts.get(expected.label, 0) >= counts[dominant] * 0.5
