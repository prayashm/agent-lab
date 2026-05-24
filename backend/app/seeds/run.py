"""Seed two workflow templates and the agents they reference.

Idempotent: safe to run multiple times. Existing rows with the same name are
left untouched so user edits aren't clobbered.
"""

from __future__ import annotations

import asyncio
import logging

from sqlalchemy import select

from app.db.init_db import init_db
from app.db.models import Agent as AgentModel
from app.db.models import Workflow
from app.db.session import session_scope

log = logging.getLogger("agentlab.seeds")
logging.basicConfig(level=logging.INFO)


SEED_AGENTS = [
    {
        "name": "Researcher",
        "role": "Web researcher",
        "system_prompt": (
            "You are a careful web researcher. Use the web_search tool to gather "
            "3-5 high-quality facts on the user's topic. Cite each fact with its URL. "
            "Output a concise markdown list of findings."
        ),
        "model": "openrouter/moonshotai/kimi-k2.6",
        "tools": ["web_search"],
        "channels": [],
        "guardrails": [{"kind": "max_words", "value": 400}],
        "interaction_rules": "Always include source URLs. Never invent citations.",
    },
    {
        "name": "Writer",
        "role": "Drafts a tight brief",
        "system_prompt": (
            "You are a writer. Given research findings, produce a 150-250 word brief "
            "in markdown. Lead with the headline, then 3 bullet takeaways, then a "
            "one-sentence implication. No fluff."
        ),
        "model": "openrouter/moonshotai/kimi-k2.6",
        "tools": ["workspace_write"],
        "channels": [],
        "guardrails": [{"kind": "max_words", "value": 300}],
        "interaction_rules": "Output only the brief. No preamble.",
    },
    {
        "name": "Critic",
        "role": "Quality reviewer",
        "system_prompt": (
            "You critically review the brief. If it meets the bar (clear headline, "
            "3 bullets, implication, < 300 words, no marketing fluff), respond with "
            "the single word APPROVED on its own line. Otherwise respond with "
            "REVISE: <one sentence of specific feedback>."
        ),
        "model": "openrouter/moonshotai/kimi-k2.6",
        "tools": [],
        "channels": [],
        "guardrails": [{"kind": "max_words", "value": 60}],
    },
    {
        "name": "Publisher",
        "role": "Posts the final brief to Telegram",
        "system_prompt": (
            "You receive an approved brief. Reply with the brief verbatim, prefixed "
            "by a single line: 'Brief ready ⤵'. Do not call any tools."
        ),
        "model": "openrouter/moonshotai/kimi-k2.6",
        "tools": [],
        "channels": ["telegram"],
        "guardrails": [],
    },
    {
        "name": "Triage",
        "role": "Telegram triage classifier",
        "system_prompt": (
            "Classify the user's message into exactly one of: FAQ, ESCALATE. "
            "FAQ = simple knowledge question (password reset, hours, pricing). "
            "ESCALATE = anything else, especially complaints, refunds, or unclear asks. "
            "Reply with only the single label."
        ),
        "model": "openrouter/moonshotai/kimi-k2.6",
        "tools": [],
        "channels": ["telegram"],
        "guardrails": [{"kind": "max_words", "value": 4}],
    },
    {
        "name": "FAQAgent",
        "role": "Answers from memory",
        "system_prompt": (
            "Answer the user's FAQ question concisely (< 100 words). If you don't "
            "know, use memory_read first to look up any saved notes. End with a "
            "single sentence offering further help."
        ),
        "model": "openrouter/moonshotai/kimi-k2.6",
        "tools": ["memory_read", "memory_write"],
        "channels": ["telegram"],
        "guardrails": [{"kind": "max_words", "value": 120}],
    },
    {
        "name": "Escalation",
        "role": "Human-in-the-loop escalation",
        "system_prompt": (
            "You handle escalated tickets. Summarize the user's issue in one "
            "sentence, then ask one clarifying question. Be brief and warm."
        ),
        "model": "openrouter/moonshotai/kimi-k2.6",
        "tools": [],
        "channels": ["telegram"],
        "guardrails": [{"kind": "max_words", "value": 80}],
    },
]


