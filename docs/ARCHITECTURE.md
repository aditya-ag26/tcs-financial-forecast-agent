# System Architecture

This document explains how the TCS Forecast Agent is put together: the components, how a request moves through them, and why the design looks the way it does. For setup, see the [README](../README.md). For a file-by-file map, see [CODEBASE.md](../CODEBASE.md).

## 1. Component view

```mermaid
flowchart LR
    subgraph Client
        UI["Web UI<br/>app/static"]
        CURL["curl / Swagger / CLI"]
    end

    subgraph API["FastAPI service (app/)"]
        R1["routes_forecast<br/>POST /api/v1/forecast<br/>POST /api/v1/forecast/jobs"]
        R2["routes_documents<br/>/api/v1/documents"]
        R3["routes_system<br/>/health, /api/v1/requests"]
        SVC["forecast_service<br/>log → run → log"]
        AG["ForecastAgent<br/>LangChain create_agent<br/>+ guardrails"]
    end

    subgraph Tools["Agent tools"]
        T1["FinancialDataExtractorTool"]
        T2["QualitativeAnalysisTool (RAG)"]
        T3["MarketDataTool"]
    end

    subgraph Data["Data layer"]
        CORP["DocumentCorpus<br/>manifest + PDFs + text"]
        IDX["TranscriptIndex<br/>InMemoryVectorStore<br/>FastEmbed bge-small"]
        DB[("MySQL 8.0<br/>forecast_requests<br/>tool_calls")]
    end

    subgraph External
        SCR["screener.in"]
        BSE["BSE / tcs.com PDFs"]
        YF["Yahoo Finance"]
        LLM["LLM provider<br/>(OpenAI / Gemini / ...)"]
    end

    UI --> R1 & R2 & R3
    CURL --> R1 & R2 & R3
    R1 --> SVC --> AG
    SVC --> DB
    R3 --> DB
    R2 --> CORP
    AG --> T1 & T2 & T3
    AG --> LLM
    T1 --> CORP
    T1 -. gap filling .-> LLM
    T2 --> IDX --> CORP
    T2 --> LLM
    T3 --> YF
    CORP --> SCR & BSE
```

| Layer | Responsibility | Key modules |
|-------|----------------|-------------|
| API | HTTP contract, validation, status codes, static UI | `app/main.py`, `app/api/*` |
| Service | Request lifecycle: write the log row, run the agent, write the result, track progress | `app/services/forecast_service.py` |
| Agent | Tool-calling loop, structured output, retries, guardrails, report assembly | `app/agent/*` |
| Tools | Purpose-built capabilities exposed to the LLM | `app/tools/*` |
| Domain | Parsing, reconciliation, RAG, market data. Plain Python, testable without an LLM | `app/extraction/*`, `app/rag/*`, `app/market/*` |
| Data | Documents on disk, vector index, MySQL | `app/ingestion/*`, `app/db/*` |

The tools are thin adapters. The logic lives in the domain layer, so every parser and check can be unit-tested without an agent or a network.

## 2. Request sequence (happy path)

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant API as FastAPI
    participant S as forecast_service
    participant DB as MySQL
    participant A as ForecastAgent
    participant L as LLM
    participant F as FinancialDataExtractor
    participant Q as QualitativeAnalysis
    participant M as MarketData

    C->>API: POST /api/v1/forecast {task, quarters}
    API->>S: run_forecast()
    S->>DB: INSERT forecast_requests (status=pending)
    S->>A: run(request)
    A->>A: corpus ready? (else sync from screener.in)
    A->>L: system prompt + task + available quarters
    L-->>A: tool_call financial_data_extractor(quarters=3)
    A->>F: parse statements + fact sheets, reconcile, trends
    F-->>A: metrics JSON (with provenance)
    loop 3+ focused questions
        L-->>A: tool_call qualitative_analysis(query)
        A->>Q: retrieve top-k per quarter → LLM analysis → grounding
        Q-->>A: themes, sentiment, forward statements (with excerpt ids)
    end
    L-->>A: tool_call market_data()
    A->>M: Yahoo chart API
    M-->>A: price, returns, 52-week range
    L-->>A: ForecastLLMOutput (structured response)
    A->>A: guardrails: tool coverage, number grounding,<br/>citation check, confidence cap, horizon fix
    A-->>S: ForecastReport + tool trace
    S->>DB: UPDATE status=success, response_json; INSERT tool_calls
    S-->>API: ForecastResponse
    API-->>C: 200 JSON
```

If the agent skips required tools or returns no structured output, it gets one retry with explicit feedback (`RETRY_FEEDBACK`). Every failure is written to MySQL with `status=failed` and the error text before the API answers.

## 3. Data pipeline

```mermaid
flowchart TB
    S["screener.in company page"] -->|"Raw PDF links<br/>/company/source/quarter/.."| R["results_YYYY-MM.pdf"]
    S -->|"Concalls: Transcript"| T["transcript_YYYY-MM.pdf"]
    S -->|"Concalls: PPT"| FS["factsheet_YYYY-MM.pdf"]
    MAN["data/raw/manual/*.pdf<br/>(overrides)"] --> X
    R & T & FS --> X["pdfplumber text<br/>(+ optional OCR)"]
    X --> CHK{"transcript period<br/>matches?"}
    CHK -- no --> SKIP["status=skipped"]
    CHK -- yes --> TXT["data/processed/*.txt<br/>manifest.json"]

    TXT --> SP["statement_parser<br/>consolidated P&L, 3 columns"]
    TXT --> FP["factsheet_parser<br/>KPIs"]
    SP & FP -->|gaps only| LX["LLM extraction<br/>with_structured_output"]
    SP & FP & LX --> REC["reconcile<br/>priority + tolerance + sanity"]
    REC --> TR["trends + cross-filing checks"]

    TXT --> CH["speaker-aware chunks"]
    CH --> EMB["FastEmbed embeddings"]
    EMB --> VS["InMemoryVectorStore<br/>persisted per corpus fingerprint"]
