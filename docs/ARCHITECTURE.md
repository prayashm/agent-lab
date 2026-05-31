# Architecture

## One-line summary

A FastAPI app embeds a Temporal worker that runs an `OrchestratorWorkflow` per Run. Each workflow node calls a Pydantic-AI-backed `run_agent_step` activity, which talks to LiteLLM-compatible LLMs (default: OpenRouter). Events stream to a Next.js UI over WebSockets. A Telegram poller pairs anyone who messages the bot as on-call **Ops Staff**; incidents are broadcast to all of them, and their replies signal in-flight workflows (human-in-the-loop).

## Diagram

```mermaid
flowchart LR
  UI[Next.js UI<br/>React Flow + shadcn] -->|REST| API
  UI <-->|WebSocket| WS
  subgraph FastAPI process
    API[FastAPI<br/>/api/agents · workflows · runs · messages · settings]
    WS[/ws/runs/:id · /ws/events/]
    TGP[Telegram poller<br/>long-polling]
    BUS[(In-process<br/>EventBus)]
    WK[Temporal Worker]
  end
  API --> DB[(Postgres<br/>agents · workflows · runs · events · messages ·<br/>token_usage · memory_notes · ops_staff ·<br/>agent_messages · incidents)]
  WK -->|activities| DB
  WK -->|publish| BUS
  WS -->|subscribe| BUS
  TGP -->|signal / start| TEM[Temporal<br/>dev-server]
  WK <-->|workflows| TEM
  WK -->|LiteLLM /<br/>Pydantic AI| OR[OpenRouter / any<br/>OpenAI-compatible LLM]
  TGP <-->|HTTP| TG[Telegram Bot API]
```

## Component responsibilities

### Web UI (`web/`)
Next.js 15 App Router. Pages:
- `/` — landing page: capabilities + stack overview, links into the app.
- `/inbox` — exception queue: items needing attention (needs-approval / has-question / broke) plus a "today's standup" digest of recent run receipts. Each card links to its run.
- `/agents` — list + modal form for agent CRUD covering every configurable dimension.
- `/workflows` + `/workflows/[id]` — React Flow visual builder with per-node and per-edge inspectors; conditions for branching and feedback loops; Save + Run buttons.
- `/runs` + `/runs/[id]` — list with auto-refresh + live monitor that subscribes to `/ws/runs/{id}` for events; token + cost panel; message panel; final output.
- `/chat` ("Ops Comms") — on-call Ops Staff roster (from `ops_staff`) + the alert thread broadcast to each member, with clear-messages / clear-roster reset controls.
- `/settings` — BYOK form for OpenRouter API key, Telegram bot token, default model.

### Backend (`backend/app/`)

**`main.py`** — FastAPI factory with a `lifespan` that calls `init_db()` → `start_worker()` → `start_telegram_poller()` in order.

**`db/`** — SQLAlchemy 2.0 models with async session. Tables:
- `agents` — full config (name, role, system_prompt, model, tools, channels, schedule, memory_enabled, guardrails, skills, interaction_rules).
- `workflows` — graph as JSON (nodes/edges/entry/max_iters); `is_template` flag for seeded templates.
- `runs` — execution record with status / input / output / error / trigger / `temporal_workflow_id`.
- `events` — append-only log (agent_start/finish, tool_call, agent_message, guardrail_failed, error, log, message, run_status). Powers UI replay.
- `messages` — Telegram + inter-agent messages persisted for the UI chat mirror.
- `token_usage` — per-LLM-call tokens + cost in USD via LiteLLM pricing tables.
- `memory_notes` — per-agent key/value markdown notes (long-term memory).
- `ops_staff` — paired on-call operators (channel, chat_id, display_name, active); incident broadcasts fan out to every active row.
- `agent_messages` — the async bus: agent-to-agent envelopes (e.g. `topic="incident.raised"`) persisted for routing + UI visibility.
- `incidents` — payment incidents raised by the NOC Monitor (psp, metric, severity, detail, postmortem).

**`runtime/`** — pure logic (no I/O concerns).
- `agent_factory.py:build_agent(row)` — materializes a Pydantic AI `Agent` from a stored config: composes `instructions` (role + prompt + interaction_rules + guardrail rendering), binds tools via `@agent.tool` keyed on the row's `tools` allowlist, registers an `@agent.output_validator` for guardrails. Models are constructed via `OpenAIChatModel(provider=OpenRouterProvider(api_key=...))`.
- `tools.py` — bare async implementations of the tools: `web_search` (DuckDuckGo), `send_telegram`, `broadcast_ops` (fan an alert out to all active Ops Staff), `workspace_read/write` (sandboxed per-run dir), `memory_read/write`, `lookup_agent_by_name` for handoffs, the NOC Monitor tools (`get_psp_health`, `get_transaction_window`, `detect_anomaly`, `raise_incident`), the Comms tools (`get_incident`, `draft_client_update`, `write_postmortem`, `compile_health_report`), and deterministic payments fixtures (`lookup_merchant`, `search_transactions`, `provider_status`).
- `ops_roster.py` — pair/unpair/list helpers over the `ops_staff` table, shared by the Telegram poller and `broadcast_ops`.
- `guardrails.py` — validators (max_words / forbid_substring / regex_must_match / regex_forbid). Renders to system prompt + raises `GuardrailViolation` from `validate_output` so Pydantic AI retries.
- `conditions.py` — edge-condition evaluator (always / contains / regex / equals / iter_lt / iter_gte).
- `cost.py` — `estimate_cost(model, p, c)` via `litellm.cost_per_token`; `extract_usage(usage_obj)` reads Pydantic AI's usage shape.

