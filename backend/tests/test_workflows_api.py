"""Workflow CRUD — API + DB integration tests."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio

_GRAPH = {"entry": "", "max_iters": 10, "nodes": [], "edges": []}


@pytest.fixture
def workflow_payload():
    return {"name": "Test Workflow", "description": "desc", "graph": _GRAPH, "is_template": False}


async def test_create_round_trip(client, workflow_payload):
    r = await client.post("/api/workflows", json=workflow_payload)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["name"] == "Test Workflow"
    assert body["is_template"] is False

    got = await client.get(f"/api/workflows/{body['id']}")
    assert got.status_code == 200
    assert got.json()["name"] == "Test Workflow"


async def test_list(client, workflow_payload):
    await client.post("/api/workflows", json=workflow_payload)
    rows = (await client.get("/api/workflows")).json()
    assert len(rows) == 1


async def test_duplicate_name_rejected(client, workflow_payload):
    await client.post("/api/workflows", json=workflow_payload)
    r = await client.post("/api/workflows", json=workflow_payload)
    assert r.status_code == 409


async def test_update(client, workflow_payload):
    created = (await client.post("/api/workflows", json=workflow_payload)).json()
    r = await client.patch(f"/api/workflows/{created['id']}", json={"name": "Renamed"})
    assert r.status_code == 200
    assert r.json()["name"] == "Renamed"


async def test_delete_simple(client, workflow_payload):
    created = (await client.post("/api/workflows", json=workflow_payload)).json()
    r = await client.delete(f"/api/workflows/{created['id']}")
    assert r.status_code == 204
    assert (await client.get(f"/api/workflows/{created['id']}")).status_code == 404


async def test_delete_with_runs_cascades(client, workflow_payload, session_factory):
    """Deleting a workflow that has runs (and their child events/messages/token_usage)
    must succeed — not fail with a FK violation."""
    from app.db.models import Run

    wf = (await client.post("/api/workflows", json=workflow_payload)).json()

    # Insert a run directly — the runs POST endpoint requires Temporal
    async with session_factory() as s:
        run = Run(workflow_id=wf["id"], status="completed", input={})
        s.add(run)
        await s.commit()
        run_id = run.id

    # Delete the workflow — should cascade to runs without a 500
    r = await client.delete(f"/api/workflows/{wf['id']}")
    assert r.status_code == 204, r.text

    # Workflow is gone
    assert (await client.get(f"/api/workflows/{wf['id']}")).status_code == 404

    # Run is also gone
    async with session_factory() as s:
        from sqlalchemy import select

        remaining = (await s.execute(select(Run).where(Run.id == run_id))).scalar_one_or_none()
        assert remaining is None
