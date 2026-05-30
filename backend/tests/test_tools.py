"""Tool unit tests."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from app.db.models import Agent as AgentModel
from app.db.session import session_scope
from app.runtime import tools

pytestmark = pytest.mark.asyncio


async def test_web_search_parses_instant_answer():
    fake_resp = MagicMock(status_code=200)
    fake_resp.json.return_value = {
        "Heading": "Pydantic AI",
        "AbstractText": "A typed agent framework.",
        "AbstractURL": "https://example.com",
        "RelatedTopics": [
            {"Text": "Multi-agent patterns", "FirstURL": "https://example.com/multi"},
        ],
    }
    with patch.object(httpx.AsyncClient, "get", AsyncMock(return_value=fake_resp)):
        results = await tools.web_search("pydantic ai")
    assert results[0]["url"] == "https://example.com"
    assert "framework" in results[0]["snippet"]


async def test_web_search_returns_error_marker_on_exception():
    with patch.object(httpx.AsyncClient, "get", AsyncMock(side_effect=RuntimeError("boom"))):
        results = await tools.web_search("anything")
    assert results == [{"title": "search_error", "url": "", "snippet": "boom"}]


async def test_workspace_write_then_read_round_trip():
    run_id = f"r-{uuid.uuid4()}"
    w = await tools.workspace_write(run_id, "notes.md", "hello")
    assert w["ok"] is True
    r = await tools.workspace_read(run_id, "notes.md")
    assert r == {"ok": True, "content": "hello"}


async def test_workspace_path_escape_is_blocked():
    with pytest.raises(ValueError, match="escapes workspace"):
        tools._safe_workspace_path("r1", "../../etc/passwd")


async def test_workspace_read_missing_file():
    r = await tools.workspace_read(f"r-{uuid.uuid4()}", "nope.md")
    assert r["ok"] is False
    assert r["error"] == "not_found"


async def test_memory_write_then_read():
    agent_id = f"a-{uuid.uuid4()}"
    await tools.memory_write(agent_id, "fav-color", "orange")
    res = await tools.memory_read(agent_id, "fav-color")
    assert res["notes"][0]["value"] == "orange"
    # Update overwrites
    await tools.memory_write(agent_id, "fav-color", "blue")
    res = await tools.memory_read(agent_id, "fav-color")
    assert res["notes"][0]["value"] == "blue"


async def test_memory_read_list_all_returns_only_matching_agent():
    a = f"a-{uuid.uuid4()}"
    b = f"a-{uuid.uuid4()}"
    await tools.memory_write(a, "k", "for-a")
    await tools.memory_write(b, "k", "for-b")
    res = await tools.memory_read(a)
    assert all(n["value"] == "for-a" for n in res["notes"])


async def test_lookup_agent_by_name():
    async with session_scope() as s:
        s.add(AgentModel(name=f"LookupTest-{uuid.uuid4().hex[:6]}"))
        await s.flush()
        name = (
            (await s.execute(__import__("sqlalchemy").select(AgentModel))).scalars().all()[-1].name
        )
    found = await tools.lookup_agent_by_name(name)
    assert found is not None
    missing = await tools.lookup_agent_by_name("does-not-exist-xyz")
    assert missing is None


async def test_send_telegram_returns_error_without_token():
    """When no bot token is set, the tool returns a soft error instead of raising."""
    tools._telegram_client_singleton = None  # reset cache
    with patch("app.runtime.tools.settings") as mock_settings:
        mock_settings.telegram_bot_token = ""
        r = await tools.send_telegram("123", "hi")
    assert r["ok"] is False
    assert r["error"] == "telegram_not_configured"


async def test_broadcast_ops_fans_out_to_active_staff():
    """broadcast_ops sends to every active member and persists one outbound msg each."""
    from sqlalchemy import select

    from app.db.models import Message, OpsStaff

    async with session_scope() as s:
        s.add(OpsStaff(channel="telegram", chat_id="201", display_name="A", active=True))
        s.add(OpsStaff(channel="telegram", chat_id="202", display_name="B", active=True))
        s.add(OpsStaff(channel="telegram", chat_id="203", display_name="C", active=False))

    fake_bot = AsyncMock()
    fake_bot.send_message = AsyncMock(return_value=MagicMock(message_id=1))
    with patch.object(tools, "_get_telegram_bot", return_value=fake_bot):
        result = await tools.broadcast_ops("PSP_B degraded — investigating.")

    assert result["ok"] is True
    assert result["delivered"] == 2  # inactive member excluded
    assert result["recipients"] == 2
    assert fake_bot.send_message.await_count == 2

    async with session_scope() as s:
        sent = (
            (await s.execute(select(Message).where(Message.chat_id.in_(["201", "202"]))))
            .scalars()
            .all()
        )
        assert len(sent) == 2
        assert all(m.direction == "outbound" for m in sent)


async def test_broadcast_ops_no_staff_is_soft_error():
    result = await tools.broadcast_ops("nobody home")
    assert result["ok"] is False
    assert result["error"] == "no_ops_staff_paired"


async def test_lookup_merchant_known_and_unknown():
    found = await tools.lookup_merchant("Globo Bistro")
    assert found["ok"] is True
    assert found["merchant"]["id"] == "mch_globo_bistro"
    assert found["recent_summary"]["dominant_failure_code"] == "PROVIDER_TIMEOUT"

    missing = await tools.lookup_merchant("not-a-merchant")
    assert missing["ok"] is False
    assert missing["error"] == "merchant_not_found"


async def test_search_transactions_filters_by_payment_dimensions():
    result = await tools.search_transactions(
        "mch_globo_bistro",
        country="BR",
        payment_method="pix",
        status="failed",
    )
    assert result["ok"] is True
    assert result["aggregate"]["failed_count"] == 2
    assert {txn["payment_method"] for txn in result["transactions"]} == {"pix"}
    assert {txn["status"] for txn in result["transactions"]} == {"failed"}


async def test_provider_status_degraded_and_healthy_cases():
    degraded = await tools.provider_status(provider="PixHub", country="BR", payment_method="pix")
    assert degraded["ok"] is True
    assert degraded["status"] == "degraded"
    assert degraded["incidents"][0]["id"] == "inc_pixhub_br_0524"

    healthy = await tools.provider_status(provider="CardNet", country="CO", payment_method="card")
    assert healthy["ok"] is True
    assert healthy["status"] == "healthy"
    assert healthy["incidents"] == []
