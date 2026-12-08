"""The forecasting agent: LangChain `create_agent` (tool-calling ReAct loop + structured response)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from langchain.agents import create_agent
from langchain.agents.structured_output import ToolStrategy
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage

from app.agent import guardrails
from app.agent.prompts import MASTER_PROMPT, RETRY_FEEDBACK, TASK_TEMPLATE
from app.agent.tracing import ToolTracer
from app.core.config import get_settings
from app.extraction.service import FinancialDataService
from app.ingestion.corpus import DocumentCorpus
from app.rag.vector_index import TranscriptIndex
from app.schemas.api import ForecastRequest
from app.schemas.financial import FinancialDataResult
from app.schemas.forecast import DataSource, ForecastLLMOutput, ForecastReport
from app.schemas.market import MarketSnapshot
from app.tools.financial_data_extractor import build_financial_tool
from app.tools.market_data import build_market_tool
from app.tools.qualitative_analysis import build_qualitative_tool

logger = logging.getLogger(__name__)


class InsufficientDataError(RuntimeError):
    """Not enough documents to run an analysis."""


class AgentOutputError(RuntimeError):
    """The model did not produce a valid structured forecast."""


@dataclass
class AgentRun:
    report: ForecastReport
    attempts: int
    tracer: ToolTracer
    guardrail_events: list[str]


class ForecastAgent:
    def __init__(self, corpus: DocumentCorpus, financial_service: FinancialDataService,
                 index: TranscriptIndex, llm_factory: Callable[[], BaseChatModel]):
        self.corpus = corpus
        self.financial_service = financial_service
        self.index = index
        self.llm_factory = llm_factory
        self.settings = get_settings()

    # ------------------------------------------------------------------ setup
    def _check_data(self, request: ForecastRequest, emit) -> None:
        if request.refresh_documents or not self.corpus.is_ready():
            emit({"type": "stage", "stage": "syncing_documents"})
            self.corpus.sync(quarters=max(request.quarters, 2), refresh=request.refresh_documents)
        if not self.corpus.latest_periods(1):
            raise InsufficientDataError(
                "No quarterly results or fact sheets are available. Run `python -m scripts.sync_documents` "
                "or put PDFs in data/raw/manual/ (see README)."
            )
        if not self.corpus.available_periods("transcript"):
            raise InsufficientDataError("No earnings-call transcripts are available for qualitative analysis.")
        emit({"type": "stage", "stage": "indexing_transcripts"})
        self.index.ensure()

    def _tools(self, tracer: ToolTracer, request: ForecastRequest, market_sink) -> list:
        tools = [
            build_financial_tool(self.financial_service),
            build_qualitative_tool(self.index, self.llm_factory),
        ]
        if request.include_market_data:
            tools.append(build_market_tool(self.settings.market_symbol, sink=market_sink))
        return [tracer.wrap(t) for t in tools]

    # ------------------------------------------------------------------ run
    def run(self, request: ForecastRequest, on_event: Callable[[dict[str, Any]], None] | None = None) -> AgentRun:
        emit = on_event or (lambda e: None)
        self._check_data(request, emit)

        periods = self.corpus.latest_periods(request.quarters)
        horizon = max(periods).next().label
        tracer = ToolTracer(on_event=on_event)
        market: list[MarketSnapshot] = []
        emit({"type": "stage", "stage": "agent_reasoning", "attempt": 1})
        agent = create_agent(
            self.llm_factory(),
            tools=self._tools(tracer, request, market.append),
            system_prompt=MASTER_PROMPT,
            response_format=ToolStrategy(ForecastLLMOutput),
        )
        messages: list = [HumanMessage(TASK_TEMPLATE.format(
            task=request.task,
            available=", ".join(p.label for p in periods),
            quarters=request.quarters,
            horizon=horizon,
            market="yes" if request.include_market_data else "no",
        ))]

        output: ForecastLLMOutput | None = None
        attempts = 0
        for attempts in range(1, self.settings.agent_max_attempts + 1):
            if attempts > 1:
                emit({"type": "stage", "stage": "agent_reasoning", "attempt": attempts})
            state = agent.invoke({"messages": messages},
                                 config={"recursion_limit": self.settings.agent_recursion_limit})
            output = state.get("structured_response")
            problems = guardrails.coverage_problems(tracer.names())
            if output is None:
                problems.append("no structured forecast was returned")
            if not problems:
                break
            logger.warning("Attempt %d failed guardrails: %s", attempts, problems)
            if attempts < self.settings.agent_max_attempts:
                messages = [*state["messages"], HumanMessage(RETRY_FEEDBACK.format(problems="; ".join(problems)))]
        if output is None:
            raise AgentOutputError("The model did not return a structured forecast after retries.")

        emit({"type": "stage", "stage": "validating"})
        report, events = self._assemble(output, request, periods, horizon, tracer, market)
        for p in guardrails.coverage_problems(tracer.names()):
            events.append(f"warning: {p}")
        report.guardrail_events = events
        return AgentRun(report=report, attempts=attempts, tracer=tracer, guardrail_events=events)

    # ------------------------------------------------------------------ assembly
    def _assemble(self, output, request, periods, horizon, tracer, market):
        fin_outputs = tracer.outputs("financial_data_extractor")
        financials = FinancialDataResult.model_validate(fin_outputs[-1]) if fin_outputs and "quarters" in fin_outputs[-1] \
            else self.financial_service.get_financials(request.quarters)
        known = {cid for o in tracer.outputs("qualitative_analysis") for cid in o.get("excerpts_used", [])}

        events = guardrails.ground_numbers(output, financials)
        events += guardrails.ground_citations(output, known)
        events += guardrails.confidence_cap(output, len([q for q in financials.quarters if q.revenue_cr]))
        if output.forecast.horizon != horizon:
            events.append(f"horizon set to {horizon} (model said {output.forecast.horizon})")
            output.forecast.horizon = horizon

        sources = []
        for p in sorted(periods, reverse=True):
            for dt in ("results", "factsheet", "transcript"):
                ref = self.corpus.get(dt, p)
                if ref:
                    sources.append(DataSource(doc_type=dt, period=p.key, label=p.label, url=ref.url,
                                              local_path=ref.local_path))

        report = ForecastReport(
            **output.model_dump(),
            company=self.settings.company_name,
            ticker=self.settings.market_symbol,
            generated_at=datetime.now(timezone.utc),
            quarters_analyzed=[p.label for p in sorted(periods)],
            financial_snapshot=financials.quarters,
            computed_trends=financials.trends,
            market_context=market[-1] if market else None,
            data_sources=sources,
        )
        return report, events
