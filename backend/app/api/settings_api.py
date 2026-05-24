"""Settings API — lets the UI inspect (and update) runtime config.

Updates write to a local `.env` file at the repo root so they persist across
restarts. We re-read `get_settings()` after mutating.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import dotenv_values
from fastapi import APIRouter

from app.api.schemas import SettingsRead, SettingsUpdate
from app.config import get_settings

router = APIRouter(prefix="/api/settings", tags=["settings"])


def _env_path() -> Path:
    # repo root .env (two levels up from backend/app/api/)
    here = Path(__file__).resolve()
    return here.parent.parent.parent.parent / ".env"


def _write_env(updates: dict[str, str]) -> None:
    path = _env_path()
    existing = dotenv_values(path) if path.exists() else {}
    existing.update({k: v for k, v in updates.items() if v is not None})
    lines = [f"{k}={v}" for k, v in existing.items() if v is not None]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    for k, v in updates.items():
        if v is not None:
            os.environ[k] = v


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
    if upd:
        _write_env(upd)
        # Refresh cached settings
        get_settings.cache_clear()  # type: ignore[attr-defined]
    return await read_settings()
