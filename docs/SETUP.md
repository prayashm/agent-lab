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
2. Click **Provider Incident Brief** (seeded template).
3. In the top-right input, type a provider incident prompt (e.g. *"Investigate PixHub BR Pix degradation for Globo Bistro and prepare a payments ops update."*) and hit **Run**.
4. You'll be redirected to `/runs/<id>`, where:
   - The timeline streams `agent_start` / `agent_finish` / `agent_message` events live.
   - The right panel tracks tokens + cost as each agent finishes.
   - The final output is formatted as a Telegram/internal payments ops update.

### Telegram-triggered run

1. In Telegram, message your bot with a merchant support issue, e.g. `Globo Bistro is seeing failed Pix payments in Brazil. What should we tell them?`
2. The poller logs `Telegram inbound from <chat_id>` and creates a `ChannelBinding`.
3. By default, the binding points at the first non-template workflow. Re-bind it to **Merchant Payment Failure Triage** from `/chat` or by editing the binding row.
4. Subsequent messages route into the active run. If the workflow reaches `Ops Escalation`, it pauses at a `wait_for_input` node until your next Telegram reply signals the Temporal workflow.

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
