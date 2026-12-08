# Sprint 4: Agent, guardrails, API, UI and documentation

**Goal:** chain the tools into an agent that produces a validated JSON forecast, serve it over FastAPI with MySQL logging, make the whole flow visible in a UI, and document it well enough that someone else can run it cold.

## Scope

| # | Item | Status |
|---|------|--------|
| 4.1 | Master prompt with a fixed reasoning order (numbers → transcripts ×3 → market → reconcile) | Done |
| 4.2 | LangChain `create_agent` with `ToolStrategy(ForecastLLMOutput)` structured response | Done |
| 4.3 | Tool tracer: times each call, records args and output size, streams progress events | Done |
| 4.4 | Guardrails: tool coverage with retry, number grounding, citation check, confidence cap, horizon fix | Done |
| 4.5 | `POST /api/v1/forecast` (sync), `POST /api/v1/forecast/jobs` + polling (UI) | Done |
| 4.6 | Error mapping: 422 no data, 503 LLM credentials, 502 bad model output, 500 otherwise. All logged | Done |
| 4.7 | Web UI: run panel, live agent trace, report with KPIs and charts, documents, MySQL history | Done |
| 4.8 | CLI `scripts/run_forecast.py` | Done |
| 4.9 | End-to-end test against real MySQL 8.0, plus manual checks on the running server | Done |
| 4.10 | README, ARCHITECTURE, CODEBASE, TEST_REPORT, sprint notes | Done |

## How the agent chains thoughts and tools

1. **Data check.** If the corpus is empty, sync from screener.in. If there is still nothing, refuse with a 422.
2. **Numbers first.** `financial_data_extractor(quarters=N)` returns reconciled metrics and pre-computed trends.
3. **Focused questions.** At least three `qualitative_analysis` calls (demand and outlook, margins, risks), each retrieving top-k excerpts from every quarter.
4. **Context.** `market_data()` if requested.
5. **Synthesis.** The model returns `ForecastLLMOutput`. LangChain validates it against the Pydantic schema and feeds errors back to the model.
6. **Verification.** Guardrails compare the output with what the tools actually returned and record every correction in `guardrail_events`.
7. **Assembly.** The server adds the deterministic financial snapshot, the computed trends, market context and document sources, which the LLM never writes.

## Testing the agent without an LLM

`tests/fakes.py::ScriptedChatModel` is a real `BaseChatModel` that replays tool calls. That lets the actual LangChain loop run in tests, including:

- a model that skips tools on the first attempt, so the retry is tested
- a model that states revenue as 99,999, which the guardrail corrects to 66,000
- a citation to an excerpt that was never retrieved, which gets removed

## Bugs found during the sprint

- The "agent reasoning" stage was emitted after the model was built, so a missing API key failed silently in the UI trace. The stage is now emitted first, and the failed step turns red.
- Chart.js from a CDN does not load on locked-down networks, so it is now vendored.
- Opportunities with "high" impact were drawn in the risk colour. Tones now differ for risks and opportunities.
