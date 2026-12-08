"""FinancialDataService: corpus -> reconciled metrics for the last N quarters (cached)."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable

from langchain_core.language_models import BaseChatModel

from app.core.config import get_settings
from app.core.periods import Period
from app.extraction.factsheet_parser import parse_factsheet
from app.extraction.llm_extractor import llm_extract
from app.extraction.reconcile import reconcile
from app.extraction.statement_parser import parse_statement
from app.extraction.trends import compute_trends, cross_document_checks
from app.ingestion.corpus import DocumentCorpus
from app.schemas.financial import FinancialDataResult, QuarterMetrics

logger = logging.getLogger(__name__)
CACHE_VERSION = "v2"


class FinancialDataService:
    def __init__(self, corpus: DocumentCorpus, llm_factory: Callable[[], BaseChatModel] | None = None,
                 use_llm: bool = True):
        self.corpus = corpus
        self.llm_factory = llm_factory
        self.use_llm = use_llm and llm_factory is not None
        self.settings = get_settings()

    def quarter_metrics(self, period: Period) -> QuarterMetrics:
        results = self.corpus.get("results", period)
        factsheet = self.corpus.get("factsheet", period)
        docs = [d for d in (results, factsheet) if d]
        if not docs:
            return QuarterMetrics(period=period.key, label=period.label, warnings=["no documents for quarter"])

        cache_key = "|".join(f"{d.key}:{d.sha256 or d.text_path}" for d in docs) + f"|{CACHE_VERSION}|llm={self.use_llm}"
        cache_path = self.settings.processed_dir / f"metrics_{period.key}.json"
        if cache_path.exists():
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if cached.get("cache_key") == cache_key:
                return QuarterMetrics(**cached["metrics"])

        statement = parse_statement(self.corpus.pages(results)) if results else None
        fs_text = "\n".join(self.corpus.pages(factsheet)) if factsheet else ""
        fs_figures = parse_factsheet(fs_text) if factsheet else None

        llm_figures = None
        if self.use_llm and self._needs_llm(statement, fs_figures):
            parts = []
            if statement and statement.page_index is not None:
                pages = self.corpus.pages(results)
                parts.append("\n".join(pages[statement.page_index:statement.page_index + 2]))
            parts.append(fs_text[:6000])
            llm_figures = llm_extract(self.llm_factory(), "\n\n".join(parts), period.label)

        sources = [d.url or d.local_path or d.key for d in docs]
        metrics = reconcile(period, statement, fs_figures, llm_figures, sources)
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps({"cache_key": cache_key, "metrics": metrics.model_dump()}, indent=2),
                              encoding="utf-8")
        return metrics

    @staticmethod
    def _needs_llm(statement, fs_figures) -> bool:
        """Call the LLM only when deterministic parsing left gaps in core fields."""
        core = ("revenue", "net_profit", "total_expenses", "eps")
        missing_core = statement is None or any(f not in statement.current for f in core)
        missing_kpis = not fs_figures or len(fs_figures) < 4
        return missing_core or missing_kpis

    def get_financials(self, quarters: int = 3) -> FinancialDataResult:
        periods = sorted(self.corpus.latest_periods(quarters))
        metrics = [self.quarter_metrics(p) for p in periods]
        return FinancialDataResult(
            company=self.settings.company_name,
            quarters=metrics,
            trends=compute_trends(metrics),
            validation=cross_document_checks(metrics),
        )
