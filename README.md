# TestSentinel AI

AI-powered test failure triage and quality intelligence platform.

TestSentinel AI ingests automated test execution results (UFT, Selenium, API
suites), analyses each failure against its own execution history, classifies it
as a genuine functional defect, a flaky/unstable test, an environment/data
issue, or a test-script issue, explains the classification with the actual
evidence, and routes it to a human QA reviewer.

The system is **advisory**. It recommends; a person decides.

The product specification lives in [`docs/`](docs/) and is the authority for
all behaviour. Start with [`docs/01_PROBLEM_STATEMENT.md`](docs/01_PROBLEM_STATEMENT.md).

---

## Current status — Phase 1: Project Foundation

Only the foundation is implemented: configuration, logging, error handling,
the database connection layer, health/readiness endpoints, and the frontend
shell with navigation.

**No product features exist yet.** There are no entity models, no database
tables, no ingestion, no parsers, no flakiness engine, no AI analysis, and no
Jira integration. Navigation sections that are not built render an explicit
"not implemented yet" placeholder rather than mock data.

Build order is defined in
[`docs/15_IMPLEMENTATION_PLAN.md`](docs/15_IMPLEMENTATION_PLAN.md) section 7.

---

## Stack

| Layer    | Technology                    |
| -------- | ----------------------------- |
| Frontend | React 18 + TypeScript + Vite  |
| Backend  | Python 3.12 + FastAPI         |
| Database | PostgreSQL (via SQLAlchemy 2) |
| Migrations | Alembic                     |

PostgreSQL is required. The application will not start against any other
database engine and has no in-memory fallback.

---

## Prerequisites

- Python 3.12+
- Node.js 20.19+ or 22.12+
- **PostgreSQL 14+**, running locally

---

## PostgreSQL setup

PostgreSQL is not bundled and is not optional.

1. Install PostgreSQL from <https://www.postgresql.org/download/windows/> and
   note the password you set for the `postgres` superuser.
2. Create the database and an application role:

   ```sql
   -- psql -U postgres
   CREATE ROLE testsentinel WITH LOGIN PASSWORD 'choose-a-password';
   CREATE DATABASE testsentinel OWNER testsentinel;
   ```

3. Put the matching URL in `backend/.env` (see below).

Verify the connection at any time:

```bash
curl http://127.0.0.1:8000/health/ready
```

`"database": {"status": "CONNECTED"}` means it is working. Until PostgreSQL is
reachable the endpoint answers `503` and reports `UNAVAILABLE` — this is
correct, honest behaviour, not a bug.

---

## Backend

```bash
cd backend

python -m venv .venv
.venv\Scripts\activate            # Windows
# source .venv/bin/activate       # macOS / Linux

pip install -r requirements-dev.txt

cp .env.example .env              # then edit DATABASE_URL

python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Run from the `backend/` directory — `.env` is resolved relative to the working
directory.

- API docs: <http://127.0.0.1:8000/docs>
- Liveness: <http://127.0.0.1:8000/health>
- Readiness: <http://127.0.0.1:8000/health/ready>

### Tests

```bash
cd backend
.venv\Scripts\python.exe -m pytest
```

### Migrations

No migrations exist yet; the first is created in Phase 2 with the domain model.

```bash
cd backend
alembic current
alembic upgrade head
```

---

## Frontend

```bash
cd frontend

npm install
cp .env.example .env              # VITE_API_BASE_URL

