# Codebase map

Every file in the repository, in its exact location, with one line on what it does.
Generated and runtime folders (`data/raw/*`, `data/processed/`, `data/index/`, `.venv/`) are git-ignored and listed at the end.

```text
tcs-financial-forecase-a/
├── README.md                          # Start here: overview, setup, running, API, happy/unhappy paths, AI usage
├── CODEBASE.md                        # This file: one-line description of every file
├── requirements.txt                   # Python dependencies (API, LangChain, RAG, PDF, MySQL, tests)
├── .env.example                       # Template for LLM and MySQL credentials; copy to .env
├── .gitignore                         # Keeps secrets, virtualenvs and downloaded data out of git
├── docker-compose.yml                 # One-command MySQL 8.0 with the credentials the app expects
├── pytest.ini                         # Test discovery and warning filters
│
├── app/                               # The FastAPI application
│   ├── __init__.py                    # Marks the package
│   ├── main.py                        # App factory: routers, static UI at "/", DB init on startup
│   │
│   ├── api/                           # HTTP layer only (no business logic)
│   │   ├── __init__.py                # Marks the package
│   │   ├── routes_forecast.py         # POST /api/v1/forecast (sync) and /forecast/jobs (background + progress)
│   │   ├── routes_documents.py        # List / sync documents and inspect extracted financials
│   │   └── routes_system.py           # /health and the request-history endpoints backed by MySQL
│   │
│   ├── core/                          # Cross-cutting utilities
│   │   ├── __init__.py                # Marks the package
│   │   ├── config.py                  # Typed settings from .env (LLM, MySQL, paths, RAG knobs)
│   │   ├── llm.py                     # Builds the chat model for any provider via init_chat_model
│   │   ├── logging.py                 # Log format and noisy-library suppression
│   │   └── periods.py                 # Calendar ↔ TCS fiscal quarter maths (Sep 2026 → Q2 FY27)
│   │
│   ├── schemas/                       # Pydantic contracts
│   │   ├── __init__.py                # Marks the package
│   │   ├── api.py                     # Request/response envelopes, run metadata, document and log views
│   │   ├── financial.py               # ExtractedFigures, QuarterMetrics, TrendPoint, FinancialDataResult
│   │   ├── qualitative.py             # Themes, sentiment, forward-looking statements, risks (RAG output)
│   │   ├── market.py                  # MarketSnapshot for the live price tool
│   │   └── forecast.py                # ForecastLLMOutput (what the LLM must return) and ForecastReport
│   │
│   ├── db/                            # MySQL persistence
│   │   ├── __init__.py                # Marks the package
│   │   ├── database.py                # Engine, session scope and table creation (MySQL or SQLite for tests)
│   │   ├── models.py                  # ORM tables forecast_requests and tool_calls
│   │   └── repository.py              # log_request / log_success / log_failure / list / get
│   │
│   ├── ingestion/                     # Getting the documents
│   │   ├── __init__.py                # Marks the package
│   │   ├── models.py                  # DocumentRef: type, quarter, url, local path, status
│   │   ├── screener.py                # Parses screener.in for result PDFs, transcripts and fact sheets
│   │   ├── http.py                    # Retrying HTTP client with browser headers and a PDF magic check
│   │   ├── pdf_text.py                # pdfplumber text per page with optional OCR fallback
│   │   └── corpus.py                  # Sync pipeline, manual overrides, period checks, manifest.json
│   │
│   ├── extraction/                    # FinancialDataExtractorTool internals
│   │   ├── __init__.py                # Marks the package
│   │   ├── statement_parser.py        # Regex parser for the consolidated P&L (current, prior, year-ago columns)
│   │   ├── factsheet_parser.py        # Regex KPIs from the fact sheet (margins, TCV, headcount, attrition)
│   │   ├── llm_extractor.py           # LLM structured extraction used to fill gaps and cross-check
│   │   ├── reconcile.py               # Merges sources with priority, tolerances, sanity bounds, provenance
│   │   ├── trends.py                  # QoQ / YoY growth, bps changes and cross-filing consistency checks
│   │   └── service.py                 # Orchestrates the above per quarter, with an on-disk cache
│   │
│   ├── rag/                           # QualitativeAnalysisTool internals
│   │   ├── __init__.py                # Marks the package
│   │   ├── chunking.py                # Strips headers and footers, splits by speaker turn, tags prepared remarks vs Q&A
│   │   ├── embeddings.py              # FastEmbed local embeddings with an offline hashing fallback
│   │   ├── vector_index.py            # Persisted InMemoryVectorStore with top-k-per-quarter search
│   │   ├── analyzer.py                # LLM analysis of excerpts plus grounding (drops unsupported claims)
│   │   └── lexicon.py                 # Deterministic tone score to cross-check LLM sentiment
│   │
│   ├── market/                        # MarketDataTool internals
│   │   ├── __init__.py                # Marks the package
│   │   └── yahoo.py                   # Yahoo Finance chart API: price, 1m/3m return, 52-week range
│   │
│   ├── tools/                         # LangChain tools the agent can call
│   │   ├── __init__.py                # Marks the package
│   │   ├── financial_data_extractor.py# FinancialDataExtractorTool definition and description
│   │   ├── qualitative_analysis.py    # QualitativeAnalysisTool definition (RAG + analysis)
│   │   └── market_data.py             # MarketDataTool definition (optional bonus)
│   │
│   ├── agent/                         # The forecasting agent
│   │   ├── __init__.py                # Marks the package
│   │   ├── prompts.py                 # Master system prompt, task template, retry feedback
│   │   ├── forecast_agent.py          # create_agent loop, retries, report assembly with sources
│   │   ├── guardrails.py              # Tool coverage, number grounding, citation checks, confidence cap
│   │   └── tracing.py                 # Wraps tools to time and record each call and stream progress events
│   │
│   ├── services/                      # Application services
│   │   ├── __init__.py                # Marks the package
│   │   ├── container.py               # Builds the long-lived corpus, index and agent once per process
│   │   └── forecast_service.py        # Request lifecycle: log → run → log, error→HTTP mapping, live progress
│   │
│   └── static/                        # Web UI served at http://localhost:8000/
│       ├── index.html                 # Layout: run panel, live trace, report, documents, history tabs
│       ├── styles.css                 # Visual design (light theme, responsive)
│       ├── app.js                     # UI logic: start jobs, poll progress, render report and charts
│       └── vendor/
│           ├── chart.umd.js           # Chart.js 4.4.4, vendored so the UI works offline
│           └── chart.js.LICENSE.md    # Chart.js MIT license
│
├── scripts/                           # Command-line entry points
│   ├── __init__.py                    # Marks the package
│   ├── sync_documents.py              # Download and parse the latest TCS documents, then print a status table
│   └── run_forecast.py                # Run one forecast without the HTTP server (still logged to MySQL)
│
├── sql/
│   └── schema.sql                     # Reference MySQL 8.0 DDL plus handy queries over the logs
│
├── data/
│   └── raw/manual/README.md           # How to drop PDFs in by hand when downloads are blocked
│
├── docs/
│   ├── ARCHITECTURE.md                # Component, sequence, data-flow and ER diagrams, plus design decisions
│   ├── TEST_REPORT.md                 # Test inventory and the latest recorded results
│   ├── sprints/
│   │   ├── sprint-1-foundation.md     # Config, schemas, MySQL logging, API skeleton
│   │   ├── sprint-2-financial-data.md # Ingestion and the hybrid financial extractor
│   │   ├── sprint-3-qualitative-and-market.md  # RAG tool and market-data tool
│   │   └── sprint-4-agent-ui-docs.md  # Agent, guardrails, API, UI, end-to-end testing, docs
│   └── images/
│       ├── ui-forecast-report.png     # Screenshot: rendered forecast report
│       ├── ui-unhappy-path.png        # Screenshot: failed run with trace and error
│       ├── ui-documents.png           # Screenshot: document corpus tab
│       └── ui-history.png             # Screenshot: MySQL request log tab
│
└── tests/
    ├── __init__.py                    # Marks the package
    ├── conftest.py                    # Fresh in-memory SQLite DB and temp data dir for every test
    ├── fakes.py                       # Scripted chat model and structured-output fake (no real LLM calls)
    ├── fixtures/
    │   ├── __init__.py                # Marks the package
    │   └── samples.py                 # Synthetic filings, fact sheets, transcripts and screener HTML
    ├── test_periods.py                # Fiscal quarter mapping and transcript period checks
    ├── test_repository.py             # MySQL logging lifecycle and history endpoints
    ├── test_ingestion.py              # Screener parsing, PDF text, sync, manual files, failure handling
    ├── test_financial_extraction.py   # Statement/fact-sheet parsing, reconciliation, trends, the tool
    ├── test_qualitative_rag.py        # Chunking, retrieval per quarter, grounding, the RAG tool
    ├── test_market_data.py            # Chart parsing, graceful failure, the market tool
    ├── test_agent_and_api.py          # Agent loop, retries, guardrails, API happy and unhappy paths
    └── e2e/
        ├── __init__.py                # Marks the package
        └── test_mysql_e2e.py          # Full pipeline against a real MySQL 8.0 (needs E2E_MYSQL_URL)
```

## Created at runtime (git-ignored)

```text
.env                                   # Your credentials (copied from .env.example)
data/manifest.json                     # Which documents exist, their source URLs, status and hashes
data/raw/{results,transcript,factsheet}/YYYY-MM.pdf   # Downloaded PDFs
data/raw/manual/*.pdf                  # PDFs you added by hand
data/processed/*.txt                   # Extracted text per document
data/processed/metrics_YYYY-MM.json    # Cached reconciled metrics per quarter
data/index/*.json                      # Persisted vector index for the current corpus
```
