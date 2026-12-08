# Test Report

**Run date:** 8 Dec 2026 · **Python** 3.13 · **pytest** 9.1 · **MySQL** 8.0.46 (Ubuntu package, for the e2e test)
**Result:** 65 passed, 0 failed, 0 skipped (2.1 s)

```bash
# Unit + API tests (no network, no LLM, SQLite in memory)
pytest -q
# => 64 passed, 1 skipped   (the e2e test skips without a MySQL URL)

# Including the end-to-end test against a real MySQL 8.0
E2E_MYSQL_URL="mysql+pymysql://tcs_agent:tcs_agent_pw@127.0.0.1:3306/tcs_forecast" pytest -v
# => 65 passed
```

## What is real and what is faked

| Component | In unit tests | In the e2e test | In a live run |
|-----------|---------------|-----------------|---------------|
| HTTP API (FastAPI) | real (TestClient) | real (TestClient) | real (uvicorn) |
| Database | SQLite in memory | **real MySQL 8.0** | MySQL 8.0 |
| PDF parsing | real pdfplumber on generated PDFs | real pdfplumber on generated PDFs | real filings |
| Statement / fact-sheet parsers | real, on synthetic TCS-shaped text | real | real |
| Embeddings | hashing embedder | hashing embedder | FastEmbed bge-small |
| LangChain agent loop | **real `create_agent`**, scripted model | real `create_agent`, scripted model | real LLM |
| LLM responses | scripted (`tests/fakes.py`) | scripted | OpenAI / Gemini / ... |
| screener.in / BSE / Yahoo | mocked | mocked (manual-file path) | real |

The scripted model sends the same tool calls a real model would, including a deliberately wrong revenue figure and a made-up citation. That is how the guardrails get tested.

## Coverage by area

| Area | Tests | What is checked |
|------|------:|-----------------|
| Fiscal periods | 13 | Quarter labels, year roll-over, concall-month mapping, catching a stale transcript |
| MySQL logging and history API | 4 | pending → success/failed lifecycle, tool-call rows, 404s |
| Ingestion | 8 | Screener parsing, duplicate concall entries, PDF text, manual fallback, failed downloads recorded |
| Financial extraction | 16 | Indian number formats, consolidated over standalone, ₹ million→crore, KPI regexes, reconciliation and disagreement warnings, sanity bounds, trends, caching, the tool |
| Qualitative RAG | 11 | Speaker turns, header stripping, per-quarter retrieval, index persistence, grounding drops invented claims, the tool |
| Market data | 3 | Return and range maths, graceful network failure, the tool |
| Agent and API | 9 | Happy path with guardrail corrections, retry when tools are skipped, no-data refusal, schema enum validation, HTTP 200/422 and MySQL logging, background job progress |
| End to end (MySQL) | 1 | Sync → extract → agent → MySQL row and `tool_calls`, read back with `JSON_EXTRACT` |

## Manual checks against the running server (uvicorn + MySQL 8.0)

| # | Scenario | Request | Result |
|---|----------|---------|--------|
| 1 | Health | `GET /health` | `200 {"status":"ok","database":{"ok":true}}` |
| 2 | **Unhappy:** no documents and screener unreachable | `POST /api/v1/forecast` | `422`, `InsufficientDataError`, logged as `failed` |
| 3 | **Unhappy:** invalid payload | `POST /api/v1/forecast {"quarters":9}` | `422` Pydantic validation error |
| 4 | Sync from manual PDFs | `POST /api/v1/documents/sync?quarters=2` | 6 documents `parsed` |
| 5 | Extraction only | `GET /api/v1/documents/financials?quarters=2` | Q1 FY27 ₹65,000 cr / 23.8%, Q2 FY27 ₹66,000 cr / 24.1%, both `factsheet+computed`; cross-filing check "matches" |
| 6 | **Unhappy:** no LLM API key | `POST /api/v1/forecast` | `503`, `OpenAIError: Missing credentials`, logged as `failed` |
| 7 | UI | open `/`, run, Documents, History, open a past run | All states render (see `docs/images/`) |

A live run with real TCS filings and a real LLM can't be done from the build sandbox: it has no LLM key, and outbound access to screener.in and BSE is blocked. Use the README's *How to run* section on your machine for that step.

## Full test list

