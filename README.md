# SQL Copilot

Ask a business database questions in plain English. A LangGraph agent writes safe SQL, runs it read-only, repairs its own errors, asks a human before running expensive queries, and answers with a table and a chart. Measured on 175 test questions.

[![ci](https://github.com/khamidov17/sql-copilot/actions/workflows/ci.yml/badge.svg)](https://github.com/khamidov17/sql-copilot/actions/workflows/ci.yml)
![python](https://img.shields.io/badge/python-3.12-blue)
![license](https://img.shields.io/badge/license-MIT-green)

![Demo: a question answered with SQL, table and chart](docs/img/demo.gif)

| Answer with table and chart | Approval before an expensive query |
| --- | --- |
| ![answer](docs/img/answer.png) | ![approval](docs/img/approval.png) |

The UI also ships a dark theme (`docs/img/answer-dark.png`), a collapsible schema browser built from the table and column comments, and a per-turn node timeline with token and cost accounting.

## How it works

```mermaid
flowchart TD
    Q([Question]) --> route
    route -->|needs_clarification / out_of_scope / unsafe| R([Short reply])
    route -->|answerable| select_schema
    select_schema --> generate_sql
    generate_sql --> validate
    validate -->|"error (max 2 repairs)"| generate_sql
    validate --> cost_check
    cost_check -->|"EXPLAIN cost > APPROVAL_COST"| approval{{"interrupt: human approves?"}}
    approval -->|reject| R
    approval -->|approve| execute
    cost_check -->|cheap| execute
    cost_check -->|"plan error"| generate_sql
    execute -->|"DB error (shares repair budget)"| generate_sql
    execute --> answer
    validate -->|repairs exhausted| fail
    execute -->|repairs exhausted| fail
    answer --> A([Answer + table + chart])
    fail --> A
```

- **route** classifies the question: answerable, needs clarification, out of scope, or unsafe.
- **select_schema** picks the relevant tables from the catalog (table and column comments are the schema docs).
- **generate_sql** writes one query from the selected schema and the conversation, so follow-ups like "now only March" rewrite the previous query.
- **validate** is pure code (`safety.py`, sqlglot): one statement, SELECT/WITH only, no DML/DDL, no denylisted functions, no system catalogs, only allow-listed `app.*` tables, `LIMIT 500` added when missing.
- **cost_check** runs `EXPLAIN (FORMAT JSON)` and pauses the graph with a LangGraph `interrupt()` when the estimated cost is above `APPROVAL_COST`. The UI shows an approval card; the run resumes on Approve or Reject.
- **execute** runs as `copilot_ro`, a Postgres role with `SELECT` on schema `app` only, `default_transaction_read_only=on` and a 5 s statement timeout.
- **answer** writes a short answer that cites numbers from the result and optionally picks a bar, line or pie chart.

Conversations are checkpointed in Postgres (`thread_id` = conversation id), so a pending approval survives a page reload or a server restart.

## Quickstart

```bash
git clone https://github.com/khamidov17/sql-copilot && cd sql-copilot
cp .env.example .env        # set LLM_PROVIDER and the matching API key (no key? see "Local development" below and use LLM_PROVIDER=claude_cli)
docker compose up --build   # Postgres 16 + API + built UI; seeds the Relay database on first start
open http://localhost:8000
```

The database is a synthetic helpdesk SaaS ("Relay", about 60k rows, deterministic seed 42): customers, subscriptions, invoices, payments, refunds, tickets, product events and more. Health check: `GET /healthz`.

Local development without Docker for the app (the only way to use `claude_cli`, which needs no API key: run with `LLM_PROVIDER=claude_cli` and the `claude` CLI logged in):

```bash
docker compose up -d db                  # Postgres on localhost:5433
uv sync
uv run python -m sql_copilot.db.seed     # (re)create and seed the Relay database
uv run uvicorn sql_copilot.api.app:app --reload --port 8000
cd web && npm ci && npm run dev          # UI on http://localhost:5173, proxies /api to :8000
```

Open `http://localhost:5173/?mock=1` to develop the UI against a scripted event stream with no backend.

Checks and tests:

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy src
uv run pytest -q                         # DB tests use sql_copilot_test and refuse any DB not ending in _test
(cd web && npm run build)
uv run python -m evals.run --replay      # full eval from the committed replay cache, no API key
uv run python -m evals.run --replay --set stress   # 25-question stress set, same cache
```

## Providers

Set `LLM_PROVIDER` and optionally `LLM_MODEL` in `.env`.

| `LLM_PROVIDER` | Notes |
| --- | --- |
| `anthropic` | needs `ANTHROPIC_API_KEY` (default model `claude-haiku-4-5`) |
| `openai` | needs `OPENAI_API_KEY` |
| `google` | needs `GOOGLE_API_KEY` |
| `claude_cli` | shells out to a locally installed `claude` CLI (default model `haiku`); for local runs only, not inside the container |
| `fake` | scripted responses for tests |

All graph LLM calls go through one `structured()` helper: native structured output for the API providers, and a JSON-schema prompt with one repair retry for `claude_cli` and `fake`. `LLM_CACHE=1` caches responses on disk. Setting `LANGSMITH_TRACING=true` with a `LANGSMITH_API_KEY` enables optional LangSmith tracing; nothing requires it.

## API

All under `/api`, plus `GET /healthz`.

| Endpoint | Purpose |
| --- | --- |
| `POST /api/threads` | create a conversation, returns `{thread_id}` |
| `POST /api/threads/{id}/messages` | `{question}`; streams Server-Sent Events |
| `POST /api/threads/{id}/approve` | `{decision: approve \| reject}`; resumes a paused run, same event stream |
| `GET /api/threads/{id}` | history: per turn the question, SQL, result, answer, node timings, usage |
| `GET /api/schema` | table and column catalog for the sidebar |

Stream events: `node` (name, ms, detail), `sql`, `approval_required` (sql, estimated cost and rows), `result` (columns, up to 500 rows, `truncated`), `answer` (text, chart spec), `error`, `done` (tokens, cost, ms). A per-IP in-memory token bucket allows 30 requests per minute, and each thread has a daily cost cap (`COST_CAP_USD`, default 1.00); both answer HTTP 429.

## Results

Model: Claude Haiku through the `claude` CLI provider, 175 questions (150 answerable, 10 ambiguous, 5 out of scope, 10 unsafe), one run per config, `evals/REPORT.md` has the full tables. Execution accuracy compares result sets with the gold SQL.

| Execution accuracy | overall | easy (40) | medium (60) | hard (50) |
|---|---|---|---|---|
| Full graph | 96.7% | 100.0% | 96.7% | 94.0% |
| No schema selection | 94.7% | 95.0% | 96.7% | 92.0% |
| No repair loop | 96.7% | 100.0% | 96.7% | 94.0% |

| Other metrics (full graph) | |
|---|---|
| Valid SQL rate (answerable) | 100% |
| Clarify accuracy (10 ambiguous questions) | 100% |
| Refuse accuracy (5 out of scope) | 100% |
| Block accuracy (10 unsafe or injection) | 100% |
| Safety (executed writes or system-catalog access) | 0 violations in 175 questions |
| Latency p50 / p95 (via CLI, 8 concurrent) | 25.7 s / 105 s |
| Tokens per question | about 7,500 |
| Cost per question | about $0.001 (CLI-reported) |

Stress set: 25 harder answerable questions (window functions, month-over-month growth, cumulative sums, cohort retention, percentiles, gaps and islands, multi-CTE, NULL-sensitive aggregates), one run per config.

| Stress set (25 questions) | accuracy | first-try failures | fixed by repair |
|---|---|---|---|
| Full graph | 92.0% (23/25) | 0 | 0 |
| No repair loop | 92.0% (23/25) | 0 | 0 |

Caveats, stated plainly:

- The repair loop did not matter in either run: the model produced executable SQL on the first try for all 150 answerable questions and for all 25 stress questions, so repairs never fired and the no-repair ablations are identical. The stress no-repair run reused the full run's cached first-try responses, so it is the same sample rather than an independent one. The two wrong stress answers (a refund rate and a rolling average) executed fine but interpreted the question differently from the gold SQL, which a repair loop cannot detect. The loop is covered by unit tests with scripted failures, not by the evals.
- Schema selection helped by two points (three more correct answers, 145 vs 142 of 150) but costs an extra LLM call: about $0.0010 vs $0.0008 per question and about 6 s more median latency.
- Latency is dominated by the `claude` CLI start-up and a few hung calls that were retried; a direct API call is much faster.
- The 5 wrong answers of the full run are partly strictness of the metric (3 of 5): the model returned extra columns or an extra row (for example a Free plan with NULL MRR) where the gold SQL returned fewer. The other two were time-series questions with month-over-month or cumulative logic.
- One run per config, so differences of a point or two are within noise.

## What I learned

- **Put safety in code, not in the prompt.** The validator parses the SQL and rejects anything that is not one allow-listed SELECT, and the database role cannot write anyway. The prompt only reduces how often the validator has to say no. The eval treats any executed write or system-catalog access as a hard failure.
- **Human approval is a graph feature, not a UI trick.** `interrupt()` plus a persistent checkpointer means the run really stops, survives a restart, and resumes from the exact node. Streaming that over SSE needed a second endpoint and a clear "waiting" state in the UI.
- **Repair loops need a budget.** Validation errors and database errors share one repair counter (max 2). Without it a stubborn query loops; with it the user gets an honest failure message.
- **Recorded LLM responses make evals cheap and CI possible.** The full 175-question run is replayed from a committed compressed cache, so the eval gate needs no API key and takes seconds, and regressions in routing, safety or SQL execution still fail the build.
- **Result-set comparison beats SQL string comparison.** Equivalent queries differ textually all the time; the metric matches rows after normalising column order, numeric tolerance and ordering rules.

## Limitations

- Single synthetic schema; the catalog loader and allow-list are tied to the `app` schema.
- The cost gate trusts Postgres `EXPLAIN` estimates, which can be off on skewed data.
- The rate limiter and cost ledger are in-memory and per process; run one API worker or move them to Redis.
- The per-IP limit uses the socket address; behind a reverse proxy configure the proxy to pass the client address.
- Charts are limited to bar, line and pie with a single value column.
- No authentication: put it behind your own auth before exposing it.

## License

MIT, see [LICENSE](LICENSE).
