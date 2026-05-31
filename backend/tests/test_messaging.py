"""Telegram + inter-agent messaging — critical path #3."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from app.db.models import Message, OpsStaff, Run, Workflow
from app.db.session import session_scope

pytestmark = pytest.mark.asyncio


async def test_persist_message_writes_and_publishes():
    from app.temporal_app.activities import persist_message
    from app.temporal_app.events import get_event_bus

    bus = get_event_bus()
    captured: list = []

    async def consume():
        async for m in bus.subscribe("run:test-run"):
            captured.append(m)
            break

    import asyncio

    # Pre-create a Run so the FK holds
    async with session_scope() as s:
        wid = str(uuid.uuid4())
        s.add(Workflow(id=wid, name=f"wf-{wid[:6]}", graph={}))
        s.add(Run(id="test-run", workflow_id=wid, status="pending", input={}))

    task = asyncio.create_task(consume())
    await asyncio.sleep(0.05)
    await persist_message(
        run_id="test-run",
        channel="telegram",
        direction="outbound",
        from_id="agent-1",
        to_id=None,
        chat_id="123",
        content="hello world",
    )
    await asyncio.wait_for(task, timeout=1.0)
    assert captured
    assert captured[0]["payload"]["content"] == "hello world"

    async with session_scope() as s:
        rows = (
            (await s.execute(select(Message).where(Message.run_id == "test-run"))).scalars().all()
        )
        assert len(rows) == 1
        assert rows[0].content == "hello world"


async def test_telegram_start_pairs_ops_staff():
    """`/start` registers the sender as an active Ops Staff member."""
    from app.channels import telegram_poller

    await telegram_poller._handle_update(
        {
            "update_id": 1,
            "message": {
                "chat": {"id": 999},
                "from": {"first_name": "Dana", "username": "dana_ops"},
                "text": "/start",
            },
        }
    )

    async with session_scope() as s:
        staff = (await s.execute(select(OpsStaff).where(OpsStaff.chat_id == "999"))).scalars().all()
        assert len(staff) == 1
        assert staff[0].active is True
        assert staff[0].display_name == "Dana"
        # A welcome reply is mirrored into the Ops Comms feed.
        msgs = (await s.execute(select(Message).where(Message.chat_id == "999"))).scalars().all()
        assert any(m.direction == "outbound" for m in msgs)


async def test_telegram_stop_unpairs_ops_staff():
    from app.channels import telegram_poller

    async with session_scope() as s:
        s.add(OpsStaff(channel="telegram", chat_id="777", display_name="Sam", active=True))

    await telegram_poller._handle_update(
        {"update_id": 2, "message": {"chat": {"id": 777}, "text": "/stop"}}
    )

    async with session_scope() as s:
        row = (await s.execute(select(OpsStaff).where(OpsStaff.chat_id == "777"))).scalar_one()
        assert row.active is False


async def test_telegram_inbound_routes_to_active_run():
    """A normal message from a paired member signals the most recent running run."""
    from app.channels import telegram_poller

    async with session_scope() as s:
        wid = str(uuid.uuid4())
        rid = str(uuid.uuid4())
        s.add(Workflow(id=wid, name=f"wf-{wid[:6]}", graph={"nodes": [], "edges": []}))
        await s.flush()
        s.add(Run(id=rid, workflow_id=wid, status="running", input={}))
        s.add(OpsStaff(channel="telegram", chat_id="888", display_name="Lee", active=True))

    mock_client = AsyncMock()
    mock_handle = AsyncMock()
    mock_client.get_workflow_handle = lambda **_: mock_handle

    with patch("app.channels.telegram_poller.get_temporal_client", return_value=mock_client):
        await telegram_poller._handle_update(
            {"update_id": 3, "message": {"chat": {"id": 888}, "text": "any update?"}}
        )

    mock_handle.signal.assert_called_once()
    async with session_scope() as s:
        msgs = (await s.execute(select(Message).where(Message.chat_id == "888"))).scalars().all()
        assert any(m.content == "any update?" and m.direction == "inbound" for m in msgs)


async def test_send_telegram_tool_invokes_bot_client():
    """The send_telegram tool wraps the bot's send_message — verify the call."""
    from app.runtime import tools as tool_impls

    fake_bot = AsyncMock()
    fake_bot.send_message = AsyncMock(return_value=AsyncMock(message_id=42))

    with patch.object(tool_impls, "_get_telegram_bot", return_value=fake_bot):
        result = await tool_impls.send_telegram("100", "hi there")

    assert result == {"ok": True, "message_id": 42}
    fake_bot.send_message.assert_awaited_once_with(chat_id=100, text="hi there")


async def test_message_history_endpoint(client):
    """End-to-end: persist messages, then list them via /api/messages."""
    # Need a real run + workflow for FK
    wf = (
        await client.post(
            "/api/workflows", json={"name": "MWF", "graph": {"nodes": [], "edges": []}}
        )
    ).json()
    async with session_scope() as s:
        run_id = str(uuid.uuid4())
        s.add(Run(id=run_id, workflow_id=wf["id"], status="completed", input={}))
        await s.flush()
        s.add(
            Message(
                run_id=run_id,
                channel="telegram",
                direction="inbound",
                chat_id="42",
                content="first",
            )
        )
        s.add(
            Message(
                run_id=run_id,
                channel="telegram",
                direction="outbound",
                chat_id="42",
                content="second",
            )
        )

    r = await client.get("/api/messages?chat_id=42&channel=telegram")
    assert r.status_code == 200
    rows = r.json()
    assert [m["content"] for m in rows] == ["first", "second"]


async def test_clear_messages_endpoint(client):
    """Demo reset: DELETE /api/messages?channel=telegram wipes the feed."""
    async with session_scope() as s:
        s.add(Message(channel="telegram", direction="outbound", chat_id="42", content="alert"))
        s.add(Message(channel="agent", direction="outbound", content="bus note"))

    r = await client.delete("/api/messages?channel=telegram")
    assert r.status_code == 200
    assert r.json()["deleted"] == 1

    async with session_scope() as s:
        remaining = (await s.execute(select(Message))).scalars().all()
        assert [m.channel for m in remaining] == ["agent"]  # non-telegram untouched


async def test_clear_and_remove_ops_staff(client):
    """Demo reset: remove one member, then clear the whole roster."""
    async with session_scope() as s:
        s.add(OpsStaff(channel="telegram", chat_id="1", display_name="A", active=True))
        s.add(OpsStaff(channel="telegram", chat_id="2", display_name="B", active=True))

    listed = (await client.get("/api/ops-staff")).json()
    assert len(listed) == 2

    one = listed[0]
    r = await client.delete(f"/api/ops-staff/{one['id']}")
    assert r.status_code == 204
    assert len((await client.get("/api/ops-staff")).json()) == 1

    r = await client.delete("/api/ops-staff")
    assert r.status_code == 200
    assert r.json()["deleted"] == 1
    assert (await client.get("/api/ops-staff")).json() == []
