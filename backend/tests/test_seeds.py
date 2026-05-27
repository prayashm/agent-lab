"""Seed data tests for the payments workflow templates."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from sqlalchemy import delete, select

from app.db.models import Agent as AgentModel
from app.db.models import MemoryNote, Workflow
from app.db.session import session_scope

pytestmark = pytest.mark.asyncio


TEMPLATE_NAMES = {"Merchant Payment Failure Triage", "Provider Incident Brief"}

# The demo input used by WelcomeRunBanner in web/components/welcome-run-banner.tsx
_BANNER_DEMO_INPUT = (
    "Stripe degradation reported — Pix transactions failing for enterprise merchants in Brazil "
    "for the past 30 minutes. 3 merchants escalated. Investigate and prepare an incident brief."
)


async def test_welcome_run_banner_api_path(client, patch_session, monkeypatch):
    """Regression: WelcomeRunBanner calls GET /api/workflows then POST /api/runs.

    Guards that:
    - Seeding produces the "Provider Incident Brief" template with is_template=True
    - GET /api/workflows exposes it so the banner can find it by name
    - POST /api/runs accepts the template id and creates a pending run
    """
    from app.seeds.run import seed

    await seed()

    # Step 1 — banner calls listWorkflows() and finds the template by name
    r = await client.get("/api/workflows")
    assert r.status_code == 200
    workflows = r.json()
    templates = [
        w for w in workflows
        if w["is_template"] and w["name"] == "Provider Incident Brief"
    ]
    assert len(templates) == 1, (
        "'Provider Incident Brief' template missing from /api/workflows — "
        "banner will silently do nothing"
    )
    template_id = templates[0]["id"]

    # Step 2 — banner calls startRun(template.id, DEMO_INPUT); mock Temporal so
    # the test doesn't need a live Temporal server
    mock_temporal = AsyncMock()
    mock_temporal.start_workflow = AsyncMock()
    monkeypatch.setattr("app.api.runs.get_temporal_client", AsyncMock(return_value=mock_temporal))

    r = await client.post(
        "/api/runs",
        json={"workflow_id": template_id, "input": _BANNER_DEMO_INPUT},
    )
    assert r.status_code == 201, r.text
    run = r.json()
    assert run["workflow_id"] == template_id
    assert run["status"] == "pending"
    assert run["trigger"] == "manual"
    mock_temporal.start_workflow.assert_awaited_once()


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
