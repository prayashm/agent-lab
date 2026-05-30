"""Telegram bot poller — Ops Staff pairing + HITL routing.

Model: anyone who messages the bot is an **Ops Staff Member**. Incidents raised
by a publisher/Comms agent are broadcast to every paired member (see
`tools.broadcast_ops`). This poller handles the inbound side:

  /start  → pair the sender as ops staff (auto-pairs on any message too)
  /stop   → unpair (stop receiving alerts)
  /who    → roster status
  /help   → command list

Any other message from a paired member is routed as a human-in-the-loop reply
to the most recent in-flight incident run (Temporal signal). If no incident is
active, we acknowledge and tell them they're on call.
"""

from __future__ import annotations

import asyncio
import logging

from sqlalchemy import select

from app.config import get_settings
from app.db.models import Run
from app.db.session import session_scope
from app.runtime import ops_roster
from app.runtime.posthog_client import get_posthog
from app.runtime.tools import send_telegram as send_telegram_impl
from app.temporal_app.activities import persist_message
from app.temporal_app.worker import get_temporal_client
from app.temporal_app.workflows import OrchestratorWorkflow

log = logging.getLogger("agentlab.telegram")

_task: asyncio.Task | None = None


def _sender_names(msg: dict) -> tuple[str | None, str | None]:
    frm = msg.get("from") or {}
    first = frm.get("first_name") or ""
    last = frm.get("last_name") or ""
    display = (f"{first} {last}".strip()) or frm.get("username") or None
    return display, frm.get("username")


async def _reply(chat_id: str, text: str, *, run_id: str | None = None) -> None:
    """Send an outbound Telegram message and mirror it into the Ops Comms feed."""
    await send_telegram_impl(chat_id, text)
    await persist_message(
        run_id=run_id,
        channel="telegram",
        direction="outbound",
        from_id=None,
        to_id=chat_id,
        chat_id=chat_id,
        content=text,
    )


async def _active_incident_run() -> str | None:
    """Most recent in-flight run — the one a human reply should continue."""
    async with session_scope() as s:
        run = (
            await s.execute(
                select(Run).where(Run.status == "running").order_by(Run.started_at.desc()).limit(1)
            )
        ).scalar_one_or_none()
        return run.id if run else None


async def _handle_command(
    chat_id: str, command: str, display: str | None, username: str | None
) -> bool:
    """Handle a /command. Returns True if the message was a recognized command."""
    cmd = command.split()[0].lstrip("/").lower()
    cmd = cmd.split("@")[0]  # strip @botname suffix in group chats

    if cmd == "start":
        _staff, created = await ops_roster.pair_staff(
            chat_id, display_name=display, username=username
        )
        count = await ops_roster.active_count()
        who = f", {display}" if display else ""
        await _reply(
            chat_id,
            (
                f"✅ You're paired as Ops Staff{who}.\n\n"
                f"You'll receive incident alerts here. {count} on call now.\n"
                "Reply to an active incident to add notes. Send /stop to go off call, "
                "/who to see the roster."
            ),
        )
        ph = get_posthog()
        if ph:
            ph.capture(
                "ops_staff_paired",
                distinct_id=get_settings().posthog_distinct_id,
                properties={"chat_id": chat_id, "new": created},
            )
        return True

    if cmd == "stop":
        removed = await ops_roster.unpair_staff(chat_id)
        await _reply(
            chat_id,
            "🔕 You're off call and won't get incident alerts. Send /start to rejoin."
            if removed
            else "You weren't on the roster. Send /start to join.",
        )
        return True

    if cmd in {"who", "status", "roster"}:
        staff = await ops_roster.list_active_staff()
        mine = any(m["chat_id"] == chat_id for m in staff)
        roster = (
            "\n".join(f"  • {m['display_name'] or m['chat_id']}" for m in staff) or "  (nobody)"
        )
        await _reply(
            chat_id,
            f"On-call Ops Staff ({len(staff)}):\n{roster}\n\n"
            + ("You're on call. ✅" if mine else "You're not on call — send /start."),
        )
        return True

    if cmd == "help":
        await _reply(
            chat_id,
            "Ops Staff bot commands:\n"
            "/start — go on call (receive incident alerts)\n"
            "/stop — go off call\n"
            "/who — show the on-call roster\n\n"
            "When an incident is active, just reply here to add notes for the team.",
        )
        return True

    return False


