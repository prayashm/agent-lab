"""Seed payments-ops workflow templates and their agents.

Idempotent: safe to run multiple times. Existing rows with the same name are
left untouched so user edits are not clobbered.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from sqlalchemy import select

from app.db.init_db import init_db
from app.db.models import Agent as AgentModel
from app.db.models import MemoryNote, Workflow
from app.db.session import session_scope

log = logging.getLogger("agentlab.seeds")
logging.basicConfig(level=logging.INFO)


MODEL = "openrouter/moonshotai/kimi-k2.6"


SEED_AGENTS: list[dict[str, Any]] = [
    {
        "name": "Payment Triage",
        "role": "Telegram intake classifier for merchant payment questions",
        "system_prompt": (
            "Classify the latest merchant/support message into exactly one label: "
            "PAYMENT_ISSUE, FAQ, or ESCALATE. PAYMENT_ISSUE means a failed, delayed, "
            "declined, or missing payment where a merchant, country, provider, payment "
            "method, or transaction clue is present. FAQ means a general operational "
            "question about refunds, settlement timing, payment-method support, or retry "
            "policy. ESCALATE means legal/compliance risk, angry customer impact, missing "
            "context, or anything you cannot safely classify. Output only the label."
        ),
        "model": MODEL,
        "tools": [],
        "channels": ["telegram"],
        "guardrails": [
            {"kind": "max_words", "value": 2},
            {"kind": "regex_must_match", "value": r"^(PAYMENT_ISSUE|FAQ|ESCALATE)\s*$"},
        ],
        "interaction_rules": "Do not explain the label. Do not ask questions.",
    },
    {
        "name": "Payment Investigator",
        "role": "Investigates failed payments using deterministic demo data",
        "system_prompt": (
            "Investigate the merchant payment issue using lookup_merchant, "
            "search_transactions, and provider_status. Prefer merchant IDs or names from "
            "the conversation history; if country or payment method is present, use it as "
            "a filter. Summarize evidence in merchant-safe language. End with exactly one "
            "impact label on its own line: HIGH_IMPACT when multiple recent failures, "
            "provider degradation, or enterprise merchant impact is present; otherwise "
            "NORMAL_IMPACT."
        ),
        "model": MODEL,
        "tools": ["lookup_merchant", "search_transactions", "provider_status"],
        "channels": [],
        "guardrails": [{"kind": "max_words", "value": 220}],
        "interaction_rules": "Do not invent transaction IDs, providers, or incident IDs.",
    },
    {
        "name": "Merchant Responder",
        "role": "Drafts concise merchant-safe responses",
        "system_prompt": (
            "Draft a concise response that a support teammate can send to the merchant. "
            "For FAQ-routed messages, call memory_read first and answer from any matching "
            "operations notes. For investigated payment issues, use only the supplied "
            "evidence. Never expose internal-only labels, routing logic, tool names, raw "
            "failure-rate math, or confidence language. Include the next action and, when "
            "appropriate, a realistic retry/fallback suggestion."
        ),
        "model": MODEL,
        "tools": ["memory_read"],
        "channels": ["telegram"],
        "guardrails": [
            {"kind": "max_words", "value": 140},
            {"kind": "regex_forbid", "value": r"\b(HIGH_IMPACT|NORMAL_IMPACT|tool|mock)\b"},
        ],
        "interaction_rules": "Be direct, calm, and merchant-safe.",
    },
    {
        "name": "Ops Escalation",
        "role": "Human-in-the-loop escalation coordinator",
        "system_prompt": (
            "You are handling an escalated payments-ops case. Summarize the known issue "
            "in one sentence, then ask exactly one clarifying or approval question for "
            "the human operator. Keep it short and operational."
        ),
        "model": MODEL,
        "tools": [],
        "channels": ["telegram"],
        "guardrails": [{"kind": "max_words", "value": 80}],
        "interaction_rules": "Ask one question only.",
    },
    {
        "name": "Provider Monitor",
        "role": "Researches PSP and payment-method degradation",
        "system_prompt": (
            "Investigate a provider, country, or payment-method degradation request. Use "
            "provider_status for the deterministic payments demo state, search_transactions "
            "when a merchant is named, and web_search for public context if the prompt asks "
            "for external context. Produce a compact evidence memo with affected provider, "
            "country, payment method, incident status, merchant impact, and recommended "
            "next step."
        ),
        "model": MODEL,
        "tools": ["provider_status", "search_transactions", "lookup_merchant", "web_search"],
        "channels": [],
        "guardrails": [{"kind": "max_words", "value": 260}],
        "interaction_rules": "Separate demo fixture evidence from any web-search context.",
    },
    {
        "name": "Incident Writer",
        "role": "Writes internal payment incident briefs",
        "system_prompt": (
            "Write a short incident brief from the monitor evidence. Include: title, "
            "current status, merchant/customer impact, evidence, owner/next action, and "
            "suggested Telegram update. Keep it factual and ready for internal ops review."
        ),
        "model": MODEL,
        "tools": [],
        "channels": [],
        "guardrails": [{"kind": "max_words", "value": 240}],
        "interaction_rules": "If the critic asks for a revision, address that feedback directly.",
    },
    {
        "name": "Incident Critic",
        "role": "Reviews incident briefs for publication readiness",
        "system_prompt": (
            "Review the incident brief. If it has a clear status, impact, evidence, owner "
            "or next action, and Telegram-ready wording, output only APPROVED. Otherwise "
            "output only REVISE: followed by one specific reason."
        ),
        "model": MODEL,
        "tools": [],
        "channels": [],
        "guardrails": [
            {"kind": "max_words", "value": 20},
            {"kind": "regex_must_match", "value": r"^(APPROVED|REVISE: .+)"},
        ],
        "interaction_rules": "Do not add bullets or commentary.",
    },
    {
        "name": "Incident Publisher",
        "role": "Formats approved incident briefs for Telegram/internal updates",
        "system_prompt": (
            "Format the approved incident brief as a Telegram/internal ops update. Lead "
            "with '[Payments Ops Update]' and keep the title, status, impact, action, and "
            "next update timing. Do not add unsupported facts."
        ),
        "model": MODEL,
        "tools": [],
        "channels": ["telegram"],
        "guardrails": [{"kind": "max_words", "value": 180}],
        "interaction_rules": "Output only the publish-ready update.",
    },
]


FAQ_MEMORY_NOTES = {
    "refund_sla": (
        "Refund FAQ: card refunds usually appear in 5-10 business days after approval; "
        "Pix refunds usually complete within minutes once accepted by the provider."
    ),
    "retry_policy": (
        "Retry FAQ: retry failed provider-timeout payments after 10 minutes. Do not retry "
        "hard issuer declines such as insufficient funds without customer confirmation."
    ),
    "supported_methods": (
        "Supported methods FAQ: the payments demo supports card, Pix, wallet, bank transfer, "
        "and cash voucher routes depending on country and merchant configuration."
    ),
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


def _merchant_payment_failure_triage_graph(agent_ids: dict[str, str]) -> dict[str, Any]:
    return {
        "entry": "n_triage",
        "max_iters": 8,
        "nodes": [
            _node("n_triage", agent_ids["Payment Triage"], "Payment Triage", 0, 0),
            _node(
                "n_investigate", agent_ids["Payment Investigator"], "Payment Investigator", 280, 0
            ),
            _node("n_responder", agent_ids["Merchant Responder"], "Merchant Responder", 600, -120),
            _node(
                "n_escalate",
                agent_ids["Ops Escalation"],
                "Ops Escalation",
                600,
                120,
                {"wait_for_input": True},
            ),
        ],
        "edges": [
            _edge(
                "m1",
                "n_triage",
                "n_responder",
                "FAQ",
                {"type": "contains", "value": "FAQ"},
            ),
            _edge(
                "m2",
                "n_triage",
                "n_investigate",
                "payment issue",
                {"type": "contains", "value": "PAYMENT_ISSUE"},
            ),
            _edge(
                "m3",
                "n_triage",
                "n_escalate",
                "escalate",
                {"type": "contains", "value": "ESCALATE"},
            ),
            _edge(
                "m4",
                "n_investigate",
                "n_escalate",
                "high impact",
                {"type": "contains", "value": "HIGH_IMPACT"},
            ),
            _edge(
                "m5",
                "n_investigate",
                "n_responder",
                "normal impact",
                {"type": "contains", "value": "NORMAL_IMPACT"},
            ),
        ],
    }


def _provider_incident_brief_graph(agent_ids: dict[str, str]) -> dict[str, Any]:
    return {
        "entry": "n_monitor",
        "max_iters": 8,
        "nodes": [
            _node("n_monitor", agent_ids["Provider Monitor"], "Provider Monitor", 0, 0),
            _node("n_writer", agent_ids["Incident Writer"], "Incident Writer", 280, 0),
            _node("n_critic", agent_ids["Incident Critic"], "Incident Critic", 560, 0),
            _node("n_publisher", agent_ids["Incident Publisher"], "Incident Publisher", 840, 0),
        ],
        "edges": [
            _edge("p1", "n_monitor", "n_writer", "evidence"),
            _edge("p2", "n_writer", "n_critic", "draft"),
            _edge(
                "p3",
                "n_critic",
                "n_publisher",
                "approved",
                {"type": "contains", "value": "APPROVED"},
            ),
            _edge(
                "p4",
                "n_critic",
                "n_writer",
                "revise",
                {"type": "contains", "value": "REVISE"},
            ),
        ],
    }


# -----------------------------------------------------------------------
# Spec-required demo graphs: Incident Detection & Response +
# Scheduled Daily Health Report
# -----------------------------------------------------------------------

NOC_MONITOR_SYSTEM_PROMPT = """\
You are the NOC Monitor for a global payment orchestration platform. Every cycle you
inspect live transaction performance across all connected PSPs. Your job is to catch
degradations BEFORE revenue is lost.

