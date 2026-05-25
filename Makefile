.PHONY: dev install backend frontend temporal worker seed test test-db fmt clean kill upgrade-deps

# Rolling 14-day cutoff for supply chain safety (cross-platform via Python)
CUTOFF_14D := $(shell python3 -c "from datetime import datetime,timezone,timedelta; print((datetime.now(timezone.utc)-timedelta(days=14)).strftime('%Y-%m-%dT%H:%M:%SZ'))")

ROOT := $(shell pwd)
LOGDIR := $(ROOT)/.logs

install:
	@echo "==> Installing backend deps (uv)"
	@cd backend && uv sync --extra dev
	@echo "==> Installing frontend deps (pnpm)"
	@cd web && pnpm install
	@command -v temporal >/dev/null 2>&1 || (echo "==> Installing temporal CLI (brew)" && brew install temporal)
	@test -f .env || (cp .env.example .env && echo "==> Created .env from .env.example — fill in OPENROUTER_API_KEY + TELEGRAM_BOT_TOKEN")

dev: install
	@mkdir -p $(LOGDIR)
	@$(MAKE) -j 3 _temporal _backend _frontend

_temporal:
	@echo "==> Temporal dev server (http://localhost:8233)"
	@temporal server start-dev --db-filename $(ROOT)/.temporal/dev.db --ui-port 8233 2>&1 | tee $(LOGDIR)/temporal.log

_backend:
	@sleep 2
	@echo "==> Backend (http://localhost:8000)"
	@cd backend && uv run alembic upgrade head && uv run python -m app.seeds.run && uv run python -m app.main 2>&1 | tee $(LOGDIR)/backend.log

_frontend:
	@sleep 4
	@echo "==> Frontend (http://localhost:3000)"
	@cd web && pnpm dev 2>&1 | tee $(LOGDIR)/web.log

seed:
	@cd backend && uv run python -m app.seeds.run

test-db:
	@echo "==> Ensuring local Postgres test database"
	@docker compose up -d postgres
	@docker compose exec -T postgres sh -lc 'until pg_isready -h 127.0.0.1 -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"; do sleep 1; done'
	@docker compose exec -T postgres sh -lc 'createdb -U "$$POSTGRES_USER" agent-lab_test 2>/dev/null || true'

test: test-db
	@cd backend && uv run pytest -v

fmt:
	@cd backend && uv run ruff format . && uv run ruff check --fix .
	@cd web && pnpm format 2>/dev/null || true

kill:
	@pkill -f "temporal server" || true
	@pkill -f "uvicorn" || true
	@pkill -f "next dev" || true
	@echo "Killed local services"

clean: kill
	@rm -rf backend/.venv .temporal $(LOGDIR) workspace

# Upgrade all deps, refusing packages released in the last 14 days.
# uv: --exclude-newer is a built-in resolver constraint.
# pnpm: check-dep-age.mjs queries npm for publish dates and fails on new packages.
upgrade-deps:
	@echo "==> Upgrading backend deps (excluding packages newer than $(CUTOFF_14D))"
	@cd backend && uv lock --upgrade --exclude-newer "$(CUTOFF_14D)" && uv sync --extra dev
	@echo "==> Upgrading frontend deps"
	@cd web && pnpm update --latest
	@echo "==> Checking frontend dep ages (cutoff: 14 days)"
	@cd web && node scripts/check-dep-age.mjs
