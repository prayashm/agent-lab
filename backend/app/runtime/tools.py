"""Tool implementations.

Each tool is a plain async function. They're invoked from inside Pydantic AI agents
(via the AgentFactory binding) and also exposed as Temporal Activities so that
durable workflows can call them with retries/observability.
"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import select

from app.config import get_settings
from app.db.models import Agent as AgentModel
from app.db.models import MemoryNote
from app.db.session import session_scope
from app.runtime import payments_mock

settings = get_settings()


# ---------- web_search ----------


async def web_search(query: str, max_results: int = 5) -> list[dict[str, str]]:
    """DuckDuckGo Instant Answer + HTML search (no API key required).

    Returns a list of {title, url, snippet}. Best-effort; if DDG is blocked,
    falls back to an empty list rather than failing the agent run.
    """
    results: list[dict[str, str]] = []
    try:
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
            # Instant Answer JSON
            r = await client.get(
                "https://api.duckduckgo.com/",
                params={"q": query, "format": "json", "no_html": "1", "skip_disambig": "1"},
            )
            if r.status_code == 200:
                data = r.json()
                if data.get("AbstractText"):
                    results.append(
                        {
                            "title": data.get("Heading") or query,
                            "url": data.get("AbstractURL") or "",
                            "snippet": data["AbstractText"],
                        }
                    )
                for topic in data.get("RelatedTopics", [])[: max_results - len(results)]:
                    if "Text" in topic and "FirstURL" in topic:
                        results.append(
                            {
                                "title": topic["Text"][:80],
                                "url": topic["FirstURL"],
                                "snippet": topic["Text"],
                            }
                        )
            # If we still have nothing, try the lite HTML endpoint
            if not results:
                r2 = await client.get(
                    "https://html.duckduckgo.com/html/",
                    params={"q": query},
                    headers={"User-Agent": "Mozilla/5.0 (agent-lab)"},
                )
                if r2.status_code == 200:
                    pattern = re.compile(
                        r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>([^<]+)</a>.*?'
                        r'class="result__snippet"[^>]*>([\s\S]*?)</a>',
                        re.IGNORECASE,
                    )
                    for m in pattern.finditer(r2.text):
                        results.append(
                            {
                                "url": m.group(1),
                                "title": re.sub(r"<[^>]+>", "", m.group(2)).strip(),
                                "snippet": re.sub(r"<[^>]+>", "", m.group(3)).strip(),
                            }
                        )
                        if len(results) >= max_results:
                            break
    except Exception as e:  # noqa: BLE001
        return [{"title": "search_error", "url": "", "snippet": str(e)}]
    return results[:max_results]


# ---------- send_telegram ----------

_telegram_client_singleton: Any = None


def _get_telegram_bot() -> Any:
    """Lazy-load the Telegram Bot. Returns None if no token is configured."""
    global _telegram_client_singleton
    if _telegram_client_singleton is not None:
        return _telegram_client_singleton
    from app.config import get_settings as _gs

    token = _gs().telegram_bot_token
    if not token:
        return None
    from telegram import Bot

    _telegram_client_singleton = Bot(token=token)
    return _telegram_client_singleton


async def send_telegram(chat_id: str | int, text: str) -> dict[str, Any]:
    """Send a Telegram message. Returns {"ok": bool, "message_id": int | None}."""
    bot = _get_telegram_bot()
    if bot is None:
        return {"ok": False, "error": "telegram_not_configured", "message_id": None}
    msg = await bot.send_message(chat_id=int(chat_id), text=text)
    return {"ok": True, "message_id": msg.message_id}


# ---------- workspace_read / workspace_write ----------


def _safe_workspace_path(run_id: str, relative: str) -> Path:
    base = settings.workspace_path / run_id
    base.mkdir(parents=True, exist_ok=True)
    target = (base / relative).resolve()
    if not str(target).startswith(str(base.resolve())):
        raise ValueError(f"Path escapes workspace: {relative}")
    return target


async def workspace_write(run_id: str, path: str, content: str) -> dict[str, Any]:
    target = _safe_workspace_path(run_id, path)
    target.parent.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread(target.write_text, content, encoding="utf-8")
    return {"ok": True, "path": str(target.relative_to(settings.workspace_path))}


async def workspace_read(run_id: str, path: str) -> dict[str, Any]:
    target = _safe_workspace_path(run_id, path)
    if not target.exists():
        return {"ok": False, "error": "not_found", "content": ""}
    content = await asyncio.to_thread(target.read_text, encoding="utf-8")
    return {"ok": True, "content": content}


# ---------- memory_read / memory_write ----------


async def memory_write(agent_id: str, key: str, value: str) -> dict[str, Any]:
    async with session_scope() as s:
        existing = (
            await s.execute(
                select(MemoryNote).where(MemoryNote.agent_id == agent_id, MemoryNote.key == key)
            )
        ).scalar_one_or_none()
        if existing is None:
            s.add(MemoryNote(agent_id=agent_id, key=key, value=value))
        else:
            existing.value = value
    return {"ok": True}


async def memory_read(agent_id: str, key: str | None = None) -> dict[str, Any]:
    async with session_scope() as s:
        q = select(MemoryNote).where(MemoryNote.agent_id == agent_id)
        if key is not None:
            q = q.where(MemoryNote.key == key)
        rows = (await s.execute(q)).scalars().all()
    return {
        "notes": [
            {"key": n.key, "value": n.value, "updated_at": n.updated_at.isoformat()} for n in rows
        ]
    }


# ---------- handoff_to_agent (used during free-form runs; full multi-agent
# graphs are coordinated by OrchestratorWorkflow rather than this tool) ----------


async def lookup_agent_by_name(name: str) -> str | None:
    async with session_scope() as s:
        agent = (
            await s.execute(select(AgentModel).where(AgentModel.name == name))
        ).scalar_one_or_none()
        return agent.id if agent else None


# ---------- deterministic payments mock tools ----------


async def lookup_merchant(merchant_id_or_name: str) -> dict[str, Any]:
    merchant = payments_mock.find_merchant(merchant_id_or_name)
    if merchant is None:
        return {
            "ok": False,
            "merchant": None,
            "recent_summary": None,
            "error": "merchant_not_found",
        }
    txns = payments_mock.transactions_for_merchant(merchant["id"])
    summary = payments_mock.summarize_transactions(txns)
    return {
        "ok": True,
        "merchant": merchant,
        "recent_summary": {
            **summary,
            "dominant_failure_code": next(iter(summary["failure_codes"]), None),
            "high_impact": summary["failed_count"] >= 3 or summary["success_rate"] < 0.7,
        },
    }


async def search_transactions(
    merchant_id: str,
    country: str | None = None,
    payment_method: str | None = None,
    status: str | None = None,
    limit: int = 10,
) -> dict[str, Any]:
    merchant = payments_mock.find_merchant(merchant_id)
    if merchant is None:
        return {
            "ok": False,
            "transactions": [],
            "aggregate": {},
            "error": "merchant_not_found",
        }

    rows = payments_mock.transactions_for_merchant(merchant["id"])
    if country:
        rows = [
            txn
            for txn in rows
            if payments_mock.normalize(txn["country"]) == payments_mock.normalize(country)
        ]
    if payment_method:
        rows = [
            txn
            for txn in rows
            if payments_mock.normalize(txn["payment_method"])
            == payments_mock.normalize(payment_method)
        ]
    if status:
        rows = [
            txn
            for txn in rows
            if payments_mock.normalize(txn["status"]) == payments_mock.normalize(status)
        ]

    safe_limit = max(1, min(int(limit or 10), 50))
    return {
        "ok": True,
        "transactions": rows[:safe_limit],
        "aggregate": {
            **payments_mock.summarize_transactions(rows),
            "filters": {
                "merchant_id": merchant["id"],
                "country": country,
                "payment_method": payment_method,
                "status": status,
                "limit": safe_limit,
            },
        },
    }


async def provider_status(
    provider: str | None = None,
    country: str | None = None,
    payment_method: str | None = None,
) -> dict[str, Any]:
    rows = payments_mock.PROVIDER_HEALTH
    if provider:
        rows = [
            row
            for row in rows
            if payments_mock.normalize(row["provider"]) == payments_mock.normalize(provider)
        ]
    if country:
        rows = [
            row
            for row in rows
            if payments_mock.normalize(row["country"]) == payments_mock.normalize(country)
        ]
    if payment_method:
        rows = [
            row
            for row in rows
            if payments_mock.normalize(row["payment_method"])
            == payments_mock.normalize(payment_method)
        ]

    if not rows:
        return {
            "ok": False,
            "provider": provider,
            "status": "unknown",
            "incidents": [],
            "recommendation": "No matching mock provider status was found for the supplied filters.",
        }

    statuses = {row["status"] for row in rows}
    overall = "healthy" if statuses == {"healthy"} else "degraded"
    incidents = [incident for row in rows for incident in row["incidents"]]
    recommendations = [row["recommendation"] for row in rows]
    provider_label = (
        rows[0]["provider"] if len({row["provider"] for row in rows}) == 1 else "multiple"
    )
    return {
        "ok": True,
        "provider": provider_label,
        "status": overall,
        "incidents": incidents,
        "recommendation": " ".join(dict.fromkeys(recommendations)),
    }
