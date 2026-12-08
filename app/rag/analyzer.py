"""Turn retrieved transcript excerpts into grounded, structured findings."""

from __future__ import annotations

import logging
import re

from langchain_core.documents import Document
from langchain_core.language_models import BaseChatModel
from pydantic import BaseModel, Field

from app.schemas.qualitative import (
    ForwardStatement,
    QualitativeFindings,
    SentimentAssessment,
    Signal,
    Theme,
)

logger = logging.getLogger(__name__)

ANALYSIS_PROMPT = """You are an equity research analyst reading excerpts from Tata Consultancy Services (TCS)
earnings-call transcripts. Analysis focus: "{query}"

Each excerpt starts with a header: [chunk_id | quarter | speaker | section].

Instructions:
1. Identify themes that recur across quarters. List every quarter where a theme appears.
2. Judge management's overall sentiment about the outlook (label + score from -1 to 1 + rationale).
3. Extract forward-looking statements: guidance, expectations, targets, plans. Paraphrase closely,
   keeping management's wording where possible.
4. List risks and opportunities management mentions.
5. EVERY item must cite the chunk_id(s) it comes from. Use only the excerpts. Do not add outside
   knowledge. If the excerpts do not support something, leave it out.

Excerpts:
{excerpts}"""


class _LLMFindings(BaseModel):
    themes: list[Theme] = Field(default_factory=list)
    sentiment: SentimentAssessment
    forward_looking_statements: list[ForwardStatement] = Field(default_factory=list)
    risks: list[Signal] = Field(default_factory=list)
    opportunities: list[Signal] = Field(default_factory=list)


def format_excerpts(docs: list[Document]) -> str:
    return "\n\n".join(
        f"[{d.metadata['chunk_id']} | {d.metadata['quarter']} | {d.metadata.get('speaker', '?')} | "
        f"{d.metadata.get('section', '?')}]\n{d.page_content}"
        for d in docs
    )


_STOP = {"the", "and", "for", "that", "this", "with", "our", "are", "was", "will", "have", "has", "from",
         "we", "in", "of", "to", "a", "is", "be", "on", "as", "at", "it", "by", "an", "or", "its", "their"}


def _content_words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _STOP and len(w) > 2}


def overlap_ratio(statement: str, source: str) -> float:
    words = _content_words(statement)
    if not words:
        return 0.0
    return len(words & _content_words(source)) / len(words)


def ground(findings: _LLMFindings, docs: list[Document], min_overlap: float = 0.45) -> QualitativeFindings:
    """Drop anything that cites an unknown excerpt or doesn't resemble its source text."""
    by_id = {d.metadata["chunk_id"]: d for d in docs}
    dropped = 0

    themes = []
    for t in findings.themes:
        t.evidence_chunk_ids = [c for c in t.evidence_chunk_ids if c in by_id]
        if t.evidence_chunk_ids:
            t.quarters = sorted({by_id[c].metadata["quarter"] for c in t.evidence_chunk_ids} | set(t.quarters))
            themes.append(t)
        else:
            dropped += 1

    statements = []
    for s in findings.forward_looking_statements:
        doc = by_id.get(s.chunk_id)
        if doc is None or overlap_ratio(s.statement, doc.page_content) < min_overlap:
            dropped += 1
            continue
        s.quarter = doc.metadata["quarter"]
        s.speaker = s.speaker or doc.metadata.get("speaker")
        statements.append(s)

    def keep(signals: list[Signal]) -> list[Signal]:
        nonlocal dropped
        out = []
        for sig in signals:
            if sig.chunk_id in by_id:
                sig.quarter = by_id[sig.chunk_id].metadata["quarter"]
                out.append(sig)
            else:
                dropped += 1
        return out

    return QualitativeFindings(
        themes=themes,
        sentiment=findings.sentiment,
        forward_looking_statements=statements,
        risks=keep(findings.risks),
        opportunities=keep(findings.opportunities),
        excerpts_used=list(by_id),
        dropped_ungrounded=dropped,
    )


def analyze(llm: BaseChatModel, query: str, docs: list[Document]) -> QualitativeFindings:
    if not docs:
        return QualitativeFindings(query=query)
    structured = llm.with_structured_output(_LLMFindings)
    raw = structured.invoke(ANALYSIS_PROMPT.format(query=query, excerpts=format_excerpts(docs)))
    if not isinstance(raw, _LLMFindings):
        raw = _LLMFindings.model_validate(raw)
    result = ground(raw, docs)
    result.query = query
    if result.dropped_ungrounded:
        logger.info("Grounding dropped %d unsupported item(s) for query %r", result.dropped_ungrounded, query)
    return result
