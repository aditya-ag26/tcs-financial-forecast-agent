"""QualitativeAnalysisTool: RAG over earnings-call transcripts."""

from __future__ import annotations

from collections.abc import Callable

from langchain_core.language_models import BaseChatModel
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.rag.analyzer import analyze
from app.rag.lexicon import tone_score
from app.rag.vector_index import TranscriptIndex

DESCRIPTION = (
    "Semantic search and analysis across TCS earnings-call transcripts from the last 2-3 quarters. "
    "Give a focused analysis question, e.g. 'demand outlook and deal pipeline', 'margin levers and "
    "headwinds', 'AI and GenAI strategy', 'risks: macro, tariffs, client spending, currency', "
    "'hiring, headcount and attrition'. Retrieves the most relevant excerpts from EACH quarter and "
    "returns recurring themes, management sentiment, forward-looking statements, risks and "
    "opportunities, each with the excerpt id it came from. Call it several times with different "
    "focuses to cover the outlook, margins, demand and risks."
)


class QualitativeToolInput(BaseModel):
    query: str = Field(..., min_length=3, description="Focused analysis question about the transcripts")


def build_qualitative_tool(index: TranscriptIndex, llm_factory: Callable[[], BaseChatModel]) -> StructuredTool:
    settings = get_settings()

    def run(query: str) -> str:
        index.ensure()
        if not index.chunks:
            return '{"error": "No transcripts indexed. Run document sync first."}'
        docs = index.search(query, k_per_quarter=settings.rag_k_per_quarter)
        findings = analyze(llm_factory(), query, docs)
        # Deterministic tone per quarter, computed on the full transcript text
        for period in index.quarters():
            text = " ".join(d.page_content for d in index.chunks.values() if d.metadata["period"] == period.key)
            findings.lexicon_tone[period.label] = tone_score(text)
        return findings.model_dump_json(exclude_none=True)

    return StructuredTool.from_function(
        func=run, name="qualitative_analysis", description=DESCRIPTION, args_schema=QualitativeToolInput
    )
