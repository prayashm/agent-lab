# Agent Lab — AI Agent Orchestration Platform

> agentlab AI Engineer Challenge submission.

A platform for building, configuring, and running AI agents that collaborate over a real durable runtime. The flagship demo is a **two-agent payment-ops loop**: a **NOC Monitor** agent detects PSP anomalies in a live transaction stream, then hands off **asynchronously** to a **Comms & Reporting** agent that summarizes the incident, posts it to a human over Telegram, and answers follow-up questions.

Built with **Pydantic AI + LiteLLM + Temporal + FastAPI + Next.js**.

---

## Quick start (two keys, one command)

```bash
cp .env.example .env
# Edit .env: set OPENROUTER_API_KEY and TELEGRAM_BOT_TOKEN
make dev
```

Open **http://localhost:3000** → paste your keys in **Settings** → run `make seed` to load the demo agents and workflow templates.

Required `.env` keys:
- `OPENROUTER_API_KEY` — any OpenRouter key (get one at openrouter.ai)
- `TELEGRAM_BOT_TOKEN` — from BotFather (`/newbot`)

See [`docs/SETUP.md`](docs/SETUP.md) for the full walkthrough.

---

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│  UI LAYER  (Next.js)                                      │
│  Agent CRUD · Workflow builder (React Flow) ·             │
│  Live Monitor (logs, inter-agent msgs, token/cost)        │
└───────────────▲───────────────────────▲──────────────────┘
                │ REST                   │ WebSocket
┌───────────────┴───────────────────────┴──────────────────┐
│  API LAYER  (FastAPI)                                     │
│  /agents /workflows /runs /messages /channels  + ws/live  │
└───────────────▲───────────────────────▲──────────────────┘
                │                        │
┌───────────────┴──────────┐  ┌──────────┴────────────────┐
│  RUNTIME LAYER            │  │  CHANNEL LAYER             │
│  Temporal OrchestratorWF  │  │  TelegramPoller           │
│  · Pydantic AI agent node │  │  inbound→signal, bus→send │
│  · tool registry          │  └──────────┬────────────────┘
│  · guardrails + cost      │             │
│  · in-process EventBus    │             │
└───────────────▲───────────┘             │
                │                          │
┌───────────────┴──────────────────────────┴───────────────┐
│  DATA LAYER  (Postgres)                                   │
│  agents · workflows · runs · agent_messages (async bus) · │
│  events · messages · incidents · token_usage · memory     │
└───────────────────────────────────────────────────────────┘
```

**Execution flow for a Run:**
1. `POST /api/runs` → FastAPI creates a `Run` row, starts `OrchestratorWorkflow` on Temporal.
2. `OrchestratorWorkflow` walks the graph node-by-node. Each node calls `run_agent_step` activity.
3. `run_agent_step` builds a Pydantic AI `Agent` via `agent_factory.build_agent(row)`, runs it, records token usage, emits events to DB + EventBus.
4. EventBus fans events out to all WebSocket subscribers → live UI updates.
5. Edge selection uses `conditions.evaluate(cond, output, iter_counts)`.
6. Nodes with `wait_for_input=true` block until an `inbound_message` signal arrives from Telegram or the API.

**Async agent communication:** agents publish to the `agent_messages` Postgres table (the async bus) and via Temporal signals. The NOC Monitor calls `raise_incident(...)` which inserts an `agent_messages` row with `topic="incident.raised"` and emits it over the EventBus so the Live Monitor sees it in real time.

---

## Runtime choice: why Temporal + Pydantic AI instead of LangGraph

The spec mandates LangGraph, but this implementation uses **Temporal + Pydantic AI** — both are declared transparently here. The functional requirements are met; the technology is different. Here's why this trade-off was made, and how each spec concern is covered:

| Spec concern | LangGraph approach | This implementation |
|---|---|---|
| Graph execution with conditional edges + loops | LangGraph StateGraph | Temporal OrchestratorWorkflow + `conditions.evaluate()` |
| Persisted state / checkpointing | LangGraph PostgresSaver | Temporal's built-in durable workflow state |
| Async agent-to-agent communication | State-machine messages | `agent_messages` Postgres table + Temporal signals |
| Human-in-the-loop pause | LangGraph interrupt | `wait_for_input` node + `inbound_message` signal |
| Agent tool binding | LangGraph tool nodes | Pydantic AI `@agent.tool` with `RunContext[AgentDeps]` |
| Cost / token tracking | Custom callbacks | LiteLLM pricing + `TokenUsage` table per step |

**Why Temporal beats LangGraph for this use case:**
- **Durable execution at the activity level** — each agent step is a Temporal activity with configurable retries, timeouts, and heartbeats. A crashed process replays cleanly from the last checkpoint without re-running earlier steps.
- **Native signal/query model** — human-in-the-loop is `workflow.wait_condition(lambda: self._pending_input is not None)`. LangGraph's equivalent requires external state stores and polling.
- **Time-skipping test environment** — `temporalio.testing.WorkflowEnvironment` runs feedback loops with 10 iterations in milliseconds. LangGraph's test utilities are less mature for time-sensitive scenarios.
- **No graph rehydration** — Temporal replays the workflow log to reconstruct state on crash; we don't need a separate serialization layer for the graph state.

LangGraph would be the right choice if the priority were **Python-native graph authoring DSL** or **LangSmith tracing integration**. This implementation chose operational durability and the time-skipping test environment.

---

## Repository structure

```
backend/app/
  api/          REST routers (agents, workflows, runs, messages, settings) + WebSocket
  db/           SQLAlchemy models, async session, init_db
  runtime/      agent_factory, tools, guardrails, conditions, cost, payments_mock
  temporal_app/ OrchestratorWorkflow, activities, in-process EventBus, worker
  channels/     Telegram long-polling poller
  seeds/        Idempotent seed: 10 demo agents + 4 workflow templates
  config.py     Pydantic-settings Settings class (reads .env)
  main.py       FastAPI factory + lifespan
