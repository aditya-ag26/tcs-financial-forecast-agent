"""Schemas for transcript analysis (QualitativeAnalysisTool)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

SentimentLabel = Literal["positive", "cautiously_optimistic", "neutral", "cautious", "negative"]


class Theme(BaseModel):
    theme: str = Field(..., description="Short name of the recurring theme")
    quarters: list[str] = Field(..., description="Fiscal labels where it was discussed, e.g. ['Q1 FY27']")
    evidence_chunk_ids: list[str] = Field(default_factory=list, description="IDs of supporting excerpts")
    summary: str = Field(..., description="One or two sentences on what management said")


class ForwardStatement(BaseModel):
    statement: str = Field(..., description="Close paraphrase or short quote of the forward-looking statement")
    quarter: str
    speaker: str | None = None
    chunk_id: str = Field(..., description="ID of the excerpt the statement comes from")
    grounded: bool = Field(True, description="Set by the server after a text-overlap check")


class Signal(BaseModel):
    description: str
    chunk_id: str
    quarter: str | None = None


class SentimentAssessment(BaseModel):
    label: SentimentLabel
    score: float = Field(..., ge=-1, le=1, description="-1 very negative .. +1 very positive")
    rationale: str


class QualitativeFindings(BaseModel):
    """Structured output of one QualitativeAnalysisTool call."""

    query: str = ""
    themes: list[Theme] = Field(default_factory=list)
    sentiment: SentimentAssessment | None = None
    forward_looking_statements: list[ForwardStatement] = Field(default_factory=list)
    risks: list[Signal] = Field(default_factory=list)
    opportunities: list[Signal] = Field(default_factory=list)
    lexicon_tone: dict[str, float] = Field(
        default_factory=dict, description="Deterministic word-list tone per quarter (cross-check for the LLM)"
    )
    excerpts_used: list[str] = Field(default_factory=list)
    dropped_ungrounded: int = 0
