# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Common commands

```bash
# Start everything locally (Temporal dev server + backend + frontend)
make dev

# Start local Postgres for app/test DBs
docker compose up -d postgres

# Run backend tests (starts local Postgres + ensures test DB, no real LLM calls)
make test

# Run a single test file
cd backend && uv run pytest tests/test_workflow_exec.py -v

# Run a single test by name
cd backend && uv run pytest tests/test_agents_api.py::test_create_agent -v

# Seed the database with templates and demo agents
make seed

# Format and lint
make fmt

# Upgrade all dependencies (enforces 14-day supply chain guard)
make upgrade-deps

# Kill all local services
make kill

# Stop local Postgres
docker compose down
```

The backend runs on `http://localhost:8000`, frontend on `http://localhost:3000`, Temporal UI on `http://localhost:8233`.

## Repository structure

```
backend/app/
  api/              REST routers (agents, workflows, runs, messages, settings) + WebSocket
  db/               SQLAlchemy models, async session, init_db
  runtime/          Pure logic: agent_factory, tools, guardrails, conditions, cost
  temporal_app/     OrchestratorWorkflow, activities, in-process EventBus, worker
  channels/         Telegram long-polling poller
  seeds/            Idempotent seed for payments-demo agents + 2 workflow templates
  config.py         Pydantic-settings Settings class (reads .env)
  main.py           FastAPI factory + lifespan
web/app/
  agents/           Agent CRUD UI
  workflows/[id]/   React Flow visual builder
  runs/[id]/        Live event monitor (WebSocket)
  chat/             Telegram mirror
  settings/         BYOK form
  health/           GET /health — excluded from Basic Auth middleware
web/lib/api.ts      All REST + WS URL helpers; injects X-API-Key on every request
web/middleware.ts   HTTP Basic Auth (AUTH_PASSWORD env var); skips /health and static assets
```

## Architecture

A FastAPI process embeds both a Temporal worker and a Telegram poller as background asyncio tasks. There is **no message broker** — an in-process `EventBus` (asyncio queues) bridges Temporal activities to WebSocket handlers.

**Execution flow for a Run:**
1. `POST /api/runs` → FastAPI creates a `Run` row, starts `OrchestratorWorkflow` on Temporal.
2. `OrchestratorWorkflow` (sandboxed=False) walks the graph node-by-node. Each node calls `run_agent_step` activity.
3. `run_agent_step` builds a Pydantic AI `Agent` via `agent_factory.build_agent(row)`, runs it, records token usage, emits events to DB + EventBus.
4. EventBus fans events out to all WebSocket subscribers → live UI updates.
5. Edge selection uses `conditions.evaluate(cond, output, iter_counts)`.
6. Nodes with `wait_for_input=true` block on `workflow.wait_condition(...)` until an `inbound_message` signal arrives (from the Telegram poller or a direct API call).

**Pydantic AI agent construction** (`runtime/agent_factory.py`):
- Model: `OpenAIChatModel` with `OpenRouterProvider` (not LiteLLM for inference — LiteLLM is used only for `cost_per_token` pricing).
- Tools bound via `@agent.tool` conditioned on the row's `tools` allowlist.
- Guardrails registered as `@agent.output_validator`; violations raise `GuardrailViolation` → Pydantic AI retries automatically.
- `AgentDeps(run_id, agent_id, agent_name, session)` injected into every tool call.

**Telegram path (Ops Staff model):** anyone who messages the bot is an on-call Ops Staff member. `/start` pairs them (rows in `ops_staff`), `/stop` unpairs, `/who` shows the roster. A publisher/Comms agent calls the `broadcast_ops` tool to fan an incident alert out to *every active* member. A normal inbound message from a paired member is routed as a human-in-the-loop reply (Temporal signal) to the most recent in-flight run; if none is active, the poller just acknowledges. The poller no longer starts runs or uses `ChannelBinding` for routing.

## Key constraints

- `OrchestratorWorkflow` is decorated with `sandboxed=False` to avoid beartype/circular-import issues in the Temporal sandbox.
- DB schema is created via `Base.metadata.create_all` at startup (no Alembic migrations).
- `settings_api.py` persists BYOK keys back to the `.env` file on disk and calls `_invalidate_runtime_caches()` (clears the LRU-cached model + Telegram singleton) so changes take effect without restart.
- `run_agent_step` raises `ApplicationError(non_retryable=True)` when `OPENROUTER_API_KEY` is missing so the workflow fails fast instead of retrying indefinitely.

## Testing

Tests run against a real Postgres instance. Start the local container with `docker compose up -d postgres`; it creates `agent-lab` for the app and `agent-lab_test` for tests. Local defaults assume `DATABASE_URL=postgresql+asyncpg://postgres@localhost/agent-lab` for app/dev and `postgresql+asyncpg://postgres@localhost/agent-lab_test` for tests. The compose file uses trust auth and defaults the DB user to `postgres`. If you override `POSTGRES_USER`, include that user in `DATABASE_URL`.

The conftest creates tables at session start and drops them after. It patches `session_module.engine` and `SessionLocal` via `monkeypatch` before any app code runs. The FastAPI `client` fixture skips the lifespan (no Temporal connection, no poller).

Workflow tests use `temporalio.testing.WorkflowEnvironment` with a stub `run_agent_step` activity — no LLM calls. Time-skipping lets schedule/timeout tests run instantly.

## Deployment (Railway)

Two Railway services: `backend` (root: `backend/`) and `web` (root: `web/`). Both use Railpack (no builder key in `railway.toml`).

Required env vars:
- **Both:** set matching `API_SECRET` (backend) and `NEXT_PUBLIC_API_SECRET` (web) — enforces `X-API-Key` auth between them.
- **Backend:** `OPENROUTER_API_KEY`, `TELEGRAM_BOT_TOKEN`, `DEFAULT_MODEL`, `DATABASE_URL` (auto-injected by Railway Postgres add-on), `TEMPORAL_HOST`, `TEMPORAL_NAMESPACE`, `TEMPORAL_TASK_QUEUE=agent-lab-tq`, `TEMPORAL_API_KEY` (Temporal Cloud API key).
- **Web:** `NEXT_PUBLIC_API_BASE`, `NEXT_PUBLIC_WS_BASE`, `AUTH_PASSWORD` (HTTP Basic Auth).

`NEXT_PUBLIC_*` vars are baked at Next.js build time — changing them requires a redeploy.

To upgrade dependencies safely (14-day supply chain guard):
```bash
make upgrade-deps
```
This passes `--exclude-newer <2-weeks-ago>` to `uv lock` and runs `scripts/check-dep-age.mjs` for the frontend.