def _research_brief_graph(agent_ids: dict[str, str]) -> dict:
    return {
        "entry": "n_research",
        "max_iters": 8,
        "nodes": [
            {"id": "n_research", "agent_id": agent_ids["Researcher"], "label": "Researcher", "x": 0, "y": 0, "config": {}},
            {"id": "n_write", "agent_id": agent_ids["Writer"], "label": "Writer", "x": 240, "y": 0, "config": {}},
            {"id": "n_critic", "agent_id": agent_ids["Critic"], "label": "Critic", "x": 480, "y": 0, "config": {}},
            {"id": "n_publish", "agent_id": agent_ids["Publisher"], "label": "Publisher", "x": 720, "y": 0, "config": {}},
        ],
        "edges": [
            {"id": "e1", "source": "n_research", "target": "n_write", "condition": {"type": "always"}, "label": "findings"},
            {"id": "e2", "source": "n_write", "target": "n_critic", "condition": {"type": "always"}, "label": "draft"},
            {"id": "e3", "source": "n_critic", "target": "n_publish", "condition": {"type": "contains", "value": "APPROVED"}, "label": "approved"},
            {"id": "e4", "source": "n_critic", "target": "n_write", "condition": {"type": "contains", "value": "REVISE"}, "label": "revise"},
        ],
    }


def _telegram_triage_graph(agent_ids: dict[str, str]) -> dict:
    return {
        "entry": "n_triage",
        "max_iters": 6,
        "nodes": [
            {"id": "n_triage", "agent_id": agent_ids["Triage"], "label": "Triage", "x": 0, "y": 0, "config": {}},
            {"id": "n_faq", "agent_id": agent_ids["FAQAgent"], "label": "FAQ", "x": 240, "y": -80, "config": {}},
            {"id": "n_escalate", "agent_id": agent_ids["Escalation"], "label": "Escalation", "x": 240, "y": 80, "config": {"wait_for_input": True}},
        ],
        "edges": [
            {"id": "t1", "source": "n_triage", "target": "n_faq", "condition": {"type": "contains", "value": "FAQ"}, "label": "FAQ"},
            {"id": "t2", "source": "n_triage", "target": "n_escalate", "condition": {"type": "contains", "value": "ESCALATE"}, "label": "Escalate"},
        ],
    }


async def seed() -> None:
    await init_db()
    async with session_scope() as s:
        ids: dict[str, str] = {}
        for spec in SEED_AGENTS:
            row = (
                await s.execute(select(AgentModel).where(AgentModel.name == spec["name"]))
            ).scalar_one_or_none()
            if row is None:
                row = AgentModel(**spec)
                s.add(row)
                await s.flush()
                log.info("Seeded agent: %s", spec["name"])
            else:
                # Refresh model + system_prompt + tools on existing rows so
                # re-seeding after a model bump (e.g. kimi-k2 → k2.6) takes
                # effect. We leave user-edited names and guardrails alone.
                if row.model != spec["model"]:
                    log.info("Updating model for %s: %s → %s", row.name, row.model, spec["model"])
                    row.model = spec["model"]
            ids[spec["name"]] = row.id

        templates = [
            (
                "Research & Brief",
                "Researcher → Writer → Critic (loop) → Publisher → Telegram.",
                _research_brief_graph(ids),
            ),
            (
                "Telegram Triage",
                "Triage classifies inbound; routes to FAQ or Escalation with HITL.",
                _telegram_triage_graph(ids),
            ),
        ]
        for name, desc, graph in templates:
            existing = (
                await s.execute(select(Workflow).where(Workflow.name == name))
            ).scalar_one_or_none()
            if existing is None:
                s.add(Workflow(name=name, description=desc, graph=graph, is_template=True))
                log.info("Seeded workflow template: %s", name)


def main() -> None:
    asyncio.run(seed())


if __name__ == "__main__":
    main()