**`temporal_app/`** — Temporal Workflow + Activities.
- `workflows.py:OrchestratorWorkflow` (sandboxed=False) — drives the graph:
  1. Marks run `running`, loads graph via activity.
  2. Walks node-by-node; on each: optionally await an inbound `wait_for_input`; call `run_agent_step` activity; record an `agent_message` event for the chosen outgoing edge.
  3. Edge selection: first edge whose `condition` evaluates true.
  4. Stops when no edge matches, `max_iters` global cap is hit, or `cancel` signal fires.
  5. Marks run `completed` / `cancelled` / `failed`.
- `activities.py` — `run_agent_step` (builds Pydantic AI agent, runs it, records token usage, emits events); `persist_event`, `persist_message`, `update_run_status` (DB writes + event-bus publish); `send_telegram_message`; `load_workflow_graph`, `load_agent_brief`.
- `events.py:EventBus` — in-process pub/sub; activities publish, WebSocket handlers subscribe.
- `worker.py` — connects to the Temporal dev server, registers workflow + activities, runs as a long-lived asyncio task.

**`channels/telegram_poller.py`** — long-polling loop via `getUpdates`. On each update:
1. Commands: `/start` pairs the sender as Ops Staff (`ops_roster.pair_staff`), `/stop` unpairs, `/who` shows the roster, `/help`.
2. Any other message auto-pairs the sender, persists the inbound `Message`, and routes it as a `inbound_message` signal to the most-recent in-flight run (human-in-the-loop). If no run is active, it just acknowledges.
3. Outbound incident alerts come from agents calling `broadcast_ops`, not from the poller. (The poller no longer starts runs or uses `ChannelBinding`.)

**`api/`** — REST routes (agents/workflows/runs/messages/ops-staff/inbox/settings, plus run receipts) + WebSocket router. `settings_api.py` persists keys to the repo-root `.env` file so the BYOK form survives restarts.

**`seeds/run.py`** — idempotent seed of the four demo agents (NOC Monitor, Comms & Reporting, Incident Writer, Incident Critic) and three template workflows ("Incident Detection & Response", "Scheduled Daily Health Report", "Incident Brief Review"). Syncs agent config + refreshes template graphs on each run.

## Critical paths and how they’re tested

| Path | Strategy | Test file |
|---|---|---|
| Agent CRUD | httpx.AsyncClient against ASGI app, DB round-trip, factory invocation | `test_agents_api.py` |
| Workflow execution (linear, branching, loops, cancel, HITL signal) | `temporalio.testing.WorkflowEnvironment` with stub `run_agent_step` | `test_workflow_exec.py` |
| Messaging | Direct activity call + mocked `python-telegram-bot` Bot + mocked Temporal client | `test_messaging.py` |
| Tools | Unit tests against each tool, with httpx/Bot mocked | `test_tools.py` |
| Guardrails | Direct validator + Pydantic AI `TestModel` driving retry semantics | `test_guardrails.py` |
| Token / cost | LiteLLM helper + aggregation endpoint | `test_token_cost.py` |
| Memory | Cross-run note round-trip + per-agent isolation | `test_memory.py` |

## Async story

The system is designed so that *agents communicate asynchronously*. This works in two layers:

1. **Within a Run**, each node’s output flows to the next via Temporal Activities (durable, retryable, observable). Every transition emits an `agent_message` event so the UI shows the agent-to-agent envelope explicitly. Nodes marked `wait_for_input` block on `workflow.wait_condition(...)` until a `inbound_message` signal arrives — that is real async: a node may wait minutes or hours for the human reply.
2. **Across Runs / processes**, the in-process EventBus + DB persistence is the minimal piece. For a multi-process deployment the natural swap is: Temporal signals stay the same; replace the EventBus with Redis pub/sub or NATS; replace the EventBus with Redis pub/sub or NATS + LISTEN/NOTIFY (or a streaming table). The architecture doesn’t change — only the substrate.

## Why Pydantic AI + LiteLLM + Temporal

- **Pydantic AI** gives us typed Agents with first-class tool decorators, output validators (for guardrails), and dependency injection (we carry `AgentDeps(run_id, agent_id, agent_name)` into every tool call). It’s also Pydantic-v2 native, so it integrates seamlessly with FastAPI request/response models and SQLAlchemy column types.
- **LiteLLM** gives us: BYOK with any of 100+ providers; provider-agnostic pricing tables (`cost_per_token`) used by our cost activity; consistent retries. We point Pydantic AI’s `OpenAIChatModel` at `OpenRouterProvider` for the actual HTTP call, and use LiteLLM only for cost computation — this keeps the call path simple while still earning the multi-provider story.
- **Temporal** gives us durable workflow execution, declarative retries, time-skipping testing, and signal/wait primitives that map exactly onto inter-agent async messaging and human-in-the-loop pauses. We use the dev-server here (`temporal server start-dev`); the same workflow code runs against a production cluster unchanged.

See `docs/EXTENDING.md` for how to add new workflow templates or messaging channels.
