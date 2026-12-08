# Sprint 2: Document ingestion and FinancialDataExtractorTool

**Goal:** find and download TCS's last quarters of filings on its own, and turn them into numbers we can trust.

## Scope

| # | Item | Status |
|---|------|--------|
| 2.1 | Screener.in scraper: quarterly "Raw PDF" links and the Concalls list (Transcript, PPT) | Done |
| 2.2 | Downloader with browser headers, retries and a `%PDF` magic-byte check (BSE serves HTML error pages with HTTP 200) | Done |
| 2.3 | PDF to text with pdfplumber; OCR fallback through pytesseract if it is installed | Done |
| 2.4 | Manifest (`data/manifest.json`) and a manual-drop folder that overrides downloads | Done |
| 2.5 | Period checks: concall month maps to the quarter it covers, and a transcript whose text names a different quarter is skipped | Done |
| 2.6 | Statement parser: consolidated P&L, three comparable columns, Indian digit grouping, ₹ million vs crore | Done |
| 2.7 | Fact-sheet KPI parser: margins, USD revenue, CC growth, headcount, attrition, TCV | Done |
| 2.8 | LLM extraction pass (`with_structured_output`), called only when regex leaves gaps | Done |
| 2.9 | Reconciliation with source priority, tolerance checks, sanity bounds and per-field provenance | Done |
| 2.10 | Deterministic QoQ / YoY / bps trend maths and cross-filing consistency checks | Done |
| 2.11 | `financial_data_extractor` LangChain tool and `scripts/sync_documents.py` | Done |
| 2.12 | Tests: 24 new, 41 in total | Done |

## Why a hybrid extractor

An LLM reading a financial table can transpose columns: it reports the year-ago figure as the current one, or picks the standalone statement. A regex parser misses figures as soon as the layout shifts. So each one checks the other:

```
statement regex ─┐
fact-sheet regex ├─► reconcile ─► QuarterMetrics (value + method + warnings)
LLM extraction  ─┘        │
                          └─ disagreement > 1% (or 1 pp) → keep higher-priority source, log a warning
```

Every number in the output says where it came from (`extraction_method`), for example `"operating_margin_pct": "factsheet+computed"`. That means two independent sources agreed.

## Things found along the way

- Screener's Concalls list sometimes has **two entries for the same month**, one of which links last year's transcript. The scraper keeps the first, and the period check catches the other if it ever wins.
- TCS reports operating margin **before other income**, so EBIT is computed as `revenue − (total expenses − finance costs)`. Using `profit before tax` would overstate it by roughly 1.5 pp.
- Each filing restates the prior quarter. Comparing that column with the previous filing is a cheap check against parse errors.
