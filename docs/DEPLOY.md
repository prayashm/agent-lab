# Deploying to Railway

Two Railway services: **backend** (Python/FastAPI) and **web** (Next.js). They share a Railway project with a Postgres add-on.

## Prerequisites

- [Railway CLI](https://docs.railway.app/guides/cli): `brew install railway` then `railway login`
- A Railway account (free tier works for the demo)
- A Temporal Cloud namespace (free trial at temporal.io/cloud) — or omit `TEMPORAL_HOST` to use a self-hosted Temporal on Railway (see below)

---

## Step-by-step

### 1. Create the Railway project

```bash
railway init
# Choose "Empty project", name it "agent-lab"
```

Or via the Railway dashboard: **New Project → Empty project**.

### 2. Add the Postgres add-on

Dashboard → your project → **+ New** → **Database → PostgreSQL**.

Railway auto-injects `DATABASE_URL` (format: `postgres://user:pw@host/db`) into every service in the project. The backend normalises it to `postgresql+asyncpg://` automatically.

### 3. Deploy the backend service

```bash
cd backend/
railway up --service agent-lab-backend
```

Railway detects `nixpacks.toml` and uses it for build + start.

Set environment variables in the Railway dashboard (Settings → Variables) for the `agent-lab-backend` service:

| Variable | Value |
|---|---|
| `OPENROUTER_API_KEY` | Your OpenRouter key |
| `TELEGRAM_BOT_TOKEN` | Your Telegram bot token (from @BotFather) |
| `DEFAULT_MODEL` | `openrouter/moonshotai/kimi-k2.6` |
| `TEMPORAL_HOST` | Temporal Cloud endpoint, e.g. `ns.abcde.tmprl.cloud:7233` |
| `TEMPORAL_NAMESPACE` | Your Temporal Cloud namespace, e.g. `default.abcde` |
| `TEMPORAL_TLS_CERT` | PEM content of your Temporal Cloud client cert (multi-line OK) |
| `TEMPORAL_TLS_KEY` | PEM content of your Temporal Cloud client private key |
| `TEMPORAL_TASK_QUEUE` | `agent-lab-tq` |
| `WORKSPACE_DIR` | `/tmp/workspace` |
| `DATABASE_URL` | Auto-injected by the Postgres add-on — do not set manually |

> **No Temporal Cloud?** You can run Temporal as a fourth Railway service using the `temporalio/auto-setup` Docker image, expose it internally, and set `TEMPORAL_HOST=temporal:7233` with `TEMPORAL_NAMESPACE=default`. Leave `TEMPORAL_TLS_CERT` and `TEMPORAL_TLS_KEY` unset.

### 4. Deploy the web service

The `NEXT_PUBLIC_*` env vars are **inlined at build time** by Next.js, so set them **before** the first build.

In the Railway dashboard, create a new service for the web frontend:

- **+ New → GitHub repo → Root directory: `web/`**

Set variables **before triggering the build**:

| Variable | Value |
|---|---|
| `NEXT_PUBLIC_API_BASE` | `https://<backend-railway-url>` (no trailing slash) |
| `NEXT_PUBLIC_WS_BASE` | `wss://<backend-railway-url>` |
| `NEXT_PUBLIC_POSTHOG_PROJECT_TOKEN` | Optional PostHog project token for browser analytics/session replay |
| `NEXT_PUBLIC_POSTHOG_HOST` | Optional PostHog host, e.g. `https://us.i.posthog.com` |
| `NEXT_PUBLIC_POSTHOG_DISABLE_SESSION_REPLAY` | Optional kill switch; set to `true` to disable replay while keeping analytics |

Then trigger a deploy (push a commit or click **Deploy** in the dashboard). Railway uses `web/nixpacks.toml` for build + start.

### 5. Verify

- Visit `https://<web-railway-url>` — the Agent Lab UI loads.
- Go to **Settings**, paste your OpenRouter API key + Telegram bot token, and click Save.
- Go to **Runs**, pick a workflow, hit **Run** — watch live events stream in.

---

## Seed data

The backend seeds two payments workflow templates and their demo agents on first startup (lifespan runs `init_db` then the seeder is triggered by `make seed` locally). On Railway the DB is created fresh on first deploy; run the seeder via:

```bash
railway run --service agent-lab-backend uv run python -m app.seeds.run
```

---

## Updating

Push new commits to the branch Railway is tracking — it redeploys automatically.

For the web service, any change to `NEXT_PUBLIC_*` env vars requires a **new build** (redeploy) to take effect.

---

## Temporal Cloud free trial notes

1. Sign up at [temporal.io/cloud](https://temporal.io/cloud).
2. Create a namespace (e.g. `agent-lab`).
3. Under **Certificates**, generate a CA + client cert/key pair (or use the `tcld` CLI).
4. Paste the PEM blocks into `TEMPORAL_TLS_CERT` and `TEMPORAL_TLS_KEY` as Railway env vars — Railway supports multi-line values.
5. The gRPC endpoint is shown on the namespace page (format: `<namespace>.<account>.tmprl.cloud:7233`).
