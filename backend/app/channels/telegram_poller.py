"""Telegram bot poller.

When a user messages our bot, we:
  1. Look up the `ChannelBinding` for (telegram, chat_id).
  2. If a binding's `active_run_id` exists, signal that Run's workflow with the
     incoming message (HITL continuation).
  3. Otherwise, start a fresh Run on the bound workflow and pass the message as
     initial input.
  4. Persist the inbound message for the UI mirror.
"""

from __future__ import annotations

import asyncio
import logging

from sqlalchemy import select

from app.config import get_settings
from app.db.models import ChannelBinding, Run
from app.db.session import session_scope
from app.runtime.posthog_client import get_posthog
from app.temporal_app.activities import persist_message
from app.temporal_app.workflows import OrchestratorWorkflow
from app.temporal_app.worker import get_temporal_client

log = logging.getLogger("agentlab.telegram")

_task: asyncio.Task | None = None


async def _handle_update(update_dict: dict) -> None:
    msg = update_dict.get("message") or update_dict.get("edited_message") or {}
    chat = msg.get("chat") or {}
    chat_id = chat.get("id")
    text = msg.get("text", "")
    if not chat_id or not text:
        return
    chat_id_str = str(chat_id)
    log.info("Telegram inbound from %s: %s", chat_id_str, text[:80])

    async with session_scope() as s:
        binding = (
            await s.execute(
                select(ChannelBinding).where(
                    ChannelBinding.channel == "telegram",
                    ChannelBinding.chat_id == chat_id_str,
                )
            )
        ).scalar_one_or_none()
        if binding is None:
            # Auto-create a binding to the first non-template workflow if any.
            from app.db.models import Workflow

            wf = (
                await s.execute(
                    select(Workflow).where(Workflow.is_template == False).limit(1)  # noqa: E712
                )
            ).scalar_one_or_none()
            if wf is None:
                wf = (await s.execute(select(Workflow).limit(1))).scalar_one_or_none()
            if wf is None:
                log.warning("No workflow available; dropping Telegram update")
                return
            binding = ChannelBinding(channel="telegram", chat_id=chat_id_str, workflow_id=wf.id)
            s.add(binding)
            await s.flush()

        active_run_id = binding.active_run_id
        workflow_id = binding.workflow_id

    # Persist inbound message
    await persist_message(
        run_id=active_run_id,
        channel="telegram",
        direction="inbound",
        from_id=chat_id_str,
        to_id=None,
        chat_id=chat_id_str,
        content=text,
        extra={"telegram_update_id": update_dict.get("update_id")},
    )

    client = await get_temporal_client()
    settings = get_settings()

    if active_run_id:
        # Signal the in-flight workflow
        try:
            handle = client.get_workflow_handle(workflow_id=f"run:{active_run_id}")
            await handle.signal(
                OrchestratorWorkflow.inbound_message, {"text": text, "chat_id": chat_id_str}
            )
            log.info("Signalled active run %s", active_run_id)
            return
        except Exception as e:  # noqa: BLE001
            log.warning("Failed to signal active run %s: %s — starting new run", active_run_id, e)

    # No active run — start a new one
    import uuid

    run_id = str(uuid.uuid4())
    async with session_scope() as s:
        run = Run(
            id=run_id,
            workflow_id=workflow_id,
            status="pending",
            input={"text": text, "chat_id": chat_id_str},
            trigger="telegram",
            temporal_workflow_id=f"run:{run_id}",
        )
        s.add(run)
        binding = (
            await s.execute(
                select(ChannelBinding).where(
                    ChannelBinding.channel == "telegram",
                    ChannelBinding.chat_id == chat_id_str,
                )
            )
        ).scalar_one()
        binding.active_run_id = run_id

    await client.start_workflow(
        OrchestratorWorkflow.run,
        {
            "run_id": run_id,
            "workflow_id": workflow_id,
            "input": text,
            "chat_id": chat_id_str,
        },
        id=f"run:{run_id}",
        task_queue=settings.temporal_task_queue,
    )
    ph = get_posthog()
    if ph:
        ph.capture(
            "telegram_run_started",
            distinct_id=settings.posthog_distinct_id,
            properties={
                "run_id": run_id,
                "workflow_id": str(workflow_id),
                "input_length": len(text),
            },
        )
    log.info("Started Telegram-triggered run %s", run_id)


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
