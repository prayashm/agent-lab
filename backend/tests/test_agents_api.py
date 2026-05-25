"""Agent CRUD — API + DB integration tests (critical path #1)."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio


async def test_create_round_trip(client, sample_agent_payload):
    r = await client.post("/api/agents", json=sample_agent_payload)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["name"] == "TestAgent"
    assert body["tools"] == sample_agent_payload["tools"]
    assert body["guardrails"][0]["kind"] == "max_words"
    assert body["interaction_rules"] == "Keep it short."

    got = await client.get(f"/api/agents/{body['id']}")
    assert got.status_code == 200
    assert got.json()["name"] == "TestAgent"


async def test_list_and_uniqueness(client, sample_agent_payload):
    await client.post("/api/agents", json=sample_agent_payload)
    dup = await client.post("/api/agents", json=sample_agent_payload)
    assert dup.status_code == 409

    rows = (await client.get("/api/agents")).json()
    assert len(rows) == 1


async def test_update(client, sample_agent_payload):
    created = (await client.post("/api/agents", json=sample_agent_payload)).json()
    r = await client.patch(
        f"/api/agents/{created['id']}",
        json={"role": "Updated role", "schedule": "*/15 * * * *"},
    )
    assert r.status_code == 200
    assert r.json()["role"] == "Updated role"
    assert r.json()["schedule"] == "*/15 * * * *"


async def test_delete(client, sample_agent_payload):
    created = (await client.post("/api/agents", json=sample_agent_payload)).json()
    r = await client.delete(f"/api/agents/{created['id']}")
    assert r.status_code == 204
    r2 = await client.get(f"/api/agents/{created['id']}")
    assert r2.status_code == 404


async def test_rejects_unknown_tool(client, sample_agent_payload):
    bad = {**sample_agent_payload, "name": "Bad", "tools": ["nope"]}
    r = await client.post("/api/agents", json=bad)
    assert r.status_code == 400
    assert "Unknown tools" in r.text


async def test_rejects_bad_model_string(client, sample_agent_payload):
    bad = {**sample_agent_payload, "name": "Bad2", "model": "kimi"}
    r = await client.post("/api/agents", json=bad)
    assert r.status_code == 400


async def test_agent_factory_builds_pydantic_ai_agent(client, sample_agent_payload):
    """Confirm the stored config materializes into a working Pydantic AI Agent
    with the correct tools allowlisted."""
    created = (await client.post("/api/agents", json=sample_agent_payload)).json()

    from sqlalchemy import select

    from app.db.models import Agent as AgentModel
    from app.db.session import session_scope
    from app.runtime.agent_factory import build_agent

    async with session_scope() as s:
        row = (
            await s.execute(select(AgentModel).where(AgentModel.id == created["id"]))
        ).scalar_one()

    pyd_agent = build_agent(row)
    # Pydantic AI exposes registered tools via the agent's toolsets
    from pydantic_ai.toolsets.function import FunctionToolset

    registered: set[str] = set()
    for ts in getattr(pyd_agent, "toolsets", []) or []:
        if isinstance(ts, FunctionToolset):
            registered |= set(ts.tools.keys())
    expected = set(sample_agent_payload["tools"])
    assert expected.issubset(registered), f"Missing tools: {expected - registered}"


async def test_payment_tools_are_accepted_and_registered(client, sample_agent_payload):
    payload = {
        **sample_agent_payload,
        "name": "PaymentsToolAgent",
        "tools": ["lookup_merchant", "search_transactions", "provider_status"],
    }
    created_response = await client.post("/api/agents", json=payload)
    assert created_response.status_code == 201, created_response.text
    created = created_response.json()
    assert created["tools"] == payload["tools"]

    from sqlalchemy import select

    from app.db.models import Agent as AgentModel
    from app.db.session import session_scope
    from app.runtime.agent_factory import build_agent

    async with session_scope() as s:
        row = (
            await s.execute(select(AgentModel).where(AgentModel.id == created["id"]))
        ).scalar_one()

    pyd_agent = build_agent(row)
    from pydantic_ai.toolsets.function import FunctionToolset

    registered: set[str] = set()
    for ts in getattr(pyd_agent, "toolsets", []) or []:
        if isinstance(ts, FunctionToolset):
            registered |= set(ts.tools.keys())
    assert set(payload["tools"]).issubset(registered)


async def test_settings_exposes_payment_tools(client):
    body = (await client.get("/api/settings")).json()
    assert {"lookup_merchant", "search_transactions", "provider_status"}.issubset(
        set(body["available_tools"])
    )
