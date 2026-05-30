"""PostHog analytics client — singleton instance for the backend."""

from __future__ import annotations

import atexit
import logging

from posthog import Posthog

from app.config import get_settings

log = logging.getLogger("agentlab.posthog")

_client: Posthog | None = None


def get_posthog() -> Posthog | None:
    """Return the PostHog client, or None if analytics are disabled."""
    return _client


def init_posthog() -> None:
    global _client
    s = get_settings()
    if s.posthog_disabled or not s.posthog_project_token:
        log.info("PostHog analytics disabled or token not set; skipping init")
        return
    _client = Posthog(
        project_api_key=s.posthog_project_token,
        host=s.posthog_host,
        enable_exception_autocapture=True,
    )
    atexit.register(_client.shutdown)
    _client.set(
        distinct_id=s.posthog_distinct_id,
        properties={"platform": "agent-lab", "default_model": s.default_model},
    )
    log.info("PostHog analytics initialized (host=%s)", s.posthog_host)


def shutdown_posthog() -> None:
    if _client is not None:
        _client.shutdown()
