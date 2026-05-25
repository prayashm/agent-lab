# Agent Lab — AI Agent Orchestration Reference

> AI Agent Orchestration reference implementation submission.

A local-first platform for building, configuring, and running AI agents that collaborate over a real durable runtime. Agents have **personality (system prompt, role), tools, channels, schedules, memory, guardrails, and interaction rules**. They’re wired into **visual workflows** with conditional edges and feedback loops. At least one agent is reachable on **Telegram** so a human can talk to it.

Built with **Pydantic AI + LiteLLM + Temporal + FastAPI + Next.js**.

## Quick start

```bash
make dev
```

Then open **http://localhost:3000** and drop your OpenRouter API key + Telegram bot token in **Settings**. See [`docs/SETUP.md`](docs/SETUP.md) for the longer walkthrough and [`docs/WORKFLOWS.md`](docs/WORKFLOWS.md) for the payments ops demos.

## What's inside

```
backend/        FastAPI + Temporal worker + Pydantic AI runtime + Telegram poller
  app/
    api/        REST CRUD: agents, workflows, runs, messages, settings  +  WebSocket
    db/         SQLAlchemy models, async Postgres session
    runtime/    Pydantic AI agent factory, tool impls, guardrails, conditions, cost
    temporal_app/  OrchestratorWorkflow + activities + in-process event bus
    channels/   Telegram poller (long-polling, no tunnel needed)
    seeds/      Two payments workflow templates + their agents
  tests/        pytest suite across all critical paths
web/            Next.js 15 + React Flow + shadcn/ui + Tailwind
  app/agents/     CRUD + modal form for every config dimension
  app/workflows/  visual builder
  app/runs/       live monitor (event timeline + token/cost + messages)
  app/chat/       Telegram mirror
  app/settings/   BYOK form
docs/           ARCHITECTURE.md  ·  SETUP.md  ·  WORKFLOWS.md  ·  EXTENDING.md
Makefile        make dev | test | seed | kill | clean | fmt
.env.example    OPENROUTER_API_KEY, TELEGRAM_BOT_TOKEN, DEFAULT_MODEL, …
```

## Architecture at a glance

```
┌──────────────────────────────────────────────────────────────────────┐
│ Next.js UI  (agents · workflows · runs · chat · settings)            │
└──────────┬───────────────────────────────────────────┬───────────────┘
        REST│                                       WS │
┌──────────▼───────────────────────────────────────────▼───────────────┐
│ FastAPI app  +  Telegram poller  +  Temporal Worker                  │
│   REST CRUD · WebSocket fan-out · in-process EventBus                │
└──────────┬───────────────────────────────────────────┬───────────────┘
           │ start workflow / signal                   │ event log
┌──────────▼───────────────────┐         ┌─────────────▼───────────────┐
│ Temporal dev-server          │         │ Postgres                    │
│   OrchestratorWorkflow       │◀───────▶│  agents · workflows · runs  │
│   run_agent_step activity ──┐│         │  events · messages          │
│   (Pydantic AI + LiteLLM)   ││         │  token_usage · memory_notes │
└─────────────────────────────┘│         └─────────────────────────────┘
                               ▼
                          OpenRouter (any LiteLLM model)
```

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for the full picture, including why each piece was chosen and how async agent-to-agent communication maps onto Temporal signals.

## Runtime choice justification

We chose **Pydantic AI + LiteLLM + Temporal** for three reasons:

1. **Pydantic AI** is Pydantic-v2 native (so it talks the same language as FastAPI request models and SQLAlchemy column types), exposes typed `Agent`s with decorator-bound tools, supports `@output_validator` (a perfect fit for guardrails with automatic retry), and lets us inject per-call deps (`run_id`, `agent_id`) into every tool. The result is that *the same `AgentModel` row materializes deterministically into a runnable agent*.

2. **LiteLLM** gives us BYOK with 100+ providers and the pricing tables that back our `cost_usd` accounting. The evaluator brings one OpenRouter key and can switch the per-agent `model` field to anything LiteLLM understands — Kimi K2, MiniMax, Claude, GPT-4o.

3. **Temporal** is the engine for "agents that run on a real runtime." Each Run is a durable workflow; each agent step is a retryable activity; inter-agent async messages are signals; the human-in-the-loop pauses are `workflow.wait_condition(...)`. We get checkpointing, replay, schedules, and the time-skipping test environment that lets our workflow tests run in milliseconds without LLM calls.

## Pre-built workflow templates

Two payments-ops templates ship out of the box (both seeded automatically):

1. **Merchant Payment Failure Triage** — `Payment Triage` classifies inbound merchant/support messages into `PAYMENT_ISSUE`, `FAQ`, or `ESCALATE`. Payment issues go to `Payment Investigator` with deterministic merchant/transaction/provider tools, then either `Merchant Responder` or `Ops Escalation` with `wait_for_input=true`. Demonstrates: Telegram intake, mock payments evidence, memory-backed FAQ handling, conditional routing, and Temporal signal-based human review.
2. **Provider Incident Brief** — `Provider Monitor` researches PSP/payment-method degradation using mock provider status, mock transaction search, and optional web search. `Incident Writer` drafts the brief, `Incident Critic` either approves or loops back with `REVISE`, and `Incident Publisher` formats the final Telegram/internal update. Demonstrates: multi-agent investigation, writer/critic loop, and publish-ready incident comms.

Full diagrams, mock data assumptions, sample run inputs, and expected outputs are in [`docs/WORKFLOWS.md`](docs/WORKFLOWS.md).

## Tests

```bash
make test
```

`make test` starts local Postgres if needed and ensures the separate `agent-lab_test` database exists, so tests do not run against the app database. No real LLM calls. Highlights:

- **Workflow execution** uses `temporalio.testing.WorkflowEnvironment` (time-skipping) with stubbed `run_agent_step` — exercises linear flows, conditional branches, feedback loops that exit on iter cap, inbound signals unblocking a `wait_for_input` node, and cancellation.
- **Guardrails** drive the Pydantic AI `TestModel` to first violate then comply, proving the `@output_validator` retry path works end-to-end.
- **Telegram** path mocks the Bot client + Temporal client to assert new runs vs signals to active runs.

Full breakdown in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md#critical-paths-and-how-theyre-tested).

## Extending

[`docs/EXTENDING.md`](docs/EXTENDING.md) walks through:

- adding a new workflow template (drop a graph into `app/seeds/run.py`, run `make seed`)
- adding a new messaging channel (implement a poller + a `send_<channel>` tool — clean 5-step diff)
- adding a new tool (3 files: impl, factory binding, schema allowlist)

## Future work

Honest about what we’d strengthen with more time:

- Promote each agent step from an Activity to its own child Temporal Workflow so true cross-process async between agents works without the orchestrator pumping outputs. The current design already records inter-agent envelopes as events; this is a structural upgrade, not a redesign.
- Swap the in-process EventBus for Redis pub/sub so WebSockets can fan out across multiple FastAPI replicas.
- Replace `Base.metadata.create_all` with Alembic migrations (kept simple for the challenge).
- Adopt LiteLLM proxy mode (vs. the SDK-only cost lookup we use now) to centralize spend limits + key rotation.
- Production scheduler: today schedules are a per-agent cron string but not yet attached to Temporal Schedules in the seeder — the plumbing is there in the data model. A 50-line job in the lifespan can register / sync them.

## License

MIT.
