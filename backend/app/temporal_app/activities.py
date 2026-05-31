"""Temporal Activities — side-effectful work the workflow defers to the worker.

Activities can do I/O, network calls, DB writes. Workflow code calls them via
`workflow.execute_activity(...)` to get retries + observability.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from temporalio import activity

from app.db.models import Agent as AgentModel
from app.db.models import Event, Message, Run, TokenUsage
from app.db.session import session_scope
from app.runtime.agent_factory import AgentDeps, build_agent
from app.runtime.cost import estimate_cost, extract_usage
from app.runtime.guardrails import CostCapExceeded, GuardrailViolation, check_cost_cap
from app.runtime.posthog_client import get_posthog
from app.runtime.tools import send_telegram as send_telegram_impl
from app.temporal_app.events import get_event_bus


def _iso(dt: datetime) -> str:
    return dt.replace(tzinfo=dt.tzinfo or UTC).isoformat()


@activity.defn
async def persist_event(
    run_id: str, agent_id: str | None, kind: str, payload: dict[str, Any]
) -> int:
    """Append an event to the DB and publish to the in-process bus."""
    async with session_scope() as s:
        e = Event(run_id=run_id, agent_id=agent_id, kind=kind, payload=payload)
        s.add(e)
        await s.flush()
        event_id = e.id
        created_at = e.created_at
    await get_event_bus().publish(
        f"run:{run_id}",
        {
            "id": event_id,
            "run_id": run_id,
            "agent_id": agent_id,
            "kind": kind,
            "payload": payload,
            "created_at": _iso(created_at),
        },
    )
    return event_id


@activity.defn
async def persist_message(
    run_id: str | None,
    channel: str,
    direction: str,
    from_id: str | None,
    to_id: str | None,
    chat_id: str | None,
    content: str,
    extra: dict[str, Any] | None = None,
) -> int:
    async with session_scope() as s:
        m = Message(
            run_id=run_id,
            channel=channel,
            direction=direction,
            from_id=from_id,
            to_id=to_id,
            chat_id=chat_id,
            content=content,
            extra=extra or {},
        )
        s.add(m)
        await s.flush()
        message_id = m.id
        created_at = m.created_at
    if run_id:
        await get_event_bus().publish(
            f"run:{run_id}",
            {
                "kind": "message",
                "run_id": run_id,
                "agent_id": from_id if direction == "outbound" else to_id,
                "payload": {
                    "channel": channel,
                    "direction": direction,
                    "from_id": from_id,
                    "to_id": to_id,
                    "chat_id": chat_id,
                    "content": content,
                },
                "created_at": _iso(created_at),
            },
        )
    return message_id


@activity.defn
async def update_run_status(
    run_id: str,
    status: str,
    output: dict[str, Any] | None = None,
    error: str | None = None,
) -> None:
    async with session_scope() as s:
        run = (await s.execute(select(Run).where(Run.id == run_id))).scalar_one()
        run.status = status
        if output is not None:
            run.output = output
        if error is not None:
            run.error = error
        if status in {"completed", "failed", "cancelled"}:
            run.finished_at = datetime.now(UTC)
    await get_event_bus().publish(
        f"run:{run_id}",
        {
            "kind": "run_status",
            "run_id": run_id,
            "payload": {"status": status, "error": error},
            "created_at": datetime.now(UTC).isoformat(),
        },
    )
    if status in {"completed", "failed"}:
        ph = get_posthog()
        if ph:
            from app.config import get_settings as _gs

            event_name = "run_completed" if status == "completed" else "run_failed"
            ph.capture(
                event_name,
                distinct_id=_gs().posthog_distinct_id,
                properties={"run_id": run_id, "has_error": error is not None},
            )


@activity.defn
async def run_agent_step(
    run_id: str,
    agent_id: str,
    prompt: str,
    history_messages: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Invoke a single agent step and persist token usage + events.

    Returns {"output": str, "tool_calls": [...], "tokens": {...}, "cost_usd": float}.
    Raises on guardrail or model failure (Temporal will then surface the error).
    """
    from temporalio.exceptions import ApplicationError

    from app.config import get_settings as _gs

    if not _gs().openrouter_api_key:
        msg = "OPENROUTER_API_KEY is not set. Open /settings, paste your key, save."
        await persist_event(run_id, agent_id, "error", {"error": msg, "type": "MissingAPIKey"})
        # non_retryable=True so the workflow fails fast instead of retrying 3x
        raise ApplicationError(msg, type="MissingAPIKey", non_retryable=True)

    async with session_scope() as s:
        row = (
            await s.execute(select(AgentModel).where(AgentModel.id == agent_id))
        ).scalar_one_or_none()
        run_row = (await s.execute(select(Run).where(Run.id == run_id))).scalar_one_or_none()
    if row is None:
        raise ValueError(f"Agent not found: {agent_id}")

    chat_id: str | None = (run_row.input or {}).get("chat_id") if run_row else None
    deps = AgentDeps(run_id=run_id, agent_id=row.id, agent_name=row.name, chat_id=chat_id)
    pyd_agent = build_agent(row)

    # Stream tool calls to the Live Monitor as they happen (mid-step visibility),
    # rather than only surfacing them bundled into the final agent_finish.
    from pydantic_ai.messages import FunctionToolCallEvent

    async def _stream_tool_calls(_ctx, events) -> None:
        async for ev in events:
            if isinstance(ev, FunctionToolCallEvent):
                part = ev.part
                args = getattr(part, "args", None)
                if isinstance(args, str):
                    args = args[:300]
                try:
                    await persist_event(
                        run_id,
                        agent_id,
                        "tool_call",
                        {"tool_name": getattr(part, "tool_name", ""), "args": args},
                    )
                except Exception:  # noqa: BLE001 — telemetry only, never break the run
                    pass

    # Compose conversation: prior history (if any) + user prompt.
    full_prompt = prompt
    if history_messages:
        prior = "\n\n".join(
            f"[{m.get('from', '?')}]: {m.get('content', '')}" for m in history_messages
        )
        full_prompt = f"{prior}\n\n[user]: {prompt}"

    await persist_event(run_id, agent_id, "agent_start", {"input": full_prompt})

    try:
        result = await pyd_agent.run(
            full_prompt, deps=deps, event_stream_handler=_stream_tool_calls
        )
    except GuardrailViolation as e:
        await persist_event(run_id, agent_id, "guardrail_failed", {"error": str(e)})
        ph = get_posthog()
        if ph:
            ph.capture(
                "guardrail_triggered",
                distinct_id=_gs().posthog_distinct_id,
                properties={
                    "run_id": run_id,
                    "agent_id": agent_id,
                    "guardrail_type": "output_validation",
                },
            )
        raise
    except Exception as e:  # noqa: BLE001
        # Surface model errors as events; re-raise so Temporal can retry/fail.
        await persist_event(run_id, agent_id, "error", {"error": str(e), "type": type(e).__name__})
        raise

    # Extract tool calls + usage from the run result.
    tool_calls: list[dict[str, Any]] = []
    try:
        for msg in result.new_messages():
            for part in getattr(msg, "parts", []):
                pt = type(part).__name__
                if pt == "ToolCallPart":
                    tool_calls.append(
                        {
                            "tool_name": getattr(part, "tool_name", ""),
                            "args": getattr(part, "args", None),
                        }
                    )
    except Exception:  # noqa: BLE001 — best-effort introspection
        pass

    usage = getattr(result, "usage", lambda: None)()
    p, c, t = extract_usage(usage)
    cost = estimate_cost(row.model, p, c)

    # Check cost cap guardrail before persisting — hard stop, not a retry.
    try:
        check_cost_cap(list(row.guardrails or []), cost)
    except CostCapExceeded as e:
        await persist_event(
            run_id, agent_id, "guardrail_failed", {"error": str(e), "type": "CostCapExceeded"}
        )
        ph = get_posthog()
        if ph:
            ph.capture(
                "guardrail_triggered",
                distinct_id=_gs().posthog_distinct_id,
                properties={
                    "run_id": run_id,
                    "agent_id": agent_id,
                    "guardrail_type": "cost_cap_exceeded",
                },
            )
        raise

    async with session_scope() as s:
        s.add(
            TokenUsage(
                run_id=run_id,
                agent_id=agent_id,
                model=row.model,
                prompt_tokens=p,
                completion_tokens=c,
                total_tokens=t,
                cost_usd=cost,
            )
        )

    output_text = str(result.output)
    await persist_event(
        run_id,
        agent_id,
        "agent_finish",
        {
            "output": output_text,
            "tool_calls": tool_calls,
            "prompt_tokens": p,
            "completion_tokens": c,
            "total_tokens": t,
            "cost_usd": cost,
        },
    )
    ph = get_posthog()
    if ph:
        ph.capture(
            "agent_step_completed",
            distinct_id=_gs().posthog_distinct_id,
            properties={
                "run_id": run_id,
                "agent_id": agent_id,
                "model": row.model,
                "total_tokens": t,
                "cost_usd": cost,
                "tool_call_count": len(tool_calls),
            },
        )
    return {
        "output": output_text,
        "tool_calls": tool_calls,
        "tokens": {"prompt": p, "completion": c, "total": t},
        "cost_usd": cost,
    }


@activity.defn
async def send_telegram_message(chat_id: str, text: str) -> dict[str, Any]:
    return await send_telegram_impl(chat_id, text)


@activity.defn
async def load_workflow_graph(workflow_id: str) -> dict[str, Any]:
    from app.db.models import Workflow

    async with session_scope() as s:
        wf = (await s.execute(select(Workflow).where(Workflow.id == workflow_id))).scalar_one()
        return {"id": wf.id, "name": wf.name, "graph": wf.graph}


@activity.defn
async def load_agent_brief(agent_id: str) -> dict[str, Any]:
    async with session_scope() as s:
        row = (await s.execute(select(AgentModel).where(AgentModel.id == agent_id))).scalar_one()
        return {"id": row.id, "name": row.name, "tools": row.tools}
