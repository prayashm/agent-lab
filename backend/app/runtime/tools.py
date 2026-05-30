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
from app.db.models import AgentMessage, Incident, MemoryNote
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


# ---------- broadcast_ops ----------


async def broadcast_ops(text: str, run_id: str | None = None) -> dict[str, Any]:
    """Broadcast a message to every active Ops Staff member over Telegram.

    Each delivery is persisted as an outbound Message so the Ops Comms feed
    mirrors what staff received. Returns delivery stats.
    """
    from app.runtime.ops_roster import list_active_staff
    from app.temporal_app.activities import persist_message

    staff = await list_active_staff("telegram")
    if not staff:
        return {"ok": False, "error": "no_ops_staff_paired", "delivered": 0, "recipients": 0}

    delivered = 0
    failures: list[str] = []
    for member in staff:
        chat_id = member["chat_id"]
        result = await send_telegram(chat_id, text)
        if result.get("ok"):
            delivered += 1
            await persist_message(
                run_id=run_id,
                channel="telegram",
                direction="outbound",
                from_id=None,
                to_id=member.get("display_name") or chat_id,
                chat_id=chat_id,
                content=text,
                extra={"broadcast": True},
            )
        else:
            failures.append(f"{chat_id}:{result.get('error', 'send_failed')}")

    return {
        "ok": delivered > 0,
        "delivered": delivered,
        "recipients": len(staff),
        "failures": failures,
    }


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


# ---------- NOC Monitor tools (PSP-level anomaly detection) ----------


async def get_transaction_window(psp: str | None = None, minutes: int = 5) -> dict[str, Any]:
    """Return {count, approved, declined, approval_rate} for a PSP over the last N minutes."""
    return payments_mock.transaction_window(psp, minutes)


async def get_psp_health() -> list[dict[str, Any]]:
    """Return [{psp, approval_rate, status}] for all connected PSPs."""
    return payments_mock.psp_health_list()


async def detect_anomaly(baseline: float, current: float, drop_pct: float = 20.0) -> dict[str, Any]:
    """Return {is_anomaly, severity, drop_pct_actual} given a rate drop threshold."""
    if baseline <= 0:
        return {"is_anomaly": False, "severity": None, "drop_pct_actual": 0.0}
    actual_drop = (baseline - current) / baseline * 100
    is_anomaly = actual_drop >= drop_pct
    if not is_anomaly:
        severity = None
    elif actual_drop < 15:
        severity = "low"
    elif actual_drop < 35:
        severity = "medium"
    else:
        severity = "high"
    return {
        "is_anomaly": is_anomaly,
        "severity": severity,
        "drop_pct_actual": round(actual_drop, 1),
    }


async def raise_incident(
    run_id: str,
    from_agent_id: str,
    psp: str,
    metric: str,
    severity: str,
    detail: dict[str, Any],
) -> str:
    """Create an Incident row and publish topic='incident.raised' to the async bus."""
    from app.temporal_app.events import get_event_bus

    async with session_scope() as s:
        incident = Incident(
            run_id=run_id,
            psp=psp,
            metric=metric,
            severity=severity,
            detail=detail,
        )
        s.add(incident)
        await s.flush()
        incident_id = incident.id

        bus_msg = AgentMessage(
            run_id=run_id,
            from_agent=from_agent_id,
            to_agent=None,
            topic="incident.raised",
            payload={"incident_id": incident_id, "psp": psp, "severity": severity, **detail},
            status="pending",
        )
        s.add(bus_msg)
        await s.flush()
        bus_msg_id = bus_msg.id

    bus = get_event_bus()
    bus.publish(
        f"run:{run_id}",
        {
            "kind": "agent_message",
            "topic": "incident.raised",
            "payload": {
                "incident_id": incident_id,
                "bus_msg_id": bus_msg_id,
                "psp": psp,
                "severity": severity,
            },
        },
    )
    return incident_id


# ---------- Comms & Reporting agent tools ----------


async def get_incident(incident_id: str) -> dict[str, Any]:
    """Fetch a payment incident by ID."""
    async with session_scope() as s:
        row = (
            await s.execute(select(Incident).where(Incident.id == incident_id))
        ).scalar_one_or_none()
    if row is None:
        return {"ok": False, "error": "incident_not_found"}
    return {
        "ok": True,
        "id": row.id,
        "psp": row.psp,
        "metric": row.metric,
        "severity": row.severity,
        "detail": row.detail,
        "postmortem": row.postmortem,
        "created_at": row.created_at.isoformat(),
    }


async def draft_client_update(incident: dict[str, Any], audience: str = "ops") -> str:
    """Draft a status update for the given audience ('ops' or 'executive')."""
    psp = incident.get("psp", "the affected provider")
    metric = incident.get("metric", "approval_rate")
    severity = incident.get("severity", "medium")
    detail = incident.get("detail", {})
    baseline = detail.get("baseline_rate", incident.get("baseline_rate", "N/A"))
    current = detail.get("current_rate", incident.get("current_rate", "N/A"))
    volume = detail.get("affected_volume", detail.get("volume_last_5m", "unknown"))

    if audience == "executive":
        return (
            f"[INCIDENT ALERT] {psp} degradation detected. "
            f"Approval rate: {current}% (baseline: {baseline}%). "
            f"Severity: {severity.upper()}. Team is investigating and will update in 15 min."
        )
    return (
        f"[OPS ALERT] {psp} {metric} degradation.\n"
        f"Current: {current}% vs baseline {baseline}%. Severity: {severity}.\n"
        f"Affected volume: {volume} txns in last 5 min.\n"
        f"Team is on it. Updates every 15 min or on resolution."
    )


async def write_postmortem(incident_id: str, text: str) -> dict[str, Any]:
    """Save a postmortem entry to an incident."""
    async with session_scope() as s:
        row = (
            await s.execute(select(Incident).where(Incident.id == incident_id))
        ).scalar_one_or_none()
        if row is None:
            return {"ok": False, "error": "incident_not_found"}
        row.postmortem = text
    return {"ok": True, "incident_id": incident_id}


async def compile_health_report(period: str = "24h") -> str:
    """Compile a payment operations health report for the given period."""
    health = payments_mock.psp_health_list()
    healthy = [p for p in health if p["status"] == "healthy"]
    degraded = [p for p in health if p["status"] != "healthy"]

    lines = [
        f"Payment Operations Health Report ({period})",
        f"PSPs: {len(health)} total | {len(healthy)} healthy | {len(degraded)} degraded",
        "",
    ]
    for psp in health:
        marker = "[OK]" if psp["status"] == "healthy" else "[!!]"
        lines.append(f"  {marker} {psp['psp']}: {psp['approval_rate']}% approval — {psp['status']}")

    if degraded:
        lines.append(f"\nAction required: {', '.join(p['psp'] for p in degraded)}")
    else:
        lines.append("\nAll PSPs operating within normal parameters.")

    return "\n".join(lines)
