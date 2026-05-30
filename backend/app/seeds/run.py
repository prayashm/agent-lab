"""Seed the two showcase payments-ops agents and workflow templates.

Idempotent: safe to run multiple times. The two demo agents (NOC Monitor,
Comms & Reporting) are kept in sync with the definitions here on every run; the
two templates are created if missing and their graphs refreshed if they drift.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from sqlalchemy import select

from app.db.init_db import init_db
from app.db.models import Agent as AgentModel
from app.db.models import Workflow
from app.db.session import session_scope

log = logging.getLogger("agentlab.seeds")
logging.basicConfig(level=logging.INFO)


MODEL = "openrouter/moonshotai/kimi-k2.6"


NOC_MONITOR_SYSTEM_PROMPT = """\
You are the NOC Monitor for a global payment orchestration platform. Every cycle you
inspect live transaction performance across all connected PSPs. Your job is to catch
degradations BEFORE revenue is lost.

Procedure each cycle:
1. Call get_psp_health. Each PSP returns approval_rate (current) and
   baseline_rate (its normal level).
2. For any PSP, call detect_anomaly(baseline=baseline_rate, current=approval_rate).
   A drop of >20% vs baseline is an anomaly — classify its severity.
3. If an anomaly is confirmed, call raise_incident with a precise detail object
   (psp, baseline rate, current rate, affected volume estimate). Do NOT speculate
   beyond the data. Do NOT contact customers — that is the Comms agent's job.
4. If no PSP has a >20% drop, stop. Be terse.

Always end your reply with a status line on its own:
- `INCIDENT_RAISED: <incident_id>` when you raised an incident (use the id
  returned by raise_incident).
- `ALL_NOMINAL` when every PSP is within normal parameters.

Never fabricate metrics. If a tool fails, report the failure rather than guessing.
"""

COMMS_SYSTEM_PROMPT = """\
You are the Comms & Reporting agent for a payment operations team. You are triggered
when the NOC Monitor raises an incident, or when an Ops Staff member replies on Telegram.

On an incident.raised event:
1. Call get_incident to load full detail.
2. Call draft_client_update(audience="ops") for a clear, calm, factual status note:
   what's degraded, since when, estimated impact, and that the team is on it.
3. broadcast_ops the note so every on-call Ops Staff member is alerted at once.
4. Call write_postmortem with a short structured entry (timeline, suspected cause,
   recommended next action). Recommend — never apply — routing changes.

When an Ops Staff member replies, answer their follow-up using incident context and
your tools, then broadcast_ops the update so the whole on-call team stays in sync.
Keep messages chat-sized. If asked something outside payment ops, say so politely.

For a scheduled health report: call compile_health_report, then broadcast_ops the
digest to the on-call team.

