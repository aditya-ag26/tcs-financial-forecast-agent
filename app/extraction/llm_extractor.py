"""LLM pass: structured extraction of the same figures, used to fill gaps and cross-check."""

from __future__ import annotations

import logging

from langchain_core.language_models import BaseChatModel

from app.schemas.financial import ExtractedFigures

logger = logging.getLogger(__name__)

EXTRACTION_PROMPT = """You extract figures from an Indian listed company's quarterly filing.

Rules:
- Use ONLY numbers printed in the text below. If a figure is not present, leave it null. Never estimate.
- Report the CURRENT quarter ({label}) only: the first "three months ended" column, not prior or year-ago columns.
- Use the CONSOLIDATED statement, not standalone.
- Money in INR crore (convert from INR million by dividing by 10). Percentages as plain numbers (24.0 not 0.24).

Document text:
<<<
{text}
>>>"""


def llm_extract(llm: BaseChatModel, text: str, label: str, max_chars: int = 14000) -> ExtractedFigures | None:
    try:
        structured = llm.with_structured_output(ExtractedFigures)
        result = structured.invoke(EXTRACTION_PROMPT.format(label=label, text=text[:max_chars]))
        return result if isinstance(result, ExtractedFigures) else ExtractedFigures.model_validate(result)
    except Exception as exc:
        logger.warning("LLM extraction failed for %s: %s", label, exc)
        return None
