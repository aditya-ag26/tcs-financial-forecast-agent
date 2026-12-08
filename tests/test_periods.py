import pytest

from app.core.periods import (
    Period,
    mentioned_periods,
    parse_month_year,
    period_for_concall_month,
    verify_period_in_text,
)


@pytest.mark.parametrize(
    "year,month,label",
    [(2026, 9, "Q2 FY27"), (2026, 6, "Q1 FY27"), (2026, 3, "Q4 FY26"), (2025, 12, "Q3 FY26")],
)
def test_fiscal_labels(year, month, label):
    assert Period(year, month).label == label


def test_shift_crosses_year_boundary():
    assert Period(2026, 3).prev() == Period(2025, 12)
    assert Period(2026, 12).next() == Period(2027, 3)
    assert Period(2026, 9).shift(-4) == Period(2025, 9)


def test_invalid_quarter_month():
    with pytest.raises(ValueError):
        Period(2026, 5)


def test_parse_month_year():
    assert parse_month_year("Sep 2026") == (2026, 9)
    assert parse_month_year(" October 2026 ") == (2026, 10)


@pytest.mark.parametrize(
    "call,expected",
    [((2026, 10), Period(2026, 9)), ((2026, 7), Period(2026, 6)), ((2026, 4), Period(2026, 3)),
     ((2026, 1), Period(2025, 12))],
)
def test_concall_month_maps_to_previous_quarter(call, expected):
    assert period_for_concall_month(*call) == expected


def test_mentioned_periods_formats():
    text = "In Q2 FY27 we grew. Q2 2026-27 was strong. Unlike Q1 FY26."
    counts = mentioned_periods(text)
    assert counts["Q2 FY27"] == 2
    assert counts["Q1 FY26"] == 1


def test_verify_period_detects_stale_transcript():
    stale = "Transcript of the Q1 2025-26 earnings call. Q1 FY26 revenue..."
    assert verify_period_in_text(stale, Period(2026, 6)) is False
    assert verify_period_in_text("Q1 FY27 results", Period(2026, 6)) is True
    assert verify_period_in_text("no quarter here", Period(2026, 6)) is None