```

### Fiscal periods

All documents are keyed by **quarter-end month** (`2026-09`) and labelled with TCS's fiscal quarter (`Q2 FY27`). Concall entries on screener are dated by call month, so an October call maps to the September quarter (`period_for_concall_month`).

## 4. The agent

- **Framework:** LangChain 1.x `create_agent`, a LangGraph-backed tool-calling loop, with `response_format=ToolStrategy(ForecastLLMOutput)`. The model ends the loop by calling a schema-shaped tool, which LangChain validates with Pydantic. Invalid output goes back to the model with the validation error (`handle_errors=True`).
- **Provider-agnostic:** `init_chat_model(LLM_MODEL, model_provider=LLM_PROVIDER)` in `app/core/llm.py`. Switching to Gemini, Claude or Groq is an `.env` change plus the matching `langchain-*` package.
- **Reasoning chain:** the master prompt (`app/agent/prompts.py`) fixes the order. First the numbers, then three or more focused transcript questions, then market context, then reconcile what management said with what the numbers show.
- **Determinism where it matters:** growth rates, bps changes and margins are computed in Python (`extraction/trends.py`). The LLM interprets; it never does arithmetic.

### Guardrails

| Stage | Guardrail | Module |
|-------|-----------|--------|
| Input | Pydantic validation of the request (quarters 1–4, task length) | `schemas/api.py` |
| Extraction | Regex first, LLM only for gaps; ±1% / ±1 pp agreement check; sanity bounds | `extraction/reconcile.py` |
| Extraction | The prior-quarter column in filing N must match filing N-1 | `extraction/trends.py` |
| Ingestion | `%PDF` magic check; transcript text must name the expected quarter | `ingestion/http.py`, `ingestion/corpus.py` |
| RAG | Drop themes and signals citing unknown excerpts; forward statements need ≥45% word overlap with their excerpt | `rag/analyzer.py` |
| RAG | Lexicon tone per quarter as an independent check on the LLM's sentiment | `rag/lexicon.py` |
| Agent | Must call the extractor once and the RAG tool at least twice, or it retries with feedback | `agent/guardrails.py` |
| Output | Schema-validated structured output (enums, ranges) | `schemas/forecast.py` |
| Output | `latest_value` overwritten with the extractor's figure if the model drifts >1% | `agent/guardrails.py` |
| Output | Citations to excerpts the agent never retrieved are removed | `agent/guardrails.py` |
| Output | Confidence capped to `low` with fewer than 2 quarters of data; horizon forced to the next quarter | `agent/guardrails.py`, `forecast_agent.py` |

Every correction is reported in `report.guardrail_events`, so nothing is silently rewritten.

## 5. Persistence

```mermaid
erDiagram
    forecast_requests ||--o{ tool_calls : has
    forecast_requests {
        varchar36 id PK
        datetime created_at
        datetime completed_at
        varchar endpoint
        longtext task
        json request_payload
        varchar status "pending | success | failed"
        json response_json "full ForecastResponse"
        longtext error
        varchar llm_model
        int latency_ms
    }
    tool_calls {
        int id PK
        varchar36 request_id FK
        int seq
        varchar tool_name
        json tool_args
        int output_chars
        int duration_ms
        text error
    }
```

- The request row is written **before** any work starts, so a crash still leaves evidence.
- `response_json` holds the exact JSON returned to the client. `JSON_EXTRACT` works on it directly (see `sql/schema.sql`).
- Tables are created at startup by SQLAlchemy. `sql/schema.sql` is the equivalent DDL.

## 6. Design decisions and trade-offs

| Decision | Alternative | Why |
|----------|-------------|-----|
| Hybrid regex + LLM extraction | LLM-only | LLMs mix up the current, prior and year-ago columns in dense tables. Regex is exact when it matches; the LLM covers layout drift. |
| In-memory vector store, persisted | Chroma / FAISS / pgvector | About 300 chunks need no extra service, and reviewers have one less thing to install. The store is wrapped by `TranscriptIndex`, so a swap touches one file. |
| Local FastEmbed embeddings | OpenAI embeddings | One API key fewer, nothing sent out for embedding, works with any chat provider. |
| Retrieval of top-k per quarter | Global top-k | Needed to see whether a theme *recurs* across quarters. |
| Background job endpoint + polling | WebSockets / SSE | Simple, proxy-friendly, and it still shows each tool call live in the UI. The synchronous endpoint remains the primary API. |
| One Python process | Celery / queue | The scope is a single analyst tool. The service layer is the seam to move to a queue later. |
| Vanilla JS UI served by FastAPI | React SPA | No Node build step for reviewers; Chart.js is vendored so it also works offline. |

## 7. Extending

- **Another company:** set `SCREENER_URL`, `COMPANY_NAME` and `MARKET_SYMBOL`. The statement parser targets Ind AS consolidated statements, which all Indian listed companies use.
- **Another vector database:** implement `ensure()`, `search()`, `quarters()` and `chunks` in a new class next to `rag/vector_index.py`.
- **Another tool:** write a builder returning a `StructuredTool` in `app/tools/`, add it in `ForecastAgent._tools`, and describe when to use it in the master prompt.
