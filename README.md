# TCS Financial Forecasting Agent

A FastAPI service with an AI agent that reads **Tata Consultancy Services'** last few quarterly results filings, fact sheets and earnings-call transcripts, then returns a **reasoned, qualitative forecast for the next quarter as structured JSON**. Every request and every response is logged to **MySQL 8.0**. A built-in web UI shows the agent working step by step.

![Forecast report in the web UI](docs/images/ui-forecast-report.png)
<sub>Report view, rendered from the end-to-end test run (synthetic filings, scripted LLM). With your own API key the same view shows the real analysis.</sub>

---

## Contents

1. [What it does](#1-what-it-does)
2. [Architecture at a glance](#2-architecture-at-a-glance)
3. [Agent and tool design](#3-agent-and-tool-design)
4. [Setup](#4-setup)
5. [How to run](#5-how-to-run)
6. [Using the service](#6-using-the-service)
7. [Happy path and unhappy path](#7-happy-path-and-unhappy-path)
8. [Output schema](#8-output-schema)
9. [Testing](#9-testing)
10. [Usage of AI](#10-usage-of-ai)
11. [Troubleshooting](#11-troubleshooting)
12. [Project management: sprints](#12-project-management-sprints)
13. [Repository layout](#13-repository-layout)

---

## 1. What it does

| Brief requirement | Where it lives |
|-------------------|----------------|
| Find and download the last 1–2+ quarters of documents automatically | `app/ingestion/`: scrapes screener.in's *Quarterly Results → Raw PDF* links and the *Concalls* list (Transcript, PPT), downloads from BSE / tcs.com |
| **FinancialDataExtractorTool**: extract revenue, net profit, operating margin and more | `app/tools/financial_data_extractor.py` + `app/extraction/` (regex on the consolidated P&L, LLM cross-check, reconciliation) |
| **QualitativeAnalysisTool**: RAG over 2–3 transcripts for themes, sentiment, forward-looking statements | `app/tools/qualitative_analysis.py` + `app/rag/` (speaker-aware chunks, local embeddings, per-quarter retrieval, grounding) |
| *Optional* **MarketDataTool**: live stock price | `app/tools/market_data.py` (Yahoo Finance, NSE `TCS.NS`) |
| Multi-step agent that synthesises a forecast | `app/agent/`: LangChain `create_agent` with a master prompt, retries and guardrails |
| Structured JSON output | `app/schemas/forecast.py`: Pydantic schema enforced on the LLM, then verified against tool outputs |
| FastAPI endpoint, all requests and outputs logged to MySQL | `POST /api/v1/forecast`; tables `forecast_requests` and `tool_calls` |
| Stack: Python 3.10+, FastAPI, LangChain, any LLM, MySQL 8.0 | ✔ (OpenAI by default; Gemini, Claude or Groq via one `.env` line) |

---

## 2. Architecture at a glance

```mermaid
flowchart LR
    UI["Web UI / curl / CLI"] --> API["FastAPI"]
    API --> SVC["forecast_service<br/>log → run → log"]
    SVC --> DB[("MySQL 8.0")]
    SVC --> AG["ForecastAgent<br/>LangChain create_agent<br/>+ guardrails"]
    AG --> LLM["LLM provider"]
    AG --> T1["FinancialDataExtractorTool"]
    AG --> T2["QualitativeAnalysisTool"]
    AG --> T3["MarketDataTool"]
    T1 --> CORP["Document corpus<br/>PDF → text"]
    T2 --> IDX["Vector index<br/>FastEmbed + InMemoryVectorStore"] --> CORP
    T3 --> YF["Yahoo Finance"]
    CORP --> SCR["screener.in → BSE / tcs.com"]
```

**Design choices in one breath.** Numbers are parsed deterministically and only cross-checked by the LLM. Growth rates and margins are computed in Python, never by the model. Transcripts are retrieved *per quarter*, so recurring themes are visible. Every LLM claim must point to a tool output, and the server verifies that before answering. The full write-up, with sequence, data-flow and ER diagrams, is in **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**.

---

## 3. Agent and tool design

### 3.1 How the agent chains thoughts and tools

```mermaid
sequenceDiagram
    participant A as Agent (LLM)
    participant F as FinancialDataExtractor
    participant Q as QualitativeAnalysis
    participant M as MarketData
    participant G as Guardrails (server)
    A->>F: quarters=3
    F-->>A: metrics + QoQ/YoY/bps trends + validation notes
    A->>Q: "demand environment, deal pipeline, revenue outlook"
    Q-->>A: themes, sentiment, forward statements (excerpt ids)
    A->>Q: "margin levers and headwinds"
    Q-->>A: ...
    A->>Q: "risks and uncertainties"
    Q-->>A: ...
    A->>M: TCS.NS
    M-->>A: price, 1m/3m return
    A->>G: ForecastLLMOutput (schema-validated)
    G-->>A: fix numbers, drop unknown citations, cap confidence
```

1. **Numbers first.** The agent calls the extractor once to anchor on facts.
2. **Focused questions.** At least three RAG calls, each with a different lens (demand, margins, risks), each pulling excerpts from *every* quarter.
3. **Context.** The live share price, if requested.
4. **Reconcile.** Does what management *said* match what the numbers *show*? Does the LLM's sentiment match the deterministic lexicon tone? Conflicts must be stated.
5. **Structured answer.** The model ends by calling a tool shaped like `ForecastLLMOutput`. LangChain validates it, and invalid output goes back to the model.
6. **Server verification.** If the model skipped tools, it gets one retry with feedback. Numbers that drift from the extractor's values are corrected. Citations to excerpts that were never retrieved are removed. Confidence is capped when data is thin. Every correction appears in `guardrail_events`.

### 3.2 The tools

<details open>
<summary><b>FinancialDataExtractorTool</b> (<code>financial_data_extractor</code>)</summary>

**Input:** `quarters` (1–4). **Output:** `FinancialDataResult` JSON.

| Step | What happens |
|------|--------------|
| Pick the page | Scores each PDF page: "consolidated" in the header (+4), "standalone" (−4), "revenue from operations" (+2), and so on. Takes the best page plus the next one. |
| Parse rows | Matches line items (revenue, other income, employee cost, finance costs, D&A, total expenses, PBT, tax, profit for the period, EPS) and reads the **first three numeric columns**: current quarter, prior quarter, year-ago quarter. Handles `1,29,236`, `(250)`, note numbers and ₹ million vs crore. |
| Fact-sheet KPIs | Regex for operating and net margin, USD revenue, constant-currency YoY growth, headcount, attrition and deal TCV. |
| LLM pass | Only if regex left gaps: `with_structured_output(ExtractedFigures)` over the relevant pages, told to read the current-quarter consolidated column and never estimate. |
| Reconcile | Priority statement regex > fact sheet > LLM. Disagreements beyond 1% (or 1 pp for margins) keep the higher-priority value and add a warning. Every field records its method, e.g. `factsheet+computed`. |
| Derive | Operating (EBIT) margin = (revenue − (total expenses − finance costs)) / revenue, as TCS reports it. Net margin = profit / revenue. |
| Validate | Sanity bounds (profit ≤ revenue, margins −50..80%); each filing's prior-quarter column must match the previous filing. |
| Trends | QoQ and YoY growth, margin change in bps, computed in Python. |

</details>

<details open>
<summary><b>QualitativeAnalysisTool</b> (<code>qualitative_analysis</code>)</summary>

**Input:** `query` (a focused question). **Output:** `QualitativeFindings` JSON.

| Step | What happens |
|------|--------------|
| Clean | Removes lines repeated on many pages (headers and footers) and page numbers. |
| Chunk | Splits by **speaker turn** (`K Krithivasan:` …), marks *prepared remarks* vs *Q&A*, then 1,200-character chunks with 150 overlap. A chunk never mixes speakers. |
| Embed and index | FastEmbed `BAAI/bge-small-en-v1.5` (local, CPU) into LangChain `InMemoryVectorStore`, persisted under `data/index/` and rebuilt when the documents change. |
| Retrieve | **Top-4 per quarter** (configurable), so every quarter is represented. |
| Analyse | The LLM returns themes (with the quarters they appear in), sentiment (label and score), forward-looking statements, risks and opportunities. Each must cite an excerpt id like `2026-09#007`. |
| Ground | Drops items citing unknown excerpts. Forward-looking statements need ≥45% content-word overlap with their excerpt. Reports `dropped_ungrounded`. |
| Cross-check | Adds `lexicon_tone` per quarter from a small finance word list, independent of the LLM. |

</details>

<details>
<summary><b>MarketDataTool</b> (<code>market_data</code>, optional bonus)</summary>

Calls Yahoo Finance's public chart API for `TCS.NS` (one year of daily closes). Returns the price, day change, 1-month and 3-month returns and the 52-week range. If the network fails, it returns `available: false` rather than breaking the run. The prompt tells the agent to treat it as context, not evidence.

</details>

### 3.3 The master prompt

The system prompt that guides the agent's reasoning (`app/agent/prompts.py`):

```text
You are a senior equity research analyst covering Tata Consultancy Services (TCS), India's largest
IT services company. You write a reasoned QUALITATIVE forecast for the next quarter, based only on
evidence you gather with your tools.

## Tools
- financial_data_extractor: verified quarterly metrics plus pre-computed QoQ/YoY growth and margin
  changes. Every number you state must come from here.
- qualitative_analysis: RAG over earnings-call transcripts. Returns themes, sentiment, forward-looking
  statements, risks and opportunities, each tied to an excerpt id (e.g. "2026-09#007").
- market_data: live share price and recent returns. Context only, never evidence about fundamentals.

## Method (follow in order)
1. Call financial_data_extractor ONCE with the requested number of quarters. Study revenue
   momentum (QoQ, YoY, constant currency), operating and net margin direction (bps), profit growth,
   deal wins (TCV), headcount and attrition.
2. Call qualitative_analysis AT LEAST THREE times, each with a different focus:
   a) "demand environment, deal pipeline and management's revenue outlook"
   b) "operating margin levers and headwinds: wages, pricing, currency, utilisation"
   c) "risks and uncertainties: macro, client spending, tariffs, regulation, competition"
   Add more calls (e.g. AI/GenAI strategy, hiring) if the task asks for them or if gaps remain.
3. Call market_data once if market context is requested.
4. Reason before you answer:
   - Do the numbers and management's words agree? If management sounds upbeat but margins fell,
     say so explicitly.
   - Separate what management SAID (forward-looking statements) from what YOU infer.
   - Compare the LLM sentiment with the `lexicon_tone` values. Mention it if they diverge.
   - Weigh recurring themes (seen in 2+ quarters) above one-off remarks.
5. Produce the final structured forecast.

## Rules
- Never invent numbers. `latest_value` in financial_trends must be copied from the extractor output.
  If a metric is missing, set it to null and say so in analyst_notes.
- Cite sources: each risk or opportunity carries citations with an excerpt id from
  qualitative_analysis, or "financials" for figures from the extractor.
- The forecast is qualitative: direction and drivers, not a point estimate. Expected directions
  must be one of improving / stable / deteriorating / mixed.
- Set confidence to "low" if data for fewer than 2 quarters was available or the signals conflict.
- Keep summaries tight: an analyst should read the whole output in two minutes.
```

The user's task is wrapped with run context (available quarters, forecast horizon, whether market data is wanted). If the run breaks the method, this feedback is sent back for one retry:

```text
Your previous attempt did not follow the method: <problems>.
Make the missing tool calls now, then return the complete structured forecast again.
```

---

## 4. Setup

### 4.1 Prerequisites

| Need | Version | Check |
|------|---------|-------|
| Python | 3.10 – 3.13 | `python --version` |
| MySQL | 8.0 (via Docker **or** a local install) | `docker --version` or `mysql --version` |
| An LLM API key | OpenAI by default; Gemini, Anthropic and Groq also work | — |
| Internet access | screener.in, bseindia.com, tcs.com, Hugging Face (first run only), Yahoo Finance | — |

### 4.2 Get the code and install dependencies

```bash
git clone https://github.com/aditya-ag26/tcs-financial-forecase-a.git
cd tcs-financial-forecase-a

python -m venv .venv
# macOS / Linux
source .venv/bin/activate
# Windows (PowerShell)
# .venv\Scripts\Activate.ps1

pip install --upgrade pip
pip install -r requirements.txt
```

### 4.3 Start MySQL 8.0

**Option A: Docker (recommended).** One command; the credentials already match `.env.example`.

```bash
docker compose up -d mysql
docker compose ps          # wait until STATUS shows "healthy" (about 20–30 s)
```

**Option B: a MySQL 8.0 you already have.** Run this as root, then put the same values in `.env`:

```sql
CREATE DATABASE tcs_forecast CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'tcs_agent'@'%' IDENTIFIED BY 'tcs_agent_pw';
GRANT ALL PRIVILEGES ON tcs_forecast.* TO 'tcs_agent'@'%';
FLUSH PRIVILEGES;
```

You don't need to create tables. The service creates `forecast_requests` and `tool_calls` on startup. The equivalent DDL is in [`sql/schema.sql`](sql/schema.sql).

### 4.4 Configure credentials

```bash
cp .env.example .env        # Windows: copy .env.example .env
```

Open `.env` and set **one** LLM provider:

| Provider | `.env` lines | Extra install |
|----------|--------------|---------------|
| OpenAI (default) | `LLM_PROVIDER=openai`<br>`LLM_MODEL=gpt-4.1-mini`<br>`OPENAI_API_KEY=sk-...` | none |
| Google Gemini | `LLM_PROVIDER=google_genai`<br>`LLM_MODEL=gemini-2.5-flash`<br>`GOOGLE_API_KEY=...` | none |
| Anthropic | `LLM_PROVIDER=anthropic`<br>`LLM_MODEL=claude-sonnet-4-5`<br>`ANTHROPIC_API_KEY=...` | `pip install langchain-anthropic` |
| Groq | `LLM_PROVIDER=groq`<br>`LLM_MODEL=llama-3.3-70b-versatile`<br>`GROQ_API_KEY=...` | `pip install langchain-groq` |

Any model that supports tool calling works. The names above are examples; use a model your account has access to.

MySQL settings (`MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER`, `MYSQL_PASSWORD`, `MYSQL_DATABASE`) default to the Docker values. Change them only for Option B.

All settings:

| Variable | Default | Meaning |
|----------|---------|---------|
| `LLM_PROVIDER` / `LLM_MODEL` | `openai` / `gpt-4.1-mini` | Chat model for the agent and the LLM extraction pass |
| `LLM_TEMPERATURE` | `0.1` | Low temperature for repeatable analysis |
| `MYSQL_*` | see `.env.example` | Database connection |
| `DATABASE_URL` | unset | Full SQLAlchemy URL override (takes precedence over `MYSQL_*`) |
| `EMBEDDING_MODEL` | `BAAI/bge-small-en-v1.5` | FastEmbed model; `hashing` gives an offline lexical fallback |
| `RAG_K_PER_QUARTER` | `4` | Excerpts retrieved per quarter per question |
| `AGENT_MAX_ATTEMPTS` | `2` | Attempts if the agent breaks the method |
| `SCREENER_URL` / `MARKET_SYMBOL` | TCS consolidated / `TCS.NS` | Data sources |
| `LOG_LEVEL` | `INFO` | Logging verbosity |

### 4.5 Download the documents

```bash
python -m scripts.sync_documents --quarters 3
```

Expected output (exact quarters depend on the date):

```text
document                quarter   status      pages  note
transcript_2026-09      Q2 FY27   parsed      22
results_2026-09         Q2 FY27   parsed      14
factsheet_2026-09       Q2 FY27   parsed      8
transcript_2026-06      Q1 FY27   parsed      20
...
```

You can skip this step: the first forecast syncs automatically if no documents are present. If a site blocks the download, see [Troubleshooting](#11-troubleshooting). Dropping the PDFs into `data/raw/manual/` always works.

---

## 5. How to run

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

| URL | What |
|-----|------|
| http://localhost:8000/ | **Web UI**: run forecasts, watch the agent, browse documents and history |
| http://localhost:8000/docs | Swagger UI for every endpoint |
| http://localhost:8000/health | Database and LLM configuration status |

Add `--reload` during development. The first forecast downloads the ~70 MB embedding model once.

---

## 6. Using the service

### 6.1 Web UI

1. Open http://localhost:8000. The pills in the top right show MySQL, the LLM and the document status.
2. Keep or edit the task, choose the number of quarters, and click **Run forecast**.
3. The **Agent trace** fills in live: syncing, indexing, each tool call with its arguments and duration.
4. The report appears with the headline outlook, KPI tiles, revenue and margin charts, trends, management outlook, risks and opportunities with citations, the extracted snapshot with provenance, guardrail events, sources and the raw JSON.
5. **Documents** shows what was downloaded and parsed. **History** lists every request from MySQL; click a successful one to reopen it.

| Documents | History (MySQL log) |
|-----------|---------------------|
| ![documents](docs/images/ui-documents.png) | ![history](docs/images/ui-history.png) |

### 6.2 API

```bash
curl -X POST http://localhost:8000/api/v1/forecast \
  -H "Content-Type: application/json" \
  -d '{
        "task": "Analyze the financial reports and transcripts for the last three quarters and provide a qualitative forecast for the upcoming quarter. Your forecast must identify key financial trends (e.g., revenue growth, margin pressure), summarize management'"'"'s stated outlook, and highlight any significant risks or opportunities mentioned.",
        "quarters": 3,
        "include_market_data": true
      }'
```

All fields are optional; `{}` uses the brief's example task, 3 quarters and market data.

| Method | Path | Purpose |
|--------|------|---------|
| `POST` | `/api/v1/forecast` | **Primary endpoint.** Runs the agent and returns `ForecastResponse` (blocks for 1–3 min) |
| `POST` | `/api/v1/forecast/jobs` | Same, in the background; returns `request_id` (used by the UI) |
| `GET` | `/api/v1/forecast/jobs/{id}` | Live progress events and, when finished, the result |
| `GET` | `/api/v1/requests?limit=20` | Request log from MySQL |
| `GET` | `/api/v1/requests/{id}` | One logged request with its full JSON response and tool calls |
| `GET` | `/api/v1/documents` | Document corpus and status |
| `POST` | `/api/v1/documents/sync?quarters=3&refresh=false` | Discover, download and parse documents |
| `GET` | `/api/v1/documents/financials?quarters=3` | Run the FinancialDataExtractorTool alone, to inspect extraction |
| `GET` | `/health` | Liveness, DB connectivity and configured model |

| Status | When |
|--------|------|
| `200` | Forecast produced (`status: "success"`) |
| `422` | Invalid request body, **or** no documents available (`InsufficientDataError`) |
| `502` | The model failed to produce a valid structured forecast after retries |
| `503` | LLM credentials missing or rejected |
| `500` | Anything else. The error text is in the body and in MySQL |

Every outcome, success or failure, is written to `forecast_requests`.

### 6.3 Command line

```bash
python -m scripts.run_forecast --quarters 3 --out forecast.json
```

### 6.4 Inspect the MySQL log

```bash
docker exec -it tcs-forecast-mysql mysql -utcs_agent -ptcs_agent_pw tcs_forecast
```

```sql
SELECT id, created_at, status, latency_ms, llm_model FROM forecast_requests ORDER BY created_at DESC LIMIT 10;
SELECT JSON_PRETTY(response_json) FROM forecast_requests WHERE id = '<request_id>';
SELECT seq, tool_name, tool_args, duration_ms FROM tool_calls WHERE request_id = '<request_id>' ORDER BY seq;
```

---

## 7. Happy path and unhappy path

### ✅ Happy path: documents available, LLM configured

```bash
python -m scripts.sync_documents --quarters 3
uvicorn app.main:app --port 8000
curl -s -X POST localhost:8000/api/v1/forecast -H 'Content-Type: application/json' -d '{"quarters":3}'
```

What happens:

1. A `forecast_requests` row is inserted with `status=pending`.
2. The agent calls `financial_data_extractor` → `qualitative_analysis` ×3 or more → `market_data`.
3. The model returns the structured forecast. The guardrails verify it and log any corrections.
4. The row is updated to `status=success` with the full JSON, and one `tool_calls` row is added per call.
5. `HTTP 200`:

```jsonc
{
  "request_id": "70d642c9-…",
  "status": "success",
  "report": {
    "company": "Tata Consultancy Services",
    "quarters_analyzed": ["Q1 FY27", "Q2 FY27"],
    "forecast": {
      "horizon": "Q3 FY27",
      "summary": "…",
      "expected_revenue_direction": "improving",
      "expected_margin_direction": "stable",
      "confidence": "medium",
      "key_assumptions": ["…"], "watch_items": ["…"]
    },
    "financial_trends": [{"metric": "revenue", "direction": "improving", "latest_value": 66000, "unit": "INR crore", "commentary": "…"}],
    "management_outlook": {"sentiment": "cautiously_optimistic", "sentiment_score": 0.3, "recurring_themes": ["…"], "…": "…"},
    "risks": [{"description": "Currency volatility", "impact": "medium", "citations": [{"quarter": "Q2 FY27", "source": "2026-09#002"}]}],
    "opportunities": ["…"],
    "financial_snapshot": [{"label": "Q2 FY27", "revenue_cr": 66000, "operating_margin_pct": 24.1, "extraction_method": {"operating_margin_pct": "factsheet+computed"}, "…": "…"}],
    "computed_trends": [{"label": "Q2 FY27", "revenue_qoq_pct": 1.54, "revenue_yoy_pct": 6.45, "operating_margin_change_bps": 30}],
    "market_context": {"symbol": "TCS.NS", "price": "…", "return_3m_pct": "…"},
    "guardrail_events": ["corrected revenue: model said 99999.0, extractor has 66000.0"],
    "data_sources": [{"doc_type": "results", "label": "Q2 FY27", "url": "https://www.screener.in/company/source/quarter/3365/9/2026/"}]
  },
  "metadata": {"model": "openai:gpt-4.1-mini", "latency_ms": 74210, "attempts": 1, "tool_calls": ["…"]}
}
```

<sub>Figures above are from the synthetic end-to-end fixtures and are shown for shape only. They are not real TCS results.</sub>

### ❌ Unhappy paths: all verified against the running server

| Scenario | Trigger | Response | Logged to MySQL |
|----------|---------|----------|-----------------|
| **No documents** | Empty corpus and screener.in unreachable | `422`, `"InsufficientDataError: No quarterly results or fact sheets are available. Run python -m scripts.sync_documents or put PDFs in data/raw/manual/ (see README)."` | `status=failed` |
| **Missing or invalid LLM key** | `OPENAI_API_KEY` empty | `503`, `"OpenAIError: Missing credentials…"` | `status=failed` |
| **Invalid request** | `{"quarters": 9}` or a task shorter than 10 characters | `422` with field-level Pydantic errors | not logged (rejected before the handler) |
| **Model skips tools** | e.g. the model answers without calling the RAG tool | One automatic retry with feedback; if it still fails, the run is kept and the gap is listed in `guardrail_events` | `status=success`, warning recorded |
| **Model output never valid** | Structured output missing after retries | `502`, `AgentOutputError` | `status=failed` |
| **A document fails to download** | BSE returns an HTML error page | That document is `failed` in the manifest with the reason; the rest continue | — |
| **Transcript listed under the wrong quarter** | Screener links last year's transcript | Detected from the text and marked `skipped` | — |
| **Market data down** | Yahoo unreachable | `market_context.available=false`; the forecast still completes | `status=success` |

![Unhappy path in the UI](docs/images/ui-unhappy-path.png)
<sub>A failed run in the UI: the trace shows the failing step in red, and the request is logged to MySQL as failed.</sub>

---

## 8. Output schema

The LLM must return `ForecastLLMOutput`, defined in `app/schemas/forecast.py`. The server wraps it into `ForecastReport` with data the LLM never writes.

| Field | Type | Written by |
|-------|------|------------|
| `financial_trends[]` | metric, direction (`improving`/`stable`/`deteriorating`/`mixed`), latest_value, unit, commentary | LLM, with `latest_value` verified |
| `management_outlook` | summary, sentiment (5 labels), sentiment_score (−1..1), forward-looking statements, recurring themes | LLM |
| `risks[]`, `opportunities[]` | description, impact (`low`/`medium`/`high`), citations (excerpt id or `financials`) | LLM, citations verified |
| `forecast` | horizon, summary, revenue and margin outlook, expected directions, confidence, assumptions, watch items | LLM, with horizon and confidence checked |
| `analyst_notes` | caveats and data gaps | LLM |
| `financial_snapshot[]` | per-quarter metrics with `extraction_method` and `warnings` | **server (deterministic)** |
| `computed_trends[]` | QoQ / YoY %, margin change in bps | **server (deterministic)** |
| `market_context` | price, returns, 52-week range | **server (tool output)** |
| `data_sources[]` | every document used, with URL | **server** |
| `guardrail_events[]` | every correction the server made | **server** |

---

## 9. Testing

```bash
pytest -q                     # 64 passed, 1 skipped, about 2 s, no network or API key needed
```

The end-to-end test runs the full pipeline against a real MySQL 8.0 (for example the Docker one):

```bash
E2E_MYSQL_URL="mysql+pymysql://tcs_agent:tcs_agent_pw@127.0.0.1:3306/tcs_forecast" pytest -v
# 65 passed
```

The tests run the **real LangChain agent loop** with a scripted chat model (`tests/fakes.py`). That makes it possible to check that the guardrails catch a hallucinated revenue figure, an invented citation and a model that skips tools. The full inventory and the latest results are in **[docs/TEST_REPORT.md](docs/TEST_REPORT.md)**.

---

## 10. Usage of AI

### AI stack and reasoning approach

| Layer | Choice | Why |
|-------|--------|-----|
| LLM | Any tool-calling chat model via `init_chat_model` (default OpenAI `gpt-4.1-mini`) | Provider-agnostic; low temperature (0.1) for repeatable analysis |
| Agent framework | LangChain 1.x `create_agent` (LangGraph tool-calling loop) | Native tool calling plus `ToolStrategy` structured responses with validation retries |
| Function calling | 3 `StructuredTool`s with Pydantic argument schemas, plus the output schema exposed as a final tool | The model chooses tools; the schema ends the loop |
| Structured extraction | `with_structured_output(ExtractedFigures / _LLMFindings)` | Typed, validated JSON for sub-tasks |
| Embeddings | FastEmbed `BAAI/bge-small-en-v1.5` (ONNX, local) | No second API key; documents stay local |
| Vector store | LangChain `InMemoryVectorStore`, persisted to JSON | About 300 chunks; zero infrastructure |
| PDF / OCR | pdfplumber; optional pytesseract fallback for scanned pages | TCS filings are digital PDFs; OCR only if a page has no text |
| Sentiment cross-check | Finance word-list tone score | A deterministic signal to compare with the LLM |

The reasoning approach is to **anchor on numbers, then ask focused questions, then reconcile**. The LLM does the reading and the interpretation. Python does the arithmetic, the parsing of tables and the verification.

### What the AI achieves end to end

- **Data sources retrieved automatically:** from the screener.in TCS page, the quarterly results PDFs (via BSE), the earnings-call transcripts and the fact sheets for the latest N quarters, with the quarter checked against the transcript text.
- **Metrics extracted per quarter:** revenue, other income, employee cost, finance costs, D&A, total expenses, PBT, tax, net profit, EPS, operating profit and margin, net margin, employee cost %, USD revenue, CC growth, headcount, attrition and deal TCV. Each carries its provenance and any disagreement warnings, plus QoQ / YoY trends and cross-filing consistency.
- **Synthesis:** recurring themes across quarters, a sentiment label and score, verbatim-close forward-looking statements, and cited risks and opportunities, combined into a next-quarter outlook with directions, confidence, assumptions and watch items.

### Guardrails and evaluation

- **Prompting strategy:** a role-based system prompt with a numbered method, a mandatory tool sequence, an explicit "never invent numbers" rule, and a requirement to cite excerpt ids. Extraction prompts name the exact column (current quarter, consolidated) and forbid estimation.
- **Retries:** HTTP retries with backoff for downloads; LLM client retries (`LLM_MAX_RETRIES`); schema-validation errors returned to the model automatically; one method-level retry with explicit feedback if required tools were skipped.
- **Grounding checks:** regex vs fact sheet vs LLM with tolerances; sanity bounds; cross-filing consistency; excerpt-id validation; word overlap for forward-looking statements; final `latest_value` correction from the extractor; citation filtering; a confidence cap with thin data. All corrections are surfaced in `guardrail_events`.
- **Evaluation:** 65 automated tests, including adversarial scripted model outputs (a wrong number, a fake citation, skipped tools), plus an end-to-end run against MySQL 8.0 and manual API checks (see [docs/TEST_REPORT.md](docs/TEST_REPORT.md)).

### Limits and trade-offs (and mitigations)

| Limit | Mitigation |
|-------|------------|
| Screener, BSE or tcs.com may block bots or change markup | Browser headers, retries, link-based parsing that is tolerant of markup changes, a `%PDF` check, and a **manual drop folder** that always works |
| Fact-sheet layouts change every quarter | Regex is best-effort; the LLM fills gaps; reconciliation flags disagreements instead of hiding them |
| Regex row parsing assumes the first three columns are the quarterly ones | True for Ind AS quarterly filings; the cross-filing check catches violations |
| The qualitative forecast is an interpretation, not a prediction | The output separates what management *said* from what the agent *infers*; confidence is explicit; assumptions and watch items are listed |
| Word-overlap grounding can let paraphrased but unsupported claims through | A cheap first line of defence; claims are still tied to excerpt ids that a reviewer can check |
| LLM cost and latency (about 5–8 LLM calls per run) | Regex first; LLM extraction only on gaps; metrics cached per quarter; the index persisted |
| Single process, in-memory job progress | Fine for an analyst tool. `forecast_service` is the seam for a queue; final results always live in MySQL |

### How AI was used to build this project

An AI coding assistant (Claude) was used as a pair programmer: scaffolding modules, drafting parsers and tests, and writing documentation. Design decisions were reviewed by hand. These include the hybrid extraction, the per-quarter retrieval, server-side grounding, and logging before running. Every component was verified by running the test suite and exercising the live server against MySQL 8.0.

---

## 11. Troubleshooting

| Symptom | Fix |
|---------|-----|
| `/health` shows `"database": {"ok": false}` | Is MySQL running (`docker compose ps`)? Do the `.env` values match? With a local MySQL 8 the `cryptography` package must be installed (it is in `requirements.txt`). |
| `Access denied for user 'tcs_agent'` | Run the `CREATE USER` / `GRANT` statements in §4.3, or fix `MYSQL_PASSWORD` |
| Documents fail to download (`HTTP 403`, `Not a PDF`) | Open https://www.screener.in/company/TCS/consolidated/#documents in a browser. Save the latest **Quarterly results → Raw PDF**, **Concalls → Transcript** and **PPT** files into `data/raw/manual/` named `results_2026-09.pdf`, `transcript_2026-09.pdf`, `factsheet_2026-09.pdf` (quarter-end month). Then run `python -m scripts.sync_documents`. |
| A transcript shows `skipped` | Its text refers to a different quarter (a screener listing mistake). Put the correct file in `data/raw/manual/`. |
| `503 … Missing credentials` | Set the API key for your `LLM_PROVIDER` in `.env` and restart uvicorn |
| `ImportError` for a provider | `pip install langchain-anthropic` (or `-groq`, etc.) |
| The embedding model download fails (offline or firewalled) | Set `EMBEDDING_MODEL=hashing` in `.env` for a lexical fallback (lower retrieval quality) |
| Want to start fresh | Delete `data/processed`, `data/index` and `data/manifest.json`, then sync again |

---

## 12. Project management: sprints

The project was delivered in four sprints. Each has a short write-up with its scope, decisions and definition of done.

| Sprint | Theme | Notes |
|--------|-------|-------|
| 1 | Foundation: config, schemas, MySQL logging, API skeleton | [sprint-1-foundation.md](docs/sprints/sprint-1-foundation.md) |
| 2 | Document ingestion and FinancialDataExtractorTool | [sprint-2-financial-data.md](docs/sprints/sprint-2-financial-data.md) |
| 3 | QualitativeAnalysisTool (RAG) and MarketDataTool | [sprint-3-qualitative-and-market.md](docs/sprints/sprint-3-qualitative-and-market.md) |
| 4 | Agent, guardrails, API, UI, end-to-end testing, docs | [sprint-4-agent-ui-docs.md](docs/sprints/sprint-4-agent-ui-docs.md) |

The git history follows the same order (`git log --oneline`).

---

## 13. Repository layout

```text
app/
  api/          HTTP routes
  core/         settings, LLM factory, fiscal periods, logging
  schemas/      Pydantic contracts (API, financial, qualitative, forecast, market)
  db/           SQLAlchemy models + repository (MySQL)
  ingestion/    screener.in scraper, downloader, PDF text, corpus manifest
  extraction/   statement/fact-sheet parsers, LLM extraction, reconciliation, trends
  rag/          chunking, embeddings, vector index, grounded analysis, tone lexicon
  market/       Yahoo Finance client
  tools/        the three LangChain tools
  agent/        master prompt, agent loop, guardrails, tracing
  services/     request lifecycle, dependency container
  static/       web UI
scripts/        sync_documents.py, run_forecast.py
tests/          unit, API and e2e tests (+ fakes and fixtures)
docs/           architecture, test report, sprint notes, screenshots
sql/            reference DDL
```

Every file, with a one-line description, is in **[CODEBASE.md](CODEBASE.md)**.
