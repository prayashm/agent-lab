from __future__ import annotations

import uuid
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import (
    EventRead,
    MessageRead,
    RunRead,
    RunStartRequest,
    TokenSummary,
    TokenUsageRead,
)
from app.config import get_settings
from app.db.models import Event, Message, Run, TokenUsage, Workflow
from app.db.session import get_session
from app.temporal_app.workflows import OrchestratorWorkflow
from app.temporal_app.worker import get_temporal_client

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
async def start_run(
    payload: RunStartRequest, session: AsyncSession = Depends(get_session)
) -> Run:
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
    return {"ok": True}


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
async def list_messages(
    run_id: str, session: AsyncSession = Depends(get_session)
) -> list[Message]:
    rows = (
        await session.execute(
            select(Message).where(Message.run_id == run_id).order_by(Message.id)
        )
    ).scalars().all()
    return list(rows)


@router.get("/{run_id}/tokens", response_model=TokenSummary)
async def run_tokens(run_id: str, session: AsyncSession = Depends(get_session)) -> TokenSummary:
    rows = (
        await session.execute(select(TokenUsage).where(TokenUsage.run_id == run_id))
    ).scalars().all()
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
