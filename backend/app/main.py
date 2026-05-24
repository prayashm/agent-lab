from __future__ import annotations

import logging
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import agents as agents_api
from app.api import messages as messages_api
from app.api import runs as runs_api
from app.api import settings_api
from app.api import workflows as workflows_api
from app.api import ws as ws_api
from app.channels.telegram_poller import start_telegram_poller, stop_telegram_poller
from app.config import get_settings
from app.db.init_db import init_db
from app.temporal_app.worker import start_worker, stop_worker

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    await start_worker()
    await start_telegram_poller()
    try:
        yield
    finally:
        await stop_telegram_poller()
        await stop_worker()


def create_app() -> FastAPI:
    app = FastAPI(title="Agent Lab Orchestrator", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(agents_api.router)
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
