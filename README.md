# agentlab — AI Agent Orchestration Platform

> agentlab AI Engineer Hiring Challenge submission.

Build, configure, and run AI agents on a real runtime. Wire them into visual workflows. Watch them talk to each other and to humans via Telegram. Everything runs locally with a single command.

## Quick start

```bash
make dev
```

This installs deps (uv + pnpm), starts a Temporal dev server, runs migrations, seeds two workflow templates, boots the FastAPI backend with Temporal worker + Telegram poller, and launches the Next.js UI.

Then visit **http://localhost:3000**, paste your OpenRouter API key + Telegram bot token in **Settings**, and you're live.

See [`docs/SETUP.md`](docs/SETUP.md) for a longer walkthrough and [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for the design.

## At a glance

- **Runtime:** Pydantic AI + LiteLLM (BYOK via OpenRouter — try Kimi K2, MiniMax, Claude, GPT-4o, anything LiteLLM supports)
- **Orchestration:** Temporal (durable workflows, schedules, signals = async agent-to-agent messaging)
- **Backend:** FastAPI + SQLAlchemy (async SQLite) + WebSockets
- **Frontend:** Next.js 15 + React Flow + shadcn/ui
- **Channel:** Telegram (long-polling, no tunnel needed)
- **Tests:** pytest + temporalio.testing time-skipping env

## Repo layout

```
backend/         # FastAPI + Temporal worker + Pydantic AI runtime
web/             # Next.js UI (agents, workflows, runs, chat, settings)
docs/            # ARCHITECTURE.md, SETUP.md, EXTENDING.md
tests/           # backend tests (under backend/tests/)
Makefile         # make dev / make test / make seed / make kill
.env.example     # config knobs
```
