"""Settings API — lets the UI inspect and update runtime config.

Updates are persisted to the `app_settings` table in Postgres so they survive
redeployments. On each startup, main.py calls load_into_env() to restore them
into os.environ before the worker and poller start.
"""

from __future__ import annotations

import logging
import os

from fastapi import APIRouter, HTTPException

from app.api.schemas import SettingsRead, SettingsUpdate
from app.config import get_settings
from app.db.app_settings import upsert
from app.runtime.posthog_client import get_posthog

log = logging.getLogger("agentlab.settings")
router = APIRouter(prefix="/api/settings", tags=["settings"])


def _invalidate_runtime_caches() -> None:
    """Drop cached provider/bot singletons so the next call picks up new keys."""
    from app.runtime import agent_factory, tools

    agent_factory._model_cache.clear()
    tools._telegram_client_singleton = None


@router.get("", response_model=SettingsRead)
async def read_settings() -> SettingsRead:
    s = get_settings()
    return SettingsRead(
        openrouter_api_key_set=bool(s.openrouter_api_key),
        telegram_bot_token_set=bool(s.telegram_bot_token),
        default_model=s.default_model,
    )


@router.patch("", response_model=SettingsRead)
async def update_settings(payload: SettingsUpdate) -> SettingsRead:
    updates: dict[str, str] = {}
    if payload.openrouter_api_key is not None:
        updates["OPENROUTER_API_KEY"] = payload.openrouter_api_key
    if payload.telegram_bot_token is not None:
        updates["TELEGRAM_BOT_TOKEN"] = payload.telegram_bot_token
    if payload.default_model is not None:
        updates["DEFAULT_MODEL"] = payload.default_model

    if not updates:
        return await read_settings()

    try:
        for key, value in updates.items():
            await upsert(key, value)
            os.environ[key] = value
        get_settings.cache_clear()  # type: ignore[attr-defined]
        _invalidate_runtime_caches()
        log.info("Settings updated: %s", sorted(updates.keys()))
        ph = get_posthog()
        if ph:
            ph.capture(
                "settings_updated",
                distinct_id=get_settings().posthog_distinct_id,
                properties={"updated_keys": sorted(updates.keys())},
            )
    except Exception as e:  # noqa: BLE001
        log.exception("Settings update failed")
        raise HTTPException(status_code=500, detail=f"Failed to save settings: {e}") from e

    return await read_settings()
