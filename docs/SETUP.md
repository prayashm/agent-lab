# Setup

## Prerequisites

- macOS (or Linux) with shell
- `uv` (Python package manager) — install: `brew install uv` or `curl -LsSf https://astral.sh/uv/install.sh | sh`
- `pnpm` — install: `brew install pnpm` or `npm i -g pnpm`
- `temporal` CLI — install: `brew install temporal` (the `make install` target will do this automatically on macOS)
- Python 3.12+ and Node 18+

## One command

```bash
make dev
```

That target:
1. Runs `make install`: `uv sync` for the backend, `pnpm install` for the web, `brew install temporal` if needed, copies `.env.example` → `.env` on first run.
2. Launches three processes in parallel (`make -j 3`):
   - `temporal server start-dev` — Temporal dev cluster (UI at http://localhost:8233).
   - FastAPI (`uvicorn`) with the embedded Temporal worker + Telegram poller, after first running migrations + seeds. API at http://localhost:8000.
   - Next.js dev server at http://localhost:3000.

Open http://localhost:3000 in your browser.

## Bring your keys (BYOK)

There are two ways to provide keys:

### A. Via the UI (recommended for evaluators)

Open http://localhost:3000/settings and paste:

- **OpenRouter API key** — get one at https://openrouter.ai/keys. This is the LLM provider for every agent.
- **Telegram bot token** — create a bot with [@BotFather](https://t.me/BotFather), `/newbot`, paste the token.
- **Default model** (optional) — any LiteLLM-style identifier, e.g. `openrouter/moonshotai/kimi-k2`, `openrouter/anthropic/claude-3.5-sonnet`.

The form writes to `.env` and reloads the settings cache. The Telegram poller picks up the token on the next restart of `make dev`.

> The Telegram poller only starts if `TELEGRAM_BOT_TOKEN` is set at process boot. If you paste it via Settings, restart with `make kill && make dev` so the poller picks it up. The OpenRouter key is read at LLM-call time and does not require a restart.

### B. Via `.env` directly

```bash
cp .env.example .env
$EDITOR .env   # fill OPENROUTER_API_KEY and TELEGRAM_BOT_TOKEN
make dev
```

## Try it

### Manual workflow run

1. Visit http://localhost:3000/workflows.
2. Click **Incident Detection & Response** (seeded template) and hit **Run** (this flow scans PSP health, so no input is needed).
3. You'll be redirected to `/runs/<id>`, where:
   - The timeline streams `agent_start` / `agent_finish` / `agent_message` events live.
   - The right panel tracks tokens + cost as each agent finishes.
   - The NOC Monitor flags **PSP_B** (92% → 61.2%, a 33% drop), raises an incident, and Comms broadcasts an ops alert.

   To see the writer ↔ critic feedback loop instead, run **Incident Brief Review** and type a scenario (e.g. *"PixHub BR Pix confirmations timing out for the last 30 min"*).

### Telegram — pair as Ops Staff and receive the broadcast

1. In Telegram, send **`/start`** to your bot. It replies confirming you're paired as on-call Ops Staff (`/stop` to leave, `/who` for the roster).
2. Run **Incident Detection & Response** (or wait for the scheduled scan). When Comms calls `broadcast_ops`, the incident alert arrives in your Telegram chat and is mirrored on the **Ops Comms** page.
3. The workflow then pauses at the `wait_for_input` node. **Reply in Telegram** (e.g. "what's the suspected cause?") — your message signals the in-flight run (human-in-the-loop). Say "resolved" to finish with a postmortem.

## Useful commands

- `make test` — start local Postgres if needed, ensure `agent-lab_test` exists, then run the pytest suite (uses Temporal time-skipping env, no real LLM calls).
- `make seed` — re-run the idempotent seeder.
- `make kill` — kill local services (Temporal, uvicorn, Next.js).
- `make clean` — kill + remove local Temporal data, logs, workspace dirs.
- `make fmt` — ruff format + lint on backend, prettier on web.

## Troubleshooting

- **"Failed to connect to localhost:7233"** — Temporal dev server isn't running. Check `.logs/temporal.log` or `temporal server start-dev` manually.
- **Settings show key as "missing" after pasting** — the form writes to `.env` and refreshes the cache, but the Telegram poller specifically needs a restart to start polling.
- **"sandboxed=False" warnings from Temporal** — intentional, our workflow imports SQLAlchemy/Pydantic-AI that don't play nicely with Temporal's import sandbox. The workflow code is still deterministic (no I/O at the workflow level, only inside Activities).
- **No web search results** — DuckDuckGo Instant Answer is best-effort. The payments mock tools are deterministic and still work without web results.
- **Old generic templates still visible** — `make seed` is idempotent and does not delete existing workflow rows. Remove `Research & Brief` / `Telegram Triage` manually or start with a fresh database if you want only the payments templates.
