import json

import pytest

from app.core.periods import Period
from app.extraction.factsheet_parser import parse_factsheet
from app.extraction.reconcile import reconcile
from app.extraction.service import FinancialDataService
from app.extraction.statement_parser import detect_unit_scale, parse_number, parse_statement
from app.extraction.trends import compute_trends, cross_document_checks
from app.ingestion.corpus import DocumentCorpus
from app.schemas.financial import ExtractedFigures, QuarterMetrics
from app.tools.financial_data_extractor import build_financial_tool
from tests.fixtures.samples import FACTSHEET_Q2, STANDALONE_PAGE, STATEMENT_Q2

Q2 = Period(2026, 9)


@pytest.mark.parametrize("token,value", [("1,31,000", 131000), ("(250)", -250), ("34.55", 34.55), ("-12", -12)])
def test_parse_number_handles_indian_grouping_and_brackets(token, value):
    assert parse_number(token) == value


def test_unit_scale_detection():
    assert detect_unit_scale("(₹ crore)") == 1.0
    assert detect_unit_scale("(₹ in million)") == 0.1


def test_statement_parser_reads_three_quarter_columns():
    cols = parse_statement([STATEMENT_Q2])
    assert cols.current["revenue"] == 66000
    assert cols.prior_quarter["revenue"] == 65000
    assert cols.year_ago["revenue"] == 62000
    assert cols.current["net_profit"] == 12500
    assert cols.current["eps"] == 34.55
    assert cols.current["total_expenses"] == 50300
    assert cols.current["finance_costs"] == 200


def test_statement_parser_prefers_consolidated_over_standalone():
    cols = parse_statement([STANDALONE_PAGE, STATEMENT_Q2])
    assert cols.current["revenue"] == 66000
    assert cols.page_index == 1


def test_statement_parser_converts_million_to_crore():
    text = STATEMENT_Q2.replace("(₹ crore)", "(₹ million)")
    cols = parse_statement([text])
    assert cols.current["revenue"] == 6600
    assert cols.current["eps"] == 34.55  # EPS is per share, never scaled


def test_factsheet_parser():
    f = parse_factsheet(FACTSHEET_Q2)
    assert f["operating_margin_pct"] == 24.1
    assert f["net_margin_pct"] == 18.9
    assert f["attrition_pct"] == 13.3
    assert f["tcv_usd_bn"] == 9.6
    assert f["headcount"] == 598056
    assert f["cc_growth_yoy_pct"] == 2.8
    assert f["revenue_usd_mn"] == 7640


def test_reconcile_computes_margins_and_records_agreement():
    m = reconcile(Q2, parse_statement([STATEMENT_Q2]), parse_factsheet(FACTSHEET_Q2), None, ["a"])
    # EBIT = 66000 - (50300 - 200) = 15900 -> 24.09%
    assert m.operating_profit_cr == 15900
    assert m.operating_margin_pct == 24.1  # fact sheet value, agrees with computed
    assert m.extraction_method["operating_margin_pct"] == "factsheet+computed"
    assert m.net_margin_pct == pytest.approx(18.94, abs=0.01)
    assert m.warnings == []


def test_reconcile_flags_llm_disagreement_and_keeps_regex():
    llm = ExtractedFigures(revenue=70000, net_profit=12500)
    m = reconcile(Q2, parse_statement([STATEMENT_Q2]), None, llm, [])
    assert m.revenue_cr == 66000
    assert any("revenue_cr" in w for w in m.warnings)
    assert m.extraction_method["net_profit_cr"] == "regex+llm"


def test_reconcile_falls_back_to_llm_when_regex_missing():
    llm = ExtractedFigures(revenue=66000, net_profit=12500, operating_margin_pct=24.0)
    m = reconcile(Q2, None, None, llm, [])
    assert m.revenue_cr == 66000 and m.extraction_method["revenue_cr"] == "llm"


def test_sanity_checks_discard_impossible_values():
    llm = ExtractedFigures(revenue=1000, net_profit=5000, operating_margin_pct=240)
    m = reconcile(Q2, None, None, llm, [])
    assert m.net_profit_cr is None
    assert m.operating_margin_pct is None
    assert len(m.warnings) == 2


def test_trends_and_cross_document_check():
    q1 = QuarterMetrics(period="2026-06", label="Q1 FY27", revenue_cr=65000, net_profit_cr=12200,
                        operating_margin_pct=23.8, net_margin_pct=18.77)
    q2 = reconcile(Q2, parse_statement([STATEMENT_Q2]), parse_factsheet(FACTSHEET_Q2), None, [])
    trends = compute_trends([q1, q2])
    latest = trends[-1]
    assert latest.revenue_qoq_pct == pytest.approx(1.54, abs=0.01)
    assert latest.revenue_yoy_pct == pytest.approx(6.45, abs=0.01)
    assert latest.operating_margin_change_bps == 30
    assert "matches" in cross_document_checks([q1, q2])[0]


def test_service_end_to_end_without_llm_and_caches():
    corpus = DocumentCorpus()
    corpus.add_local_text("results", Q2, STATEMENT_Q2)
    corpus.add_local_text("factsheet", Q2, FACTSHEET_Q2)
    service = FinancialDataService(corpus, llm_factory=None)
    result = service.get_financials(3)
    assert [q.label for q in result.quarters] == ["Q2 FY27"]
    assert service.settings.processed_dir.joinpath("metrics_2026-09.json").exists()

    tool = build_financial_tool(service)
    payload = json.loads(tool.invoke({"quarters": 2}))
    assert payload["quarters"][0]["revenue_cr"] == 66000


def test_tool_reports_empty_corpus():
    tool = build_financial_tool(FinancialDataService(DocumentCorpus(), llm_factory=None))
    assert "error" in json.loads(tool.invoke({"quarters": 3}))
