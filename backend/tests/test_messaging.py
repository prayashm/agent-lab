"""Telegram + inter-agent messaging — critical path #3."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from app.db.models import ChannelBinding, Message, Run, Workflow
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


async def test_telegram_inbound_starts_new_run():
    """Simulate a Telegram update with no active binding — poller should
    create a binding, persist the inbound message, and start a Temporal workflow."""
    from app.channels import telegram_poller

    # Create a workflow that the poller will bind to.
    async with session_scope() as s:
        wid = str(uuid.uuid4())
        s.add(
            Workflow(id=wid, name=f"wf-{wid[:6]}", graph={"entry": "n", "nodes": [], "edges": []})
        )

    mock_client = AsyncMock()
    mock_client.start_workflow = AsyncMock()

    with patch("app.channels.telegram_poller.get_temporal_client", return_value=mock_client):
        await telegram_poller._handle_update(
            {
                "update_id": 1,
                "message": {"chat": {"id": 999}, "text": "hello bot"},
            }
        )

    async with session_scope() as s:
        bindings = (
            (await s.execute(select(ChannelBinding).where(ChannelBinding.chat_id == "999")))
            .scalars()
            .all()
        )
        assert len(bindings) == 1
        assert bindings[0].active_run_id is not None
        msgs = (await s.execute(select(Message).where(Message.chat_id == "999"))).scalars().all()
        assert any(m.content == "hello bot" and m.direction == "inbound" for m in msgs)

    mock_client.start_workflow.assert_called_once()
    args, kwargs = mock_client.start_workflow.call_args
    payload = args[1] if len(args) > 1 else kwargs["arg"]
    assert payload["chat_id"] == "999"
    assert payload["input"] == "hello bot"


async def test_telegram_inbound_signals_active_run():
    """If a binding has an active_run_id, the poller signals that workflow
    rather than starting a new one."""
    from app.channels import telegram_poller

    async with session_scope() as s:
        wid = str(uuid.uuid4())
        rid = str(uuid.uuid4())
        s.add(Workflow(id=wid, name=f"wf-{wid[:6]}", graph={"nodes": [], "edges": []}))
        await s.flush()
        s.add(Run(id=rid, workflow_id=wid, status="running", input={}))
        await s.flush()
        s.add(ChannelBinding(channel="telegram", chat_id="888", workflow_id=wid, active_run_id=rid))

    mock_client = AsyncMock()
    mock_handle = AsyncMock()
    mock_client.get_workflow_handle = lambda **_: mock_handle

    with patch("app.channels.telegram_poller.get_temporal_client", return_value=mock_client):
        await telegram_poller._handle_update(
            {"update_id": 2, "message": {"chat": {"id": 888}, "text": "follow-up"}}
        )

    mock_handle.signal.assert_called_once()
    assert mock_client.start_workflow.await_count == 0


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
