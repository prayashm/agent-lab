"""Seed data tests for the showcase payments workflow templates."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from sqlalchemy import delete, select

from app.db.models import Agent as AgentModel
from app.db.models import Workflow
from app.db.session import session_scope

pytestmark = pytest.mark.asyncio


TEMPLATE_NAMES = {
    "Incident Detection & Response",
    "Scheduled Daily Health Report",
    "Incident Brief Review",
}
SEED_AGENT_NAMES = {"NOC Monitor", "Comms & Reporting", "Incident Writer", "Incident Critic"}


async def test_start_run_from_template_via_api(client, patch_session, monkeypatch):
    """Seeding produces the showcase template, /api/workflows exposes it, and
    POST /api/runs starts a run against it (the path the UI 'Run' button uses)."""
    from app.seeds.run import seed

    await seed()

    r = await client.get("/api/workflows")
    assert r.status_code == 200
    workflows = r.json()
    templates = [
        w for w in workflows if w["is_template"] and w["name"] == "Incident Detection & Response"
    ]
    assert len(templates) == 1
    template_id = templates[0]["id"]

    mock_temporal = AsyncMock()
    mock_temporal.start_workflow = AsyncMock()
    monkeypatch.setattr("app.api.runs.get_temporal_client", AsyncMock(return_value=mock_temporal))

    r = await client.post(
        "/api/runs",
        json={"workflow_id": template_id, "input": "Run the incident scan now."},
    )
    assert r.status_code == 201, r.text
    run = r.json()
    assert run["workflow_id"] == template_id
    assert run["status"] == "pending"
    assert run["trigger"] == "manual"
    mock_temporal.start_workflow.assert_awaited_once()


async def test_seed_creates_showcase_templates_and_graphs(patch_session):
    from app.seeds.run import seed

    try:
        await seed()

        async with session_scope() as s:
            agents = (
                (await s.execute(select(AgentModel).where(AgentModel.name.in_(SEED_AGENT_NAMES))))
                .scalars()
                .all()
            )
            agent_by_name = {agent.name: agent for agent in agents}
            assert SEED_AGENT_NAMES.issubset(agent_by_name)

            # Comms broadcasts to all ops staff (no per-user send_telegram).
            assert "broadcast_ops" in agent_by_name["Comms & Reporting"].tools
            assert "send_telegram" not in agent_by_name["Comms & Reporting"].tools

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

            incident = next(t for t in templates if t.name == "Incident Detection & Response")
            edges = incident.graph["edges"]
            # NOC Monitor → Comms on INCIDENT_RAISED, and the nominal branch must NOT
            # self-loop the monitor (that was the bug that printed PSP stuff on repeat).
            assert any(
                e["source"] == "n_monitor"
                and e["target"] == "n_comms_notify"
                and e["condition"]["value"] == "INCIDENT_RAISED"
                for e in edges
            )
            assert not any(e["source"] == "n_monitor" and e["target"] == "n_monitor" for e in edges)
            # HITL wait node present.
            assert (
                next(n for n in incident.graph["nodes"] if n["id"] == "n_await_human")["config"][
                    "wait_for_input"
                ]
                is True
            )

            # Incident Brief Review showcases a writer ↔ critic feedback loop:
            # the critic loops REVISE back to the writer.
            review = next(t for t in templates if t.name == "Incident Brief Review")
            assert any(
                e["source"] == "n_critic"
                and e["target"] == "n_write"
                and e["condition"]["value"] == "REVISE"
                for e in review.graph["edges"]
            )
    finally:
        async with session_scope() as s:
            await s.execute(delete(Workflow).where(Workflow.name.in_(TEMPLATE_NAMES)))
            await s.execute(delete(AgentModel).where(AgentModel.name.in_(SEED_AGENT_NAMES)))