async def _handle_update(update_dict: dict) -> None:
    msg = update_dict.get("message") or update_dict.get("edited_message") or {}
    chat = msg.get("chat") or {}
    chat_id = chat.get("id")
    text = msg.get("text", "")
    if not chat_id or not text:
        return
    chat_id_str = str(chat_id)
    display, username = _sender_names(msg)
    log.info("Telegram inbound from %s (%s): %s", chat_id_str, display, text[:80])

    # Commands
    if text.lstrip().startswith("/"):
        if await _handle_command(chat_id_str, text.strip(), display, username):
            return

    # Auto-pair anyone who talks to the bot; greet first-timers.
    _staff, created = await ops_roster.pair_staff(
        chat_id_str, display_name=display, username=username
    )
    if created:
        await _handle_command(chat_id_str, "/start", display, username)

    # Route a normal message as a HITL reply to the active incident run.
    run_id = await _active_incident_run()
    await persist_message(
        run_id=run_id,
        channel="telegram",
        direction="inbound",
        from_id=chat_id_str,
        to_id=None,
        chat_id=chat_id_str,
        content=text,
        extra={"telegram_update_id": update_dict.get("update_id"), "from": display},
    )

    if run_id is None:
        if not created:
            await _reply(
                chat_id_str,
                "No incident is active right now — you're on call and I'll alert you when one is raised.",
            )
        return

    try:
        client = await get_temporal_client()
        handle = client.get_workflow_handle(workflow_id=f"run:{run_id}")
        await handle.signal(
            OrchestratorWorkflow.inbound_message,
            {"text": text, "chat_id": chat_id_str, "from": display},
        )
        log.info("Routed reply from %s to active run %s", chat_id_str, run_id)
        await _reply(chat_id_str, "📝 Noted — added to the active incident thread.", run_id=run_id)
    except Exception as e:  # noqa: BLE001
        log.warning("Failed to signal run %s: %s", run_id, e)
        await _reply(chat_id_str, "Couldn't reach the active incident workflow — please retry.")


async def _poll_loop() -> None:
    settings = get_settings()
    token = settings.telegram_bot_token
    if not token:
        log.info("Telegram poller: no TELEGRAM_BOT_TOKEN set; skipping")
        return

    log.info("Telegram poller started")
    offset: int | None = None
    import httpx

    base = f"https://api.telegram.org/bot{token}"
    async with httpx.AsyncClient(timeout=35.0) as client:
        while True:
            try:
                params: dict = {"timeout": 25}
                if offset is not None:
                    params["offset"] = offset
                r = await client.get(f"{base}/getUpdates", params=params)
                if r.status_code != 200:
                    log.warning("Telegram getUpdates %s: %s", r.status_code, r.text[:200])
                    await asyncio.sleep(2)
                    continue
                data = r.json()
                for update in data.get("result", []):
                    offset = update["update_id"] + 1
                    try:
                        await _handle_update(update)
                    except Exception:  # noqa: BLE001
                        log.exception("Failed to handle Telegram update")
            except asyncio.CancelledError:
                log.info("Telegram poller cancelled")
                raise
            except Exception:  # noqa: BLE001
                log.exception("Telegram poll loop error; backing off")
                await asyncio.sleep(3)


async def start_telegram_poller() -> asyncio.Task | None:
    global _task
    if _task and not _task.done():
        return _task
    settings = get_settings()
    if not settings.telegram_bot_token:
        return None
    _task = asyncio.create_task(_poll_loop(), name="telegram-poller")
    return _task


async def stop_telegram_poller() -> None:
    global _task
    if _task and not _task.done():
        _task.cancel()
        try:
            await _task
        except asyncio.CancelledError:
            pass
    _task = None
