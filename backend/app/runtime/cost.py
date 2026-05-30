"""Token + cost accounting helpers, backed by LiteLLM's pricing tables."""

from __future__ import annotations

from typing import Any


# Approximate OpenRouter list prices (USD per token) for models LiteLLM doesn't
# map yet. Keyed by a substring of the model slug. Used only as a fallback so the
# Live Monitor shows a realistic non-zero cost instead of $0.00.
_FALLBACK_PRICES: dict[str, tuple[float, float]] = {
    # Moonshot Kimi K2 family on OpenRouter (~$0.55/M in, ~$2.20/M out).
    "kimi-k2": (0.55e-6, 2.20e-6),
}


def estimate_cost(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    """Compute USD cost for a step.

    Tries LiteLLM's pricing tables first (covering OpenAI/Anthropic/etc., with the
    LiteLLM `openrouter/` prefix stripped so the bare slug resolves). Falls back to
    `_FALLBACK_PRICES` for models LiteLLM doesn't map (e.g. Kimi K2). Returns 0.0
    only when nothing matches — cost is observability, never an execution blocker.
    """
    candidates = [model]
    if model.startswith("openrouter/"):
        candidates.append(model.split("openrouter/", 1)[1])

    try:
        from litellm import cost_per_token

        for name in candidates:
            try:
                prompt_cost, completion_cost = cost_per_token(
                    model=name,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                )
                total = float(prompt_cost + completion_cost)
                if total > 0:
                    return total
            except Exception:  # noqa: BLE001 — try the next candidate / fallback
                continue
    except Exception:  # noqa: BLE001 — litellm unavailable
        pass

    slug = model.lower()
    for key, (in_rate, out_rate) in _FALLBACK_PRICES.items():
        if key in slug:
            return prompt_tokens * in_rate + completion_tokens * out_rate
    return 0.0


def extract_usage(usage_obj: Any) -> tuple[int, int, int]:
    """Read prompt/completion/total tokens off a Pydantic AI usage object."""
    if usage_obj is None:
        return 0, 0, 0
    # Pydantic AI usage exposes input_tokens / output_tokens / total_tokens
    p = getattr(usage_obj, "input_tokens", None) or getattr(usage_obj, "prompt_tokens", 0) or 0
    c = getattr(usage_obj, "output_tokens", None) or getattr(usage_obj, "completion_tokens", 0) or 0
    t = getattr(usage_obj, "total_tokens", None) or (p + c)
    return int(p), int(c), int(t)