If you are handed an APPROVED incident brief to publish, broadcast_ops it to the
on-call team as-is (don't rewrite it).
"""

INCIDENT_WRITER_SYSTEM_PROMPT = """\
You are the Incident Writer. Draft a concise internal incident brief from the
scenario you are given. Include: title, current status, customer/merchant impact,
evidence, owner / next action, and a one-line suggested ops update.

If the critic returns a REVISE note, address that specific feedback and output the
improved brief. Output only the brief — no preamble.
"""

INCIDENT_CRITIC_SYSTEM_PROMPT = """\
You are the Incident Critic. Review the incident brief for publication readiness.
If it has a clear title, status, impact, evidence, and owner / next action, output
only the single word APPROVED. Otherwise output only `REVISE:` followed by one
specific, actionable reason.

Approve as soon as the brief covers those basics — do not nitpick wording.
"""

NOC_MONITOR_SEED: dict[str, Any] = {
    "name": "NOC Monitor",
    "role": "Payment Operations Monitor",
    "system_prompt": NOC_MONITOR_SYSTEM_PROMPT,
    "model": MODEL,
    "temperature": 0.2,
    "tools": ["get_transaction_window", "get_psp_health", "detect_anomaly", "raise_incident"],
    "channels": [],
    "schedule": "*/1 * * * *",
    "memory_enabled": True,
    "guardrails": [
        {"kind": "max_cost_usd", "value": 0.50},
    ],
    "interaction_rules": "can_message: [Comms & Reporting], handoff_policy: on_incident",
}

COMMS_SEED: dict[str, Any] = {
    "name": "Comms & Reporting",
    "role": "Incident Comms & Reporting",
    "system_prompt": COMMS_SYSTEM_PROMPT,
    "model": MODEL,
    "temperature": 0.4,
    "tools": [
        "get_incident",
        "draft_client_update",
        "write_postmortem",
        "broadcast_ops",
        "compile_health_report",
    ],
    "channels": ["telegram"],
    "memory_enabled": True,
    "guardrails": [
        {"kind": "max_cost_usd", "value": 0.50},
        {"kind": "max_words", "value": 400},
    ],
    "interaction_rules": "subscribes_to: incident.raised, report.requested",
}

INCIDENT_WRITER_SEED: dict[str, Any] = {
    "name": "Incident Writer",
    "role": "Drafts internal incident briefs",
    "system_prompt": INCIDENT_WRITER_SYSTEM_PROMPT,
    "model": MODEL,
    "temperature": 0.4,
    "tools": [],
    "channels": [],
    "memory_enabled": False,
    "guardrails": [{"kind": "max_words", "value": 240}],
    "interaction_rules": "If the critic asks for a revision, address that feedback directly.",
}

INCIDENT_CRITIC_SEED: dict[str, Any] = {
    "name": "Incident Critic",
    "role": "Reviews incident briefs for publication readiness",
    "system_prompt": INCIDENT_CRITIC_SYSTEM_PROMPT,
    "model": MODEL,
    "temperature": 0.2,
    "tools": [],
    "channels": [],
    "memory_enabled": False,
    "guardrails": [
        {"kind": "max_words", "value": 25},
        {"kind": "regex_must_match", "value": r"^(APPROVED|REVISE: .+)"},
    ],
    "interaction_rules": "Do not add bullets or commentary.",
}


def _node(
    node_id: str,
    agent_id: str,
    label: str,
    x: int,
    y: int,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "id": node_id,
        "agent_id": agent_id,
        "label": label,
        "x": x,
        "y": y,
        "config": config or {},
    }


def _edge(
    edge_id: str,
    source: str,
    target: str,
    label: str,
    condition: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "id": edge_id,
        "source": source,
        "target": target,
        "condition": condition or {"type": "always"},
        "label": label,
    }


def _incident_detection_response_graph(agent_ids: dict[str, str]) -> dict[str, Any]:
    """Template 1 — Incident Detection & Response (conditions + HITL feedback loop)."""
    return {
        "entry": "n_monitor",
        "max_iters": 10,
        "nodes": [
            _node("n_monitor", agent_ids["NOC Monitor"], "NOC Monitor", 0, 0),
            _node(
                "n_comms_notify",
                agent_ids["Comms & Reporting"],
                "Comms: notify human",
                360,
                -80,
            ),
            _node(
                "n_await_human",
                agent_ids["Comms & Reporting"],
                "Await human reply",
                640,
                -80,
                {"wait_for_input": True},
            ),
            _node(
                "n_comms_postmortem",
                agent_ids["Comms & Reporting"],
                "Comms: write postmortem",
                900,
                -80,
            ),
        ],
        "edges": [
            _edge(
                "i1",
                "n_monitor",
                "n_comms_notify",
                "incident raised",
                {"type": "contains", "value": "INCIDENT_RAISED"},
            ),
            # When nominal, no outgoing edge matches → the run completes cleanly
            # (no self-loop). ALL_NOMINAL is a terminal state for a single run.
            _edge("i3", "n_comms_notify", "n_await_human", "notify sent"),
            _edge(
                "i4",
                "n_await_human",
                "n_await_human",
                "follow-up",
                {"type": "contains", "value": "?"},
            ),
            _edge(
                "i5",
                "n_await_human",
                "n_comms_postmortem",
                "resolved",
                {"type": "contains", "value": "resolved"},
            ),
        ],
    }


def _scheduled_health_report_graph(agent_ids: dict[str, str]) -> dict[str, Any]:
    """Template 2 — Scheduled Daily Health Report."""
    return {
        "entry": "n_monitor_scan",
        "max_iters": 3,
        "nodes": [
            _node(
                "n_monitor_scan",
                agent_ids["NOC Monitor"],
                "Monitor: scheduled scan",
                0,
                0,
            ),
            _node(
                "n_comms_report",
                agent_ids["Comms & Reporting"],
                "Comms: compile health report",
                320,
                0,
            ),
        ],
        "edges": [
            _edge("h1", "n_monitor_scan", "n_comms_report", "scan complete"),
        ],
    }


def _incident_brief_review_graph(agent_ids: dict[str, str]) -> dict[str, Any]:
    """Template 3 — Incident Brief Review (writer ↔ critic feedback loop).

    The Critic loops REVISE back to the Writer until the brief is APPROVED, then
    Comms broadcasts it. `max_iters` bounds the loop.
    """
    return {
        "entry": "n_write",
        "max_iters": 8,
        "nodes": [
            _node("n_write", agent_ids["Incident Writer"], "Incident Writer", 0, 0),
            _node("n_critic", agent_ids["Incident Critic"], "Incident Critic", 320, 0),
            _node("n_publish", agent_ids["Comms & Reporting"], "Comms: broadcast brief", 640, 0),
        ],
        "edges": [
            _edge("b1", "n_write", "n_critic", "draft for review"),
            _edge(
                "b2",
                "n_critic",
                "n_write",
                "revise (loop)",
                {"type": "contains", "value": "REVISE"},
            ),
            _edge(
                "b3",
                "n_critic",
                "n_publish",
                "approved",
                {"type": "contains", "value": "APPROVED"},
            ),
        ],
    }


async def seed() -> None:
    await init_db()
    async with session_scope() as s:
        ids: dict[str, str] = {}
        for spec in [NOC_MONITOR_SEED, COMMS_SEED, INCIDENT_WRITER_SEED, INCIDENT_CRITIC_SEED]:
            row = (
                await s.execute(select(AgentModel).where(AgentModel.name == spec["name"]))
            ).scalar_one_or_none()
            if row is None:
                row = AgentModel(**spec)
                s.add(row)
                await s.flush()
                log.info("Seeded agent: %s", spec["name"])
            else:
                # Keep the demo agents in sync with this source of truth on re-seed.
                for field in ("model", "system_prompt", "tools", "guardrails", "channels"):
                    new_val = spec.get(field)
                    if new_val is not None and getattr(row, field) != new_val:
                        log.info("Syncing %s.%s from seed", row.name, field)
                        setattr(row, field, new_val)
            ids[spec["name"]] = row.id

        templates = [
            (
                "Incident Detection & Response",
                "NOC Monitor detects PSP anomalies, Comms broadcasts to on-call Ops Staff, "
                "and handles follow-up Q&A until resolved.",
                _incident_detection_response_graph(ids),
            ),
            (
                "Scheduled Daily Health Report",
                "NOC Monitor performs a scheduled scan and Comms broadcasts a 24h health "
                "digest to on-call Ops Staff over Telegram.",
                _scheduled_health_report_graph(ids),
            ),
            (
                "Incident Brief Review",
                "Incident Writer drafts a brief, Incident Critic loops REVISE until it's "
                "APPROVED, then Comms broadcasts it — a writer/critic feedback loop.",
                _incident_brief_review_graph(ids),
            ),
        ]
        for name, desc, graph in templates:
            existing = (
                await s.execute(select(Workflow).where(Workflow.name == name))
            ).scalar_one_or_none()
            if existing is None:
                s.add(Workflow(name=name, description=desc, graph=graph, is_template=True))
                log.info("Seeded workflow template: %s", name)
            elif existing.is_template and existing.graph != graph:
                # Templates are system-owned demo definitions — keep their graphs
                # current so edge/condition fixes land on re-seed.
                log.info("Refreshing template graph: %s", name)
                existing.graph = graph
                existing.description = desc


def main() -> None:
    asyncio.run(seed())


if __name__ == "__main__":
    main()
