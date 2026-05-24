"""Token + cost accounting helpers, backed by LiteLLM's pricing tables."""

from __future__ import annotations

from typing import Any


def estimate_cost(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    """Compute USD cost using LiteLLM's pricing tables.

    Falls back to 0.0 if the model is unknown to LiteLLM. We never block agent
    execution on cost computation — it's observability, not enforcement.
    """
    try:
        from litellm import cost_per_token

        prompt_cost, completion_cost = cost_per_token(
            model=model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )
        return float(prompt_cost + completion_cost)
    except Exception:  # noqa: BLE001
        return 0.0


def extract_usage(usage_obj: Any) -> tuple[int, int, int]:
    """Read prompt/completion/total tokens off a Pydantic AI usage object."""
    if usage_obj is None:
        return 0, 0, 0
    # Pydantic AI usage exposes input_tokens / output_tokens / total_tokens
    p = getattr(usage_obj, "input_tokens", None) or getattr(usage_obj, "prompt_tokens", 0) or 0
    c = (
        getattr(usage_obj, "output_tokens", None)
        or getattr(usage_obj, "completion_tokens", 0)
        or 0
    )
    t = getattr(usage_obj, "total_tokens", None) or (p + c)
    return int(p), int(c), int(t)