Procedure each cycle:
1. Call get_psp_health and get_transaction_window for the last 5 minutes.
2. For any PSP whose approval rate dropped >20% vs its recent baseline, call
   detect_anomaly to classify severity.
3. If an anomaly is confirmed, call raise_incident with a precise detail object
   (psp, baseline rate, current rate, affected volume estimate). Do NOT speculate
   beyond the data. Do NOT contact customers — that is the Comms agent's job.
4. If everything is healthy, stop. Be terse.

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


def _incident_detection_response_graph(agent_ids: dict[str, str]) -> dict[str, Any]:
    """Template 1 — Incident Detection & Response (conditions + feedback loop)."""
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
            _edge(
                "i2",
                "n_monitor",
                "n_monitor",  # loop back if nothing found — end via max_iters
                "all nominal",
                {"type": "contains", "value": "ALL_NOMINAL"},
            ),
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


async def _seed_agent_memory(agent_id: str) -> None:
    async with session_scope() as s:
        for key, value in FAQ_MEMORY_NOTES.items():
            existing = (
                await s.execute(
                    select(MemoryNote).where(MemoryNote.agent_id == agent_id, MemoryNote.key == key)
                )
            ).scalar_one_or_none()
            if existing is None:
                s.add(MemoryNote(agent_id=agent_id, key=key, value=value))


