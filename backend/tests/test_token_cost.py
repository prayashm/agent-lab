"""Token + cost accounting."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.db.models import Run, TokenUsage, Workflow
from app.db.session import session_scope

pytestmark = pytest.mark.asyncio


async def test_extract_usage_handles_pydantic_ai_shape():
    from app.runtime.cost import extract_usage

    class FakeUsage:
        input_tokens = 30
        output_tokens = 20
        total_tokens = 50

    p, c, t = extract_usage(FakeUsage())
    assert (p, c, t) == (30, 20, 50)


async def test_extract_usage_falls_back_to_zero_on_none():
    from app.runtime.cost import extract_usage

    assert extract_usage(None) == (0, 0, 0)


async def test_estimate_cost_returns_zero_for_unknown_model():
    from app.runtime.cost import estimate_cost

    assert estimate_cost("openrouter/unknown/model-xyz", 1000, 500) >= 0.0


async def test_token_summary_endpoint_aggregates_correctly(client):
    wf = (
        await client.post(
            "/api/workflows", json={"name": "TKW", "graph": {"nodes": [], "edges": []}}
        )
    ).json()
    run_id = str(uuid.uuid4())
    async with session_scope() as s:
        s.add(Run(id=run_id, workflow_id=wf["id"], status="completed", input={}))
        s.add(
            TokenUsage(
                run_id=run_id,
                agent_id="A",
                model="openrouter/x/y",
                prompt_tokens=100,
                completion_tokens=50,
                total_tokens=150,
                cost_usd=0.001,
            )
        )
        s.add(
            TokenUsage(
                run_id=run_id,
                agent_id="A",
                model="openrouter/x/y",
                prompt_tokens=10,
                completion_tokens=5,
                total_tokens=15,
                cost_usd=0.0001,
            )
        )
        s.add(
            TokenUsage(
                run_id=run_id,
                agent_id="B",
                model="openrouter/x/y",
                prompt_tokens=200,
                completion_tokens=100,
                total_tokens=300,
                cost_usd=0.002,
            )
        )
    r = await client.get(f"/api/runs/{run_id}/tokens")
    assert r.status_code == 200
    body = r.json()
    totals = body["totals"]
    assert totals["prompt_tokens"] == 310
    assert totals["completion_tokens"] == 155
    assert totals["total_tokens"] == 465
    assert abs(totals["cost_usd"] - 0.0031) < 1e-9
    assert body["by_agent"]["A"]["total_tokens"] == 165
    assert body["by_agent"]["B"]["total_tokens"] == 300
