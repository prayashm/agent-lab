from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=[".env", "../.env"],
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # LLM
    openrouter_api_key: str = ""
    default_model: str = "openrouter/moonshotai/kimi-k2.6"

    # Telegram
    telegram_bot_token: str = ""

    # Temporal
    temporal_host: str = "localhost:7233"
    temporal_namespace: str = "default"
    temporal_task_queue: str = "agent-lab-tq"

    # Backend
    database_url: str
    backend_host: str = "0.0.0.0"
    backend_port: int = 8000
    workspace_dir: str = "./workspace"
    api_secret: str = ""  # Shared secret for web→backend auth; empty = disabled

    # PostHog
    posthog_project_token: str = ""
    posthog_host: str = "https://us.i.posthog.com"
    posthog_disabled: bool = False
    posthog_distinct_id: str = "system"

    @property
    def workspace_path(self) -> Path:
        p = Path(self.workspace_dir).resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p


@lru_cache
def get_settings() -> Settings:
    return Settings()