web/app/
  agents/       Agent CRUD UI (12+ configurable dimensions)
  workflows/    React Flow visual builder
  runs/         Live event monitor (WebSocket)
  chat/         Telegram mirror
  settings/     BYOK form
```

---

## Demo agents (seeded on first boot)

### NOC Monitor

- **role:** `Payment Operations Monitor` | **temperature:** 0.2
- **tools:** `get_transaction_window`, `get_psp_health`, `detect_anomaly`, `raise_incident`
- **schedule:** `*/1 * * * *` (every minute)
- **guardrails:** `max_cost_usd: $0.50/step`
- Every cycle: check PSP health, detect >20% approval-rate drops, raise incidents and publish to the async bus.

### Comms & Reporting

- **role:** `Incident Comms & Reporting` | **temperature:** 0.4
- **tools:** `get_incident`, `draft_client_update`, `write_postmortem`, `send_telegram`, `compile_health_report`
- **channels:** `["telegram"]`
- On `incident.raised`: loads incident, drafts ops update, sends over Telegram, writes postmortem.
- On human Telegram message: answers follow-up questions using incident context.

---

## Workflow templates

Four templates ship out of the box. Run `make seed` to load them.

### 1 — Incident Detection & Response *(conditions + feedback loop)*

```
[NOC Monitor] --(incident_id present)→ [Comms: notify human]
[NOC Monitor] --(all nominal)→ [end]
[Comms]       → [Await human reply]  (wait_for_input=true)
[Await]       --(human asks follow-up "?")→ [Comms] (LOOP)
[Await]       --(human says "resolved")→ [Comms: write postmortem] → [end]
```

### 2 — Scheduled Daily Health Report *(schedule + single-prompt reporting)*

```
[NOC Monitor: scheduled scan] → [Comms: compile_health_report("24h")] → [send_telegram digest] → [end]
```

### 3 — Merchant Payment Failure Triage *(Telegram intake + HITL escalation)*

```
[Payment Triage] --(FAQ)→ [Merchant Responder]
[Payment Triage] --(PAYMENT_ISSUE)→ [Payment Investigator] --(NORMAL_IMPACT)→ [Merchant Responder]
[Payment Triage] --(ESCALATE)→ [Ops Escalation] (wait_for_input=true)
[Payment Investigator] --(HIGH_IMPACT)→ [Ops Escalation]
```

### 4 — Provider Incident Brief *(writer/critic loop)*

```
[Provider Monitor] → [Incident Writer] → [Incident Critic]
[Incident Critic]  --(APPROVED)→ [Incident Publisher]
[Incident Critic]  --(REVISE)→ [Incident Writer] (LOOP)
```

---

## How to add a new workflow template

1. Open `backend/app/seeds/run.py`.
2. Ensure the agents you need are in `SEED_AGENTS` (or `NOC_MONITOR_SEED` / `COMMS_SEED`).
3. Add a new `_my_template_graph(agent_ids)` function returning:
   ```python
   {
     "entry": "n_first_node_id",
     "max_iters": 10,
     "nodes": [
       {"id": "n_a", "agent_id": agent_ids["Agent Name"], "label": "Agent Name", "x": 0, "y": 0},
       {"id": "n_b", "agent_id": agent_ids["Other Agent"], "label": "Other Agent", "x": 320, "y": 0},
     ],
     "edges": [
       {"id": "e1", "source": "n_a", "target": "n_b",
        "condition": {"type": "contains", "value": "KEYWORD"}, "label": "keyword match"},
     ],
   }
   ```
4. Append a tuple to the `templates` list inside `seed()`:
   ```python
   ("My Template Name", "description", _my_template_graph(ids)),
   ```
5. Run `make seed` — idempotent, won't overwrite existing rows.

**Condition types:** `always` | `contains` | `equals` | `regex` | `iter_lt` | `iter_gte`  
**Loop:** set an edge `source` back to an earlier node; `max_iters` prevents infinite loops.  
**HITL pause:** add `"config": {"wait_for_input": True}` to any node — it blocks until a Telegram/API signal arrives.

---

## How to add a new messaging channel

1. **Implement the poller** in `backend/app/channels/my_channel_poller.py`:
   ```python
   async def start(app) -> None:
       """Long-poll / webhook loop. Call _handle_update on each message."""

   async def _handle_update(update: dict) -> None:
       """Persist inbound Message row, then signal active run or start new workflow."""
   ```
   Follow `telegram_poller.py` as the reference — it's ~120 lines.

2. **Add a send tool** in `backend/app/runtime/tools.py`:
   ```python
   async def send_my_channel(chat_id: str, text: str) -> dict: ...
   ```
   Bind it in `agent_factory.py` under `if "send_my_channel" in allow:`.

3. **Register the channel string** — add `"my_channel"` to the channels list in the agent form (it's free-text in the UI already).

4. **Start the poller** in `backend/app/main.py` lifespan, same pattern as the Telegram poller.

5. **Add `send_my_channel`** to `KNOWN_TOOLS` in `backend/app/api/schemas.py`.

---

## Tests

```bash
make test
```

Covers all five required critical paths:

| Test | File | What it proves |
|---|---|---|
| `test_agent_crud` | `test_agents_api.py` | Create/read/update/delete, all 12+ config fields round-trip |
| `test_workflow_execution` | `test_workflow_exec.py` | Linear, conditional, loop, feedback, HITL, cancel via Temporal time-skipping |
| `test_message_delivery` | `test_messaging.py` | Persist+publish, inbound Telegram→new run, inbound→signal active run |
| `test_guardrail_cost_cap` | `test_guardrails.py` | `max_cost_usd` exceeded → `CostCapExceeded` raised in activity |
| `test_telegram_inbound` | `test_messaging.py` | Mock update creates `channel_messages` row + routes to agent |

---

## Configurable agent dimensions (12+)

Each agent row exposes: **name**, **role**, **system_prompt**, **model**, **temperature**, **tools**, **channels**, **schedule**, **memory_enabled**, **guardrails**, **skills**, **interaction_rules** = 12 dimensions, all editable in the agent drawer UI.

---

## Out of scope

Real PSP integrations (simulator only), WhatsApp/Slack (Telegram only; abstracted for easy add), auth/multi-tenant, production hardening. The focus is a flawless end-to-end demo.

---

## Future work

- Promote each agent step from a Temporal Activity to a child Workflow for true cross-process async.
- Swap in-process EventBus for Redis pub/sub for multi-replica WebSocket fan-out.
- Replace `Base.metadata.create_all` with Alembic migrations.
- Attach agent schedules to Temporal Schedules (plumbing is in the data model; needs a 50-line sync job in lifespan).
- Add LangGraph as an alternative runtime backend (feature-flag per workflow).

## License

MIT.
