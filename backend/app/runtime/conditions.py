"""Edge-condition evaluator for workflow graphs.

An edge condition is a dict:
    {"type": "always"}
    {"type": "contains", "value": "faq", "case_sensitive": false}
    {"type": "regex", "pattern": "..."}
    {"type": "equals", "value": "..."}
    {"type": "iter_lt", "value": 3}     # fire if the source node has run < N times
    {"type": "iter_gte", "value": 3}    # exit-loop sibling

The evaluator gets the latest output text and a counter map.
"""

from __future__ import annotations

import re
from typing import Any


def evaluate(
    cond: dict[str, Any] | None,
    *,
    output: str,
    iter_counts: dict[str, int],
    source_node: str,
) -> bool:
    if not cond or cond.get("type") in (None, "always", ""):
        return True
    t = cond.get("type")
    if t == "contains":
        v = str(cond.get("value", ""))
        if cond.get("case_sensitive"):
            return v in output
        return v.lower() in output.lower()
    if t == "regex":
        pat = str(cond.get("pattern", ""))
        return bool(re.search(pat, output))
    if t == "equals":
        return str(cond.get("value", "")).strip() == output.strip()
    if t == "iter_lt":
        return iter_counts.get(source_node, 0) < int(cond.get("value", 0))
    if t == "iter_gte":
        return iter_counts.get(source_node, 0) >= int(cond.get("value", 0))
    return False
