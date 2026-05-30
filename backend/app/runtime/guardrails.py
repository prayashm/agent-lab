"""Guardrail validators applied to agent outputs via Pydantic AI's output_validator.

A guardrail is a dict like:
    {"kind": "max_words", "value": 500}
    {"kind": "forbid_substring", "value": "lorem"}
    {"kind": "regex_must_match", "value": r"^\\s*#"}
    {"kind": "regex_forbid", "value": r"\\b\\d{3}-\\d{2}-\\d{4}\\b"}  # SSN-like
    {"kind": "max_cost_usd", "value": 0.50}   # cumulative cost cap per run step
"""

from __future__ import annotations

import re
from typing import Any


class GuardrailViolation(ValueError):
    """Raised when an output violates a configured guardrail.

    Pydantic AI catches ModelRetry / ValueError from output validators and
    re-prompts the model. We use ValueError to keep things simple.
    """


class CostCapExceeded(RuntimeError):
    """Raised when an agent step exceeds its max_cost_usd guardrail.

    Unlike GuardrailViolation (which triggers Pydantic AI retries), this is a
    hard stop — the orchestrator catches it and marks the run failed/escalated.
    """


def _check_one(rule: dict[str, Any], text: str) -> str | None:
    kind = rule.get("kind")
    value = rule.get("value")
    if kind == "max_words":
        try:
            limit = int(value)
        except (TypeError, ValueError):
            return None
        words = len(text.split())
        if words > limit:
            return f"Output is {words} words; the limit is {limit}. Trim it."
    elif kind == "forbid_substring":
        if isinstance(value, str) and value and value.lower() in text.lower():
            return f"Output must not contain the substring {value!r}."
    elif kind == "regex_must_match":
        if isinstance(value, str) and not re.search(value, text):
            return f"Output must match the regex {value!r}."
    elif kind == "regex_forbid":
        if isinstance(value, str) and re.search(value, text):
            return f"Output must not contain text matching {value!r}."
    # max_cost_usd is checked by check_cost_cap, not via text validation
    return None


def check_cost_cap(rules: list[dict[str, Any]], cost_usd: float) -> None:
    """Raise CostCapExceeded if cost_usd exceeds a max_cost_usd rule."""
    for rule in rules or []:
        if rule.get("kind") == "max_cost_usd":
            try:
                cap = float(rule["value"])
            except (KeyError, TypeError, ValueError):
                continue
            if cost_usd > cap:
                raise CostCapExceeded(
                    f"Step cost ${cost_usd:.4f} exceeds guardrail cap ${cap:.2f}."
                )


def validate_output(text: str, rules: list[dict[str, Any]]) -> None:
    """Raise GuardrailViolation if any rule fails. Returns None on success."""
    for rule in rules or []:
        msg = _check_one(rule, text)
        if msg:
            raise GuardrailViolation(msg)


def render_rules_for_prompt(rules: list[dict[str, Any]]) -> str:
    """Human-readable rendering of guardrails to append to the system prompt."""
    if not rules:
        return ""
    lines = ["You must follow these output rules:"]
    for r in rules:
        kind = r.get("kind")
        value = r.get("value")
        if kind == "max_words":
            lines.append(f"- Use at most {value} words.")
        elif kind == "forbid_substring":
            lines.append(f"- Do not use the substring {value!r}.")
        elif kind == "regex_must_match":
            lines.append(f"- Output must match the regex `{value}`.")
        elif kind == "regex_forbid":
            lines.append(f"- Output must not match the regex `{value}`.")
        elif kind == "max_cost_usd":
            lines.append(f"- This step has a cost cap of ${value} USD.")
    return "\n".join(lines)
