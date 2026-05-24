# TODO — resume here

Last session: renamed `Yuno → agent-lab` everywhere, moved the challenge PDF to a gitignored `docs-internal/`, added Postgres support (asyncpg dep + URL normalization in `app/db/session.py`). 40 tests still green.

## Done

- ✅ Moved `Yuno AI Engineer Challenge.pdf` → `docs-internal/challenge.pdf` (gitignored)
- ✅ Replaced every `Yuno` / `yuno` reference in tracked files: configs, logger names, DB defaults (`app.db`), task queue (`agent-lab-tq`), pyproject, package.json, sidebar/title/README. Regenerated `backend/uv.lock`.
- ✅ Postgres support: added `asyncpg` + `greenlet` deps; `_normalize_database_url()` in `app/db/session.py` handles Railway's `postgres://` style and bare `postgresql://`. Auto-adds `pool_pre_ping` on Postgres URLs.

## Remaining

### 1. Commit the rename + Postgres work
```bash
cd /Users/prayash/learn/yuno
git add -A
git status
git commit -m "refactor: rename to agent-lab, add asyncpg + Railway PG URL normalization"
```

### 2. Railway deploy config (task #11)
Two services on Railway: backend (Python) + web (Node).
- **Backend service:**
  - Root: `backend/`
  - Build: `uv sync` (Railway auto-detects via Nixpacks if `pyproject.toml` is at root). Add `backend/nixpacks.toml` or `backend/railway.json` for explicit control.
  - Start: `uv run python -m app.main` (or migrate to a `Procfile` with `gunicorn`/`uvicorn` direct).
  - Env vars to set on Railway: `OPENROUTER_API_KEY`, `TELEGRAM_BOT_TOKEN`, `DEFAULT_MODEL`, `TEMPORAL_HOST` (Temporal Cloud endpoint), `TEMPORAL_NAMESPACE`, `TEMPORAL_TASK_QUEUE=agent-lab-tq`, `DATABASE_URL` (auto-provided by the PG add-on), `WORKSPACE_DIR=/tmp/workspace` (containers are ephemeral — workspace is fine in tmpfs unless you want a volume).
  - Add Railway **Postgres add-on** to the project; Railway auto-injects `DATABASE_URL`.
  - Note: WebSockets work on Railway out of the box; nothing to configure.
  - **Temporal:** sign up at [temporal.io/cloud](https://temporal.io/cloud) → create a namespace → grab the gRPC endpoint (e.g. `agent-lab.abcde.tmprl.cloud:7233`). Temporal Cloud needs mTLS — see Temporal SDK docs for client cert handling. If trial setup is painful, the simpler fallback is to strip Temporal for the deploy (see TODO).
- **Web service:**
  - Root: `web/`
  - Build: `pnpm install && pnpm build`
  - Start: `pnpm start` (Next.js production server)
  - Env vars: `NEXT_PUBLIC_API_BASE=https://<backend-railway-url>`, `NEXT_PUBLIC_WS_BASE=wss://<backend-railway-url>`
  - Important: those `NEXT_PUBLIC_*` vars are inlined at build time, so they must be set in Railway **before** the first build.
- **Files to add:**
  - `backend/railway.json` or `backend/nixpacks.toml` (build/start commands)
  - `web/railway.json` or `web/nixpacks.toml`
  - `docs/DEPLOY.md` — step-by-step: create project, add PG, add backend service from `backend/`, add web service from `web/`, set env vars, deploy.

### 3. Temporal Cloud wiring
- Add mTLS support in `backend/app/temporal_app/worker.py`:
  ```python
  from temporalio.service import TLSConfig
  tls = TLSConfig(
      client_cert=os.environ["TEMPORAL_TLS_CERT"].encode(),
      client_private_key=os.environ["TEMPORAL_TLS_KEY"].encode(),
  ) if os.environ.get("TEMPORAL_TLS_CERT") else False
  _client = await Client.connect(s.temporal_host, namespace=s.temporal_namespace, tls=tls)
  ```
- New env vars: `TEMPORAL_TLS_CERT`, `TEMPORAL_TLS_KEY` (paste the PEM blocks; Railway env supports multi-line).
- Test locally with `tls=False` against `localhost:7233` to confirm the conditional doesn't regress dev.

### 4. Rewrite git commit history (task #12)
Two old commits still have `Yuno` in their messages:
```
3083e34 chore: scaffold repo with Makefile, env example, gitignore, backend pyproject
   (body mentions "Yuno AI Engineer Hiring Challenge")
243fbf1 docs: architecture, setup, extending guides + polished top-level README
   (body mentions "Yuno AI Engineer Hiring Challenge")
```
Plus the file rename of `Yuno AI Engineer Challenge.pdf` is in the history.

Use `git filter-repo` (modern replacement for `filter-branch`):
```bash
brew install git-filter-repo
cd /Users/prayash/learn/yuno
# Scrub commit messages
git filter-repo --replace-message <(cat <<'EOF'
Yuno AI Engineer Hiring Challenge==>AI Agent Orchestration reference implementation
Yuno AI Engineer Challenge==>AI Agent Orchestration reference implementation
Yuno==>Agent Lab
yuno==>agent-lab
EOF
)
# Scrub the file from history (it's already removed from current tree)
git filter-repo --invert-paths --path "Yuno AI Engineer Challenge.pdf"
```
After rewriting, sanity-check: `git log --all --full-history --oneline | grep -iE "yuno"` should return empty. Then force-push (or push to a new fresh repo since nothing's been pushed yet).

### 5. Final smoke / submission
- Push to a fresh GitHub repo named `agent-lab` (or whatever).
- Deploy on Railway → grab the public web URL.
- Record the demo video against the deployed URL.
- Update `README.md` with the live URL at the top.

## Open questions for next session

- Do you want me to switch the workspace dir to a Railway **volume** mount for persistence, or is `/tmp/workspace` (ephemeral, wiped on redeploy) fine for the demo?
- For Temporal Cloud mTLS, do you want me to load certs from disk paths or paste them as env vars? Env vars work but the PEMs are multi-line.
- After history rewrite, do you want to keep `main` or push to a new branch / new repo first?

## Service state (when you resume)

- All local services (`make dev`) were stopped before the rename.
- Run `make dev` to restart Temporal + backend + web.
- `app.db` was deleted in the last session; `make seed` will rebuild it.