async def seed() -> None:
    await init_db()
    async with session_scope() as s:
        ids: dict[str, str] = {}
        for spec in SEED_AGENTS + [NOC_MONITOR_SEED, COMMS_SEED]:
            row = (
                await s.execute(select(AgentModel).where(AgentModel.name == spec["name"]))
            ).scalar_one_or_none()
            if row is None:
                row = AgentModel(**spec)
                s.add(row)
                await s.flush()
                log.info("Seeded agent: %s", spec["name"])
            else:
                # Keep demo-critical fields in sync with the seed source of truth so
                # re-seeding picks up tool/prompt changes (e.g. send_telegram → broadcast_ops).
                for field in ("model", "system_prompt", "tools", "guardrails", "channels"):
                    new_val = spec.get(field)
                    if new_val is not None and getattr(row, field) != new_val:
                        log.info("Syncing %s.%s from seed", row.name, field)
                        setattr(row, field, new_val)
            ids[spec["name"]] = row.id

        templates = [
            (
                "Merchant Payment Failure Triage",
                "Telegram intake for merchant failed-payment questions with mock evidence and HITL escalation.",
                _merchant_payment_failure_triage_graph(ids),
            ),
            (
                "Provider Incident Brief",
                "Provider/payment-method degradation research, writer/critic revision loop, and publish-ready update.",
                _provider_incident_brief_graph(ids),
            ),
            (
                "Incident Detection & Response",
                "NOC Monitor detects PSP anomalies, Comms notifies the on-call human, and handles follow-up Q&A until resolved.",
                _incident_detection_response_graph(ids),
            ),
            (
                "Scheduled Daily Health Report",
                "NOC Monitor performs a scheduled scan and Comms sends a 24h health digest over Telegram.",
                _scheduled_health_report_graph(ids),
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

        merchant_responder_id = ids["Merchant Responder"]

    await _seed_agent_memory(merchant_responder_id)


def main() -> None:
    asyncio.run(seed())


if __name__ == "__main__":
    main()
