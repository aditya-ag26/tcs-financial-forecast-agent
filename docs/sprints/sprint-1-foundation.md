# Sprint 1: Foundation

**Goal:** a running FastAPI service with configuration, a typed output contract and MySQL request logging, before any AI work starts.

## Scope

| # | Item | Status |
|---|------|--------|
| 1.1 | Settings from `.env` via `pydantic-settings` (LLM, MySQL, data paths) | Done |
| 1.2 | Fiscal-period helpers: calendar quarter to TCS fiscal label (Sep 2026 is Q2 FY27) | Done |
| 1.3 | Pydantic schemas for the forecast JSON (`ForecastLLMOutput`, `ForecastReport`) | Done |
| 1.4 | SQLAlchemy models `forecast_requests` and `tool_calls`, plus reference DDL in `sql/schema.sql` | Done |
| 1.5 | Repository layer: log the request *before* work starts, then mark success or failure | Done |
| 1.6 | `docker-compose.yml` with MySQL 8.0 and a healthcheck | Done |
| 1.7 | `/health`, `GET /api/v1/requests`, `GET /api/v1/requests/{id}` | Done |
| 1.8 | Unit tests on SQLite in memory | Done (17 passing) |

## Design decisions

- **Log first, then work.** A row with `status=pending` is written as soon as a request arrives. A crash mid-run still leaves a trace, and the row is then updated to `success` or `failed`.
- **Schema-first.** The output contract was fixed in this sprint. Later sprints build tools that fill it, so the shape the LLM must produce never drifted.
- **SQLite for tests, MySQL for runtime.** The same models work on both. `DATABASE_URL` overrides the MySQL settings, and the test suite needs no Docker.
- **The service starts even if MySQL is down.** `/health` reports `degraded`, which beats a crash loop when someone is setting it up for the first time.

## Definition of done

- `pytest` is green.
- `uvicorn app.main:app` starts and `/health` returns `database.ok = true` against the compose MySQL.
