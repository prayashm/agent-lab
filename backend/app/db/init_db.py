from __future__ import annotations

import logging

from sqlalchemy import text

from app.db.models import Base
from app.db.session import engine

log = logging.getLogger(__name__)

# Columns added after the initial schema — applied via ALTER TABLE IF NOT EXISTS
# so the app can start against both a fresh DB and an existing one.
_ADDITIVE_MIGRATIONS = [
    # agents table additions
    "ALTER TABLE agents ADD COLUMN IF NOT EXISTS temperature REAL NOT NULL DEFAULT 0.3",
    # new tables are handled by create_all; only column additions need explicit migration
]


async def init_db() -> None:
    """Create tables + apply additive column migrations (idempotent)."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        for stmt in _ADDITIVE_MIGRATIONS:
            try:
                await conn.execute(text(stmt))
            except Exception as exc:  # noqa: BLE001
                log.warning("Migration skipped (%s): %s", stmt[:60], exc)
