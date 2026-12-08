"""FinancialDataExtractorTool: LangChain tool wrapper around FinancialDataService."""

from __future__ import annotations

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from app.extraction.service import FinancialDataService

DESCRIPTION = (
    "Extracts key financial metrics for TCS from the quarterly results filings and fact sheets of the "
    "most recent quarters: revenue (INR crore), net profit, operating (EBIT) margin, net margin, EPS, "
    "USD revenue, constant-currency growth, headcount, attrition, deal TCV. Also returns pre-computed "
    "QoQ / YoY growth and margin changes in basis points, plus cross-document validation notes. "
    "Numbers come from deterministic parsing first, cross-checked by an LLM pass. "
    "Call this FIRST, once, before forming any view on financial trends."
)


class FinancialToolInput(BaseModel):
    quarters: int = Field(3, ge=1, le=4, description="How many of the most recent quarters to return")


def build_financial_tool(service: FinancialDataService) -> StructuredTool:
    def run(quarters: int = 3) -> str:
        result = service.get_financials(quarters)
        if not result.quarters:
            return '{"error": "No quarterly filings available. Run document sync first."}'
        return result.model_dump_json(exclude_none=True)

    return StructuredTool.from_function(
        func=run,
        name="financial_data_extractor",
        description=DESCRIPTION,
        args_schema=FinancialToolInput,
    )
