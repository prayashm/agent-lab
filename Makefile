.PHONY: dev install backend frontend temporal worker seed test fmt clean kill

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

test:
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
	@rm -rf backend/.venv backend/agentlab.db backend/agentlab.db-journal .temporal $(LOGDIR) workspace
