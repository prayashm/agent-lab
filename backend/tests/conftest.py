"""Test fixtures.

Tests run against a real Postgres instance. Set DATABASE_URL to a test database
before running (e.g. postgresql+asyncpg://postgres@localhost/agent-lab_test).
Tables are created before each test session and dropped after.
"""

from __future__ import annotations

import os
import pathlib
from collections.abc import AsyncGenerator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

# Force test config before importing the app
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://postgres@localhost/agent-lab_test")
os.environ.setdefault("OPENROUTER_API_KEY", "test-key-not-real")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "")
os.environ.setdefault("WORKSPACE_DIR", str(pathlib.Path("/tmp/agent-lab-test-workspace")))

from app.db import session as session_module  # noqa: E402
from app.db.models import Base  # noqa: E402


@pytest_asyncio.fixture(scope="session")
async def test_engine():
    url = os.environ["DATABASE_URL"]
    engine = create_async_engine(url, echo=False, future=True, poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest_asyncio.fixture
async def session_factory(test_engine):
    return async_sessionmaker(test_engine, expire_on_commit=False, autoflush=False)


@pytest_asyncio.fixture(autouse=True)
async def patch_session(monkeypatch, test_engine, session_factory):
    """Point the app's session machinery at the test engine."""
    monkeypatch.setattr(session_module, "engine", test_engine)
    monkeypatch.setattr(session_module, "SessionLocal", session_factory)

    async def clear_tables() -> None:
        async with test_engine.begin() as conn:
            for table in reversed(Base.metadata.sorted_tables):
                await conn.execute(table.delete())

    await clear_tables()
    try:
        yield
    finally:
        await clear_tables()


@pytest_asyncio.fixture
async def client(patch_session) -> AsyncGenerator[AsyncClient, None]:
    """An httpx AsyncClient wired to the FastAPI app — without lifespan
    (so we don't try to connect to Temporal / start the poller)."""
    from app.main import create_app

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture
def sample_agent_payload() -> dict:
    return {
        "name": "TestAgent",
        "role": "Tester",
        "system_prompt": "You are a test.",
        "model": "openrouter/moonshotai/kimi-k2",
        "tools": ["web_search", "memory_read", "memory_write"],
        "channels": ["telegram"],
        "schedule": None,
        "memory_enabled": True,
        "guardrails": [{"kind": "max_words", "value": 100}],
        "skills": [],
        "interaction_rules": "Keep it short.",
    }
