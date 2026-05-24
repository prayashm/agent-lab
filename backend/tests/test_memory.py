"""Memory: cross-run note persistence."""

from __future__ import annotations

import uuid

import pytest

from app.runtime import tools

pytestmark = pytest.mark.asyncio


async def test_note_persists_across_runs():
    agent_id = f"a-{uuid.uuid4()}"
    # "Run 1" — write a note
    await tools.memory_write(agent_id, "support_hours", "9am–5pm Mon–Fri")
    # "Run 2" — different invocation reads the note
    res = await tools.memory_read(agent_id, "support_hours")
    assert res["notes"][0]["value"] == "9am–5pm Mon–Fri"


async def test_list_all_notes_for_agent():
    agent_id = f"a-{uuid.uuid4()}"
    await tools.memory_write(agent_id, "a", "1")
    await tools.memory_write(agent_id, "b", "2")
    res = await tools.memory_read(agent_id)
    keys = {n["key"] for n in res["notes"]}
    assert keys == {"a", "b"}


async def test_memory_isolated_by_agent():
    a = f"a-{uuid.uuid4()}"
    b = f"a-{uuid.uuid4()}"
    await tools.memory_write(a, "secret", "alpha")
    await tools.memory_write(b, "secret", "beta")
    ra = await tools.memory_read(a, "secret")
    rb = await tools.memory_read(b, "secret")
    assert ra["notes"][0]["value"] == "alpha"
    assert rb["notes"][0]["value"] == "beta"
