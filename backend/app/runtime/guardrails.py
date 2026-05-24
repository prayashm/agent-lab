"""Guardrail validators applied to agent outputs via Pydantic AI's output_validator.

A guardrail is a dict like:
    {"kind": "max_words", "value": 500}
    {"kind": "forbid_substring", "value": "lorem"}
    {"kind": "regex_must_match", "value": r"^\\s*#"}
    {"kind": "regex_forbid", "value": r"\\b\\d{3}-\\d{2}-\\d{4}\\b"}  # SSN-like
"""

from __future__ import annotations

import re
from typing import Any


class GuardrailViolation(ValueError):
    """Raised when an output violates a configured guardrail.

    Pydantic AI catches ModelRetry / ValueError from output validators and
    re-prompts the model. We use ValueError to keep things simple.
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
    return None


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
    return "\n".join(lines)
