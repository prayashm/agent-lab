from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import (
    EventRead,
    MessageRead,
    RunRead,
    RunReceiptRead,
    RunStartRequest,
    TokenSummary,
    TokenUsageRead,
)
from app.config import get_settings
from app.db.models import AgentMessage, Event, Incident, Message, Run, TokenUsage, Workflow
from app.db.session import get_session
from app.runtime.posthog_client import get_posthog
from app.temporal_app.worker import get_temporal_client
from app.temporal_app.workflows import OrchestratorWorkflow

router = APIRouter(prefix="/api/runs", tags=["runs"])


@router.get("", response_model=list[RunRead])
async def list_runs(
    workflow_id: str | None = None, session: AsyncSession = Depends(get_session)
) -> list[Run]:
    q = select(Run).order_by(Run.started_at.desc())
    if workflow_id:
        q = q.where(Run.workflow_id == workflow_id)
    rows = (await session.execute(q.limit(200))).scalars().all()
    return list(rows)


@router.post("", response_model=RunRead, status_code=201)
async def start_run(payload: RunStartRequest, session: AsyncSession = Depends(get_session)) -> Run:
    wf = (
        await session.execute(select(Workflow).where(Workflow.id == payload.workflow_id))
    ).scalar_one_or_none()
    if wf is None:
        raise HTTPException(404, "workflow not found")
    run_id = str(uuid.uuid4())
    temporal_id = f"run:{run_id}"
    run = Run(
        id=run_id,
        workflow_id=wf.id,
        status="pending",
        input={"text": payload.input, "chat_id": payload.chat_id},
        trigger="manual",
        temporal_workflow_id=temporal_id,
    )
    session.add(run)
    await session.commit()
    await session.refresh(run)

    settings = get_settings()
    client = await get_temporal_client()
    await client.start_workflow(
        OrchestratorWorkflow.run,
        {
            "run_id": run_id,
            "workflow_id": wf.id,
            "input": payload.input,
            "chat_id": payload.chat_id,
        },
        id=temporal_id,
        task_queue=settings.temporal_task_queue,
    )
    ph = get_posthog()
    if ph:
        ph.capture(
            "run_started",
            distinct_id=settings.posthog_distinct_id,
            properties={
                "workflow_id": str(wf.id),
                "trigger": "manual",
                "input_length": len(payload.input or ""),
            },
        )
    return run


@router.get("/{run_id}", response_model=RunRead)
async def read_run(run_id: str, session: AsyncSession = Depends(get_session)) -> Run:
    run = (await session.execute(select(Run).where(Run.id == run_id))).scalar_one_or_none()
    if run is None:
        raise HTTPException(404, "run not found")
    return run


@router.post("/{run_id}/cancel", status_code=202)
async def cancel_run(run_id: str, session: AsyncSession = Depends(get_session)) -> dict:
    run = (await session.execute(select(Run).where(Run.id == run_id))).scalar_one_or_none()
    if run is None:
        raise HTTPException(404, "run not found")
    client = await get_temporal_client()
    handle = client.get_workflow_handle(workflow_id=f"run:{run_id}")
    await handle.signal(OrchestratorWorkflow.cancel)
    ph = get_posthog()
    if ph:
        ph.capture(
            "run_cancelled",
            distinct_id=get_settings().posthog_distinct_id,
            properties={"run_id": run_id, "workflow_id": str(run.workflow_id)},
        )
    return {"ok": True}


_FINISHED = {"completed", "failed", "cancelled"}


async def _delete_run_rows(run_id: str, session: AsyncSession) -> None:
    for model in (Event, Message, TokenUsage, AgentMessage, Incident):
        await session.execute(delete(model).where(model.run_id == run_id))
    await session.execute(delete(Run).where(Run.id == run_id))


@router.delete("/{run_id}", status_code=204)
async def delete_run(run_id: str, session: AsyncSession = Depends(get_session)) -> None:
    run = (await session.execute(select(Run).where(Run.id == run_id))).scalar_one_or_none()
    if run is None:
        raise HTTPException(404, "run not found")
    if run.status not in _FINISHED:
        raise HTTPException(409, "cannot delete a run that is still active; cancel it first")
    await _delete_run_rows(run_id, session)
    await session.commit()


@router.delete("", status_code=200)
async def clear_finished_runs(session: AsyncSession = Depends(get_session)) -> dict:
    run_ids = (
        (await session.execute(select(Run.id).where(Run.status.in_(_FINISHED)))).scalars().all()
    )
    for rid in run_ids:
        await _delete_run_rows(rid, session)
    await session.commit()
    return {"deleted": len(run_ids)}


@router.get("/{run_id}/events", response_model=list[EventRead])
async def list_events(
    run_id: str, since: int = 0, session: AsyncSession = Depends(get_session)
) -> list[Event]:
    q = select(Event).where(Event.run_id == run_id).order_by(Event.id)
    if since:
        q = q.where(Event.id > since)
    rows = (await session.execute(q)).scalars().all()
    return list(rows)