| File | Test | Result |
|------|------|--------|
| `e2e/test_mysql_e2e.py` | `test_full_pipeline_against_mysql` | ✅ pass |
| `test_agent_and_api.py` | `test_agent_happy_path_grounds_output` | ✅ pass |
| `test_agent_and_api.py` | `test_agent_retries_when_tools_are_skipped` | ✅ pass |
| `test_agent_and_api.py` | `test_agent_refuses_without_documents` | ✅ pass |
| `test_agent_and_api.py` | `test_guardrail_coverage_rules` | ✅ pass |
| `test_agent_and_api.py` | `test_llm_output_schema_rejects_bad_enum` | ✅ pass |
| `test_agent_and_api.py` | `test_api_happy_path_logs_request_and_output` | ✅ pass |
| `test_agent_and_api.py` | `test_api_unhappy_path_no_documents_is_422_and_logged` | ✅ pass |
| `test_agent_and_api.py` | `test_api_validation_error_for_bad_payload` | ✅ pass |
| `test_agent_and_api.py` | `test_api_background_job_reports_progress` | ✅ pass |
| `test_financial_extraction.py` | `test_parse_number_handles_indian_grouping_and_brackets[1,31,000-131000]` | ✅ pass |
| `test_financial_extraction.py` | `test_parse_number_handles_indian_grouping_and_brackets[(250)--250]` | ✅ pass |
| `test_financial_extraction.py` | `test_parse_number_handles_indian_grouping_and_brackets[34.55-34.55]` | ✅ pass |
| `test_financial_extraction.py` | `test_parse_number_handles_indian_grouping_and_brackets[-12--12]` | ✅ pass |
| `test_financial_extraction.py` | `test_unit_scale_detection` | ✅ pass |
| `test_financial_extraction.py` | `test_statement_parser_reads_three_quarter_columns` | ✅ pass |
| `test_financial_extraction.py` | `test_statement_parser_prefers_consolidated_over_standalone` | ✅ pass |
| `test_financial_extraction.py` | `test_statement_parser_converts_million_to_crore` | ✅ pass |
| `test_financial_extraction.py` | `test_factsheet_parser` | ✅ pass |
| `test_financial_extraction.py` | `test_reconcile_computes_margins_and_records_agreement` | ✅ pass |
| `test_financial_extraction.py` | `test_reconcile_flags_llm_disagreement_and_keeps_regex` | ✅ pass |
| `test_financial_extraction.py` | `test_reconcile_falls_back_to_llm_when_regex_missing` | ✅ pass |
| `test_financial_extraction.py` | `test_sanity_checks_discard_impossible_values` | ✅ pass |
| `test_financial_extraction.py` | `test_trends_and_cross_document_check` | ✅ pass |
| `test_financial_extraction.py` | `test_service_end_to_end_without_llm_and_caches` | ✅ pass |
| `test_financial_extraction.py` | `test_tool_reports_empty_corpus` | ✅ pass |
| `test_ingestion.py` | `test_screener_parsing_finds_results_transcripts_factsheets` | ✅ pass |
| `test_ingestion.py` | `test_duplicate_concall_entry_keeps_first` | ✅ pass |
| `test_ingestion.py` | `test_pdf_text_extraction` | ✅ pass |
| `test_ingestion.py` | `test_sync_uses_manual_files_when_screener_unreachable` | ✅ pass |
| `test_ingestion.py` | `test_sync_skips_transcript_whose_text_is_for_another_quarter` | ✅ pass |
| `test_ingestion.py` | `test_failed_download_is_recorded_not_raised` | ✅ pass |
| `test_ingestion.py` | `test_manual_files_with_bad_names_are_ignored[random.pdf]` | ✅ pass |
| `test_ingestion.py` | `test_manual_files_with_bad_names_are_ignored[results_26-09.pdf]` | ✅ pass |
| `test_market_data.py` | `test_parse_chart_computes_returns_and_range` | ✅ pass |
| `test_market_data.py` | `test_fetch_snapshot_degrades_gracefully` | ✅ pass |
| `test_market_data.py` | `test_market_tool_reports_to_sink` | ✅ pass |
| `test_periods.py` | `test_fiscal_labels[2026-9-Q2 FY27]` | ✅ pass |
| `test_periods.py` | `test_fiscal_labels[2026-6-Q1 FY27]` | ✅ pass |
| `test_periods.py` | `test_fiscal_labels[2026-3-Q4 FY26]` | ✅ pass |
| `test_periods.py` | `test_fiscal_labels[2025-12-Q3 FY26]` | ✅ pass |
| `test_periods.py` | `test_shift_crosses_year_boundary` | ✅ pass |
| `test_periods.py` | `test_invalid_quarter_month` | ✅ pass |
| `test_periods.py` | `test_parse_month_year` | ✅ pass |
| `test_periods.py` | `test_concall_month_maps_to_previous_quarter[call0-expected0]` | ✅ pass |
| `test_periods.py` | `test_concall_month_maps_to_previous_quarter[call1-expected1]` | ✅ pass |
| `test_periods.py` | `test_concall_month_maps_to_previous_quarter[call2-expected2]` | ✅ pass |
| `test_periods.py` | `test_concall_month_maps_to_previous_quarter[call3-expected3]` | ✅ pass |
| `test_periods.py` | `test_mentioned_periods_formats` | ✅ pass |
| `test_periods.py` | `test_verify_period_detects_stale_transcript` | ✅ pass |
| `test_qualitative_rag.py` | `test_split_turns_attributes_speakers_and_sections` | ✅ pass |
| `test_qualitative_rag.py` | `test_strip_boilerplate_removes_repeated_headers_and_page_numbers` | ✅ pass |
| `test_qualitative_rag.py` | `test_chunks_carry_metadata_and_never_mix_speakers` | ✅ pass |
| `test_qualitative_rag.py` | `test_index_search_returns_hits_from_every_quarter` | ✅ pass |
| `test_qualitative_rag.py` | `test_index_is_persisted_and_reloaded` | ✅ pass |
| `test_qualitative_rag.py` | `test_build_embeddings_hashing_mode` | ✅ pass |
| `test_qualitative_rag.py` | `test_lexicon_tone` | ✅ pass |
| `test_qualitative_rag.py` | `test_overlap_ratio` | ✅ pass |
| `test_qualitative_rag.py` | `test_analyze_grounds_llm_output` | ✅ pass |
| `test_qualitative_rag.py` | `test_qualitative_tool_end_to_end` | ✅ pass |
| `test_qualitative_rag.py` | `test_qualitative_tool_without_transcripts` | ✅ pass |
| `test_repository.py` | `test_request_lifecycle_success` | ✅ pass |
| `test_repository.py` | `test_request_lifecycle_failure_is_logged` | ✅ pass |
| `test_repository.py` | `test_list_requests_newest_first` | ✅ pass |
| `test_repository.py` | `test_health_and_history_endpoints` | ✅ pass |