npm run dev                       # http://localhost:5173
```

| Command             | Purpose                          |
| ------------------- | -------------------------------- |
| `npm run dev`       | Dev server on port 5173          |
| `npm run typecheck` | TypeScript check, no emit        |
| `npm run build`     | Typecheck + production build     |
| `npm run preview`   | Serve the production build       |

The frontend port is fixed at 5173 so it always matches the backend's
`CORS_ALLOWED_ORIGINS`. If you change one, change the other.

---

## Configuration

Every setting is an environment variable. Templates:
[`backend/.env.example`](backend/.env.example) and
[`frontend/.env.example`](frontend/.env.example). Neither `.env` is committed.

### Backend

| Variable | Required | Purpose |
| -------- | -------- | ------- |
| `DATABASE_URL` | **yes** | PostgreSQL URL. Must use `postgresql://` or `postgresql+psycopg://`. |
| `DATABASE_CONNECT_TIMEOUT_SECONDS` | no | Connection timeout, default `5`. |
| `APP_ENV` | no | `development` \| `testing` \| `demo` \| `production`. |
| `DEBUG` | no | Include internal error detail in responses. Must be false in production. |
| `DEMO_MODE` | no | Reserved; demo seeding is not implemented yet. |
| `LOG_LEVEL` | no | `DEBUG`…`CRITICAL`, default `INFO`. |
| `BACKEND_HOST` / `BACKEND_PORT` | no | Bind address. |
| `CORS_ALLOWED_ORIGINS` | no | Comma-separated origins. Wildcard rejected in production. |
| `AI_PROVIDER` / `AI_MODEL` | for AI analysis | `anthropic`, `openai` or `gemini`, and the model (Anthropic default `claude-opus-5-5`). |
| `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` / `GEMINI_API_KEY` | for AI analysis | Only the one matching `AI_PROVIDER`. Never logged or returned. An Anthropic key comes from the Anthropic Console; a Claude.ai / Claude Pro subscription does not provide one. |
| `AI_REQUEST_TIMEOUT_SECONDS` / `AI_MAX_OUTPUT_TOKENS` | no | Defaults 90 and 16000. The token limit covers the model's reasoning plus its answer. |
| `JIRA_BASE_URL` / `JIRA_PROJECT_KEY` | for Jira submission | Site address (e.g. `https://your-domain.atlassian.net`) and project key. |
| `JIRA_USER_EMAIL` / `JIRA_API_TOKEN` | for Jira submission | Jira Cloud account email and API token. The token is never logged or returned. |
| `JIRA_ISSUE_TYPE` | no | Default `Bug`; must exist in the project. Submission is blocked while `DEMO_MODE=true`. |

Startup fails with an actionable message when `DATABASE_URL` is missing or is
not a PostgreSQL URL, and when a production environment enables `DEBUG`,
`DEMO_MODE`, or wildcard CORS.

### Frontend

| Variable | Purpose |
| -------- | ------- |
| `VITE_API_BASE_URL` | Backend base URL, e.g. `http://127.0.0.1:8000`. |

Anything prefixed `VITE_` is embedded in the browser bundle and is publicly
readable. **No secret belongs in frontend configuration** — no AI key, no Jira
credential, no database password.

---

## Project layout

```
backend/
  app/
    main.py            application factory, startup, CORS, routes
    core/
      config.py        typed settings + startup validation
      logging.py       structured JSON logs + secret redaction
      errors.py        standard error envelope and handlers
    db/
      session.py       engine, sessions, connection check
    api/v1/
      health.py        liveness + readiness
      router.py        /api/v1 aggregator (feature routes added per phase)
  alembic/             migration environment (no migrations yet)
  tests/               pytest suite

frontend/
  src/
    app/               shell, navigation, routes
    components/        shared UI primitives and state blocks
    pages/             route screens
    services/          centralised API client and config

docs/                  the product specification (17 documents)
```

---

## Working principles

These are enforced throughout, and come from
[`docs/16_CLAUDE_DEVELOPMENT_RULES.md`](docs/16_CLAUDE_DEVELOPMENT_RULES.md):

- **Nothing is fabricated.** No invented metrics, evidence, history, or
  integration status. Missing data is shown as missing.
- **The backend owns business rules.** Human approval, state transitions,
  validation, and authorization are enforced server-side, never by the UI or
  by an LLM.
- **Deterministic metrics are computed in code.** The LLM never calculates
  flakiness or any other number the product treats as fact.
- **Source evidence is immutable.** Analyses and human decisions are stored
  alongside the original artifacts, never over them.
- **An integration is only "connected" once verified.** Configuration presence
  is reported as configured, not connected.
- **Uploaded files are untrusted.** They are parsed, never executed, and their
  contents are never treated as instructions.
