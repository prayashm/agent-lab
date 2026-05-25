"""Seed data tests for the payments workflow templates."""

from __future__ import annotations

import pytest
from sqlalchemy import delete, select

from app.db.models import Agent as AgentModel
from app.db.models import MemoryNote, Workflow
from app.db.session import session_scope

pytestmark = pytest.mark.asyncio


TEMPLATE_NAMES = {"Merchant Payment Failure Triage", "Provider Incident Brief"}


async def test_seed_creates_payment_templates_and_graphs(patch_session):
    from app.seeds.run import FAQ_MEMORY_NOTES, SEED_AGENTS, seed

    seed_agent_names = {spec["name"] for spec in SEED_AGENTS}
    try:
        await seed()

        async with session_scope() as s:
            agents = (
                (await s.execute(select(AgentModel).where(AgentModel.name.in_(seed_agent_names))))
                .scalars()
                .all()
            )
            agent_by_name = {agent.name: agent for agent in agents}
            assert seed_agent_names.issubset(agent_by_name)

            templates = (
                (await s.execute(select(Workflow).where(Workflow.name.in_(TEMPLATE_NAMES))))
                .scalars()
                .all()
            )
            assert {template.name for template in templates} == TEMPLATE_NAMES
            assert all(template.is_template for template in templates)

            seeded_agent_ids = {agent.id for agent in agents}
            for template in templates:
                for node in template.graph["nodes"]:
                    assert node["agent_id"] in seeded_agent_ids

            merchant = next(t for t in templates if t.name == "Merchant Payment Failure Triage")
            merchant_edges = merchant.graph["edges"]
            assert any(
                edge["source"] == "n_triage"
                and edge["target"] == "n_investigate"
                and edge["condition"]["value"] == "PAYMENT_ISSUE"
                for edge in merchant_edges
            )
            assert any(
                edge["source"] == "n_investigate"
                and edge["target"] == "n_escalate"
                and edge["condition"]["value"] == "HIGH_IMPACT"
                for edge in merchant_edges
            )
            assert (
                next(node for node in merchant.graph["nodes"] if node["id"] == "n_escalate")[
                    "config"
                ]["wait_for_input"]
                is True
            )

            provider = next(t for t in templates if t.name == "Provider Incident Brief")
            assert provider.graph["max_iters"] >= 8
            provider_edges = provider.graph["edges"]
            assert any(
                edge["source"] == "n_critic"
                and edge["target"] == "n_publisher"
                and edge["condition"]["value"] == "APPROVED"
                for edge in provider_edges
            )
            assert any(
                edge["source"] == "n_critic"
                and edge["target"] == "n_writer"
                and edge["condition"]["value"] == "REVISE"
                for edge in provider_edges
            )

            responder_id = agent_by_name["Merchant Responder"].id
            notes = (
                (await s.execute(select(MemoryNote).where(MemoryNote.agent_id == responder_id)))
                .scalars()
                .all()
            )
            assert {note.key for note in notes}.issuperset(FAQ_MEMORY_NOTES)
    finally:
        async with session_scope() as s:
            seeded_ids = (
                (
                    await s.execute(
                        select(AgentModel.id).where(AgentModel.name.in_(seed_agent_names))
                    )
                )
                .scalars()
                .all()
            )
            if seeded_ids:
                await s.execute(delete(MemoryNote).where(MemoryNote.agent_id.in_(seeded_ids)))
            await s.execute(delete(Workflow).where(Workflow.name.in_(TEMPLATE_NAMES)))
            await s.execute(delete(AgentModel).where(AgentModel.name.in_(seed_agent_names)))
