"""DB-backed runtime settings.

AppSetting rows survive redeployments (Postgres is persistent). On startup,
load_into_env() copies them into os.environ so get_settings() picks them up.
On update, upsert() writes to DB and the caller also updates os.environ directly.
"""

from __future__ import annotations

import logging
import os

from sqlalchemy import select

from app.db.models import AppSetting
from app.db.session import session_scope

log = logging.getLogger("agentlab.app_settings")

# Keys we manage. Maps DB key → env var name.
MANAGED_KEYS: dict[str, str] = {
    "OPENROUTER_API_KEY": "OPENROUTER_API_KEY",
    "TELEGRAM_BOT_TOKEN": "TELEGRAM_BOT_TOKEN",
    "DEFAULT_MODEL": "DEFAULT_MODEL",
}


async def load_into_env() -> None:
    """Load DB-stored settings into os.environ (DB wins over existing env vars)."""
    try:
        async with session_scope() as session:
            rows = (await session.execute(select(AppSetting))).scalars().all()
        for row in rows:
            if row.key in MANAGED_KEYS and row.value:
                os.environ[MANAGED_KEYS[row.key]] = row.value
                log.info("Loaded setting from DB: %s", row.key)
    except Exception:
        log.warning("Could not load settings from DB (table may not exist yet)", exc_info=True)


async def upsert(key: str, value: str) -> None:
    """Write or update a setting in the DB."""
    async with session_scope() as session:
        row = await session.get(AppSetting, key)
        if row is None:
            session.add(AppSetting(key=key, value=value))
        else:
            row.value = value
