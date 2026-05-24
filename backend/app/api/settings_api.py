"""Settings API — lets the UI inspect and update runtime config.

Updates write to a local `.env` file at the repo root so they persist across
restarts. We re-read `get_settings()` after mutating and invalidate runtime
caches (the LLM provider/model cache and the Telegram bot singleton) so the
new credentials take effect immediately without a process restart.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from dotenv import dotenv_values
from fastapi import APIRouter, HTTPException

from app.api.schemas import SettingsRead, SettingsUpdate
from app.config import get_settings

log = logging.getLogger("agentlab.settings")
router = APIRouter(prefix="/api/settings", tags=["settings"])


def _env_path() -> Path:
    # repo root .env (three levels up from backend/app/api/settings_api.py)
    here = Path(__file__).resolve()
    return here.parent.parent.parent.parent / ".env"


def _write_env(updates: dict[str, str]) -> None:
    """Merge `updates` into the .env file, preserving any other existing keys.

    We rewrite the whole file as KEY=VALUE lines. Comments and blank lines are
    not preserved — that's acceptable for a runtime-managed config file. If
    the user has hand-edited comments they care about, they should keep them
    in `.env.example` (which is the documented authority).
    """
    path = _env_path()
    existing: dict[str, str] = {}
    if path.exists():
        for k, v in dotenv_values(path).items():
            if v is None:
                existing[k] = ""
            else:
                existing[k] = v
    for k, v in updates.items():
        if v is not None:
            existing[k] = v
    body = "\n".join(f"{k}={v}" for k, v in existing.items()) + "\n"
    path.write_text(body, encoding="utf-8")
    # Mirror to current process env so settings are visible immediately.
    for k, v in updates.items():
        if v is not None:
            os.environ[k] = v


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
    upd: dict[str, str] = {}
    if payload.openrouter_api_key is not None:
        upd["OPENROUTER_API_KEY"] = payload.openrouter_api_key
    if payload.telegram_bot_token is not None:
        upd["TELEGRAM_BOT_TOKEN"] = payload.telegram_bot_token
    if payload.default_model is not None:
        upd["DEFAULT_MODEL"] = payload.default_model

    if not upd:
        return await read_settings()

    try:
        _write_env(upd)
        get_settings.cache_clear()  # type: ignore[attr-defined]
        _invalidate_runtime_caches()
        log.info("Settings updated: %s", sorted(upd.keys()))
    except Exception as e:  # noqa: BLE001
        log.exception("Settings update failed")
        raise HTTPException(status_code=500, detail=f"Failed to save settings: {e}") from e

    return await read_settings()