@router.get("/{run_id}/messages", response_model=list[MessageRead])
async def list_messages(run_id: str, session: AsyncSession = Depends(get_session)) -> list[Message]:
    rows = (
        (
            await session.execute(
                select(Message).where(Message.run_id == run_id).order_by(Message.id)
            )
        )
        .scalars()
        .all()
    )
    return list(rows)


@router.get("/{run_id}/receipt", response_model=RunReceiptRead)
async def run_receipt(run_id: str, session: AsyncSession = Depends(get_session)) -> RunReceiptRead:
    run = (await session.execute(select(Run).where(Run.id == run_id))).scalar_one_or_none()
    if run is None:
        raise HTTPException(404, "run not found")
    wf = (
        await session.execute(select(Workflow).where(Workflow.id == run.workflow_id))
    ).scalar_one_or_none()

    events = (
        (await session.execute(select(Event).where(Event.run_id == run_id).order_by(Event.id)))
        .scalars()
        .all()
    )

    steps = sum(1 for e in events if e.kind == "agent_finish")
    tool_calls = sum(1 for e in events if e.kind == "tool_call")
    guardrails = sum(1 for e in events if e.kind == "guardrail_failed")

    token_rows = (
        (await session.execute(select(TokenUsage).where(TokenUsage.run_id == run_id)))
        .scalars()
        .all()
    )
    total_tokens = sum(r.total_tokens for r in token_rows)
    cost_usd = sum(r.cost_usd for r in token_rows)

    if run.output and run.output.get("final_output"):
        import re

        text = str(run.output["final_output"])
        # Strip markdown bold/italic and collapse whitespace to a single line
        text = re.sub(r"\*{1,2}([^*]+)\*{1,2}", r"\1", text)
        text = re.sub(r"\s+", " ", text).strip()
        idx = next((i for i, c in enumerate(text[:300]) if c in ".!?"), -1)
        one_liner = text[: idx + 1] if idx > 20 else text[:220]
    elif run.status == "failed":
        one_liner = run.error or "Run failed"
    else:
        parts: list[str] = []
        if steps:
            parts.append(f"{steps} step{'s' if steps != 1 else ''}")
        if tool_calls:
            parts.append(f"{tool_calls} tool call{'s' if tool_calls != 1 else ''}")
        if guardrails:
            parts.append(f"{guardrails} guardrail trigger{'s' if guardrails != 1 else ''}")
        one_liner = ", ".join(parts) or "No output recorded"

    duration: int | None = None
    if run.finished_at and run.started_at:
        s = run.started_at.replace(tzinfo=UTC) if run.started_at.tzinfo is None else run.started_at
        f = (
            run.finished_at.replace(tzinfo=UTC)
            if run.finished_at.tzinfo is None
            else run.finished_at
        )
        duration = int((f - s).total_seconds())

    return RunReceiptRead(
        run_id=run_id,
        workflow_id=str(run.workflow_id),
        workflow_name=wf.name if wf else run.workflow_id[:8],
        one_liner=one_liner,
        steps_completed=steps,
        tool_calls=tool_calls,
        guardrail_triggers=guardrails,
        total_tokens=total_tokens,
        cost_usd=cost_usd,
        duration_seconds=duration,
        started_at=run.started_at,
    )


@router.get("/{run_id}/tokens", response_model=TokenSummary)
async def run_tokens(run_id: str, session: AsyncSession = Depends(get_session)) -> TokenSummary:
    rows = (
        (await session.execute(select(TokenUsage).where(TokenUsage.run_id == run_id)))
        .scalars()
        .all()
    )
    per_agent: dict[str, dict] = defaultdict(
        lambda: {
            "run_id": run_id,
            "agent_id": "",
            "model": "",
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "cost_usd": 0.0,
        }
    )
    totals = {
        "run_id": run_id,
        "agent_id": "*",
        "model": "*",
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "cost_usd": 0.0,
    }
    for r in rows:
        agg = per_agent[r.agent_id]
        agg["agent_id"] = r.agent_id
        agg["model"] = r.model
        agg["prompt_tokens"] += r.prompt_tokens
        agg["completion_tokens"] += r.completion_tokens
        agg["total_tokens"] += r.total_tokens
        agg["cost_usd"] += r.cost_usd
        totals["prompt_tokens"] += r.prompt_tokens
        totals["completion_tokens"] += r.completion_tokens
        totals["total_tokens"] += r.total_tokens
        totals["cost_usd"] += r.cost_usd
    return TokenSummary(
        by_agent={k: TokenUsageRead(**v) for k, v in per_agent.items()},
        totals=TokenUsageRead(**totals),
    )
