from __future__ import annotations

import logging
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import agents as agents_api
from app.api import inbox as inbox_api
from app.api import messages as messages_api
from app.api import runs as runs_api
from app.api import settings_api
from app.api import workflows as workflows_api
from app.api import ws as ws_api
from app.channels.telegram_poller import start_telegram_poller, stop_telegram_poller
from app.config import get_settings
from app.db.app_settings import load_into_env
from app.db.init_db import init_db
from app.runtime.posthog_client import init_posthog, shutdown_posthog
from app.temporal_app.worker import start_worker, stop_worker

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    await load_into_env()
    get_settings.cache_clear()  # type: ignore[attr-defined]
    init_posthog()
    await start_worker()
    await start_telegram_poller()
    try:
        yield
    finally:
        await stop_telegram_poller()
        await stop_worker()
        shutdown_posthog()


def create_app() -> FastAPI:
    s = get_settings()
    # Disable interactive docs in production (when API_SECRET is configured).
    docs_url = None if s.api_secret else "/docs"
    redoc_url = None if s.api_secret else "/redoc"

    app = FastAPI(
        title="Agent Lab Orchestrator",
        lifespan=lifespan,
        docs_url=docs_url,
        redoc_url=redoc_url,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*", "X-API-Key"],
    )

    @app.middleware("http")
    async def require_api_key(request: Request, call_next):
        secret = get_settings().api_secret
        if (
            secret
            and request.method != "OPTIONS"
            and request.url.path.startswith("/api/")
            and request.url.path != "/api/health"
        ):
            if request.headers.get("X-API-Key") != secret:
                return JSONResponse({"detail": "Unauthorized"}, status_code=401)
        return await call_next(request)

    app.include_router(agents_api.router)
    app.include_router(inbox_api.router)
    app.include_router(workflows_api.router)
    app.include_router(runs_api.router)
    app.include_router(messages_api.router)
    app.include_router(settings_api.router)
    app.include_router(ws_api.router)

    @app.get("/api/health")
    async def health() -> dict:
        return {"ok": True}

    return app


app = create_app()


if __name__ == "__main__":
    s = get_settings()
    uvicorn.run("app.main:app", host=s.backend_host, port=s.backend_port, reload=False)
