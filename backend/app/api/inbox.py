from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import InboxItemRead
from app.db.models import Event, Run, Workflow
from app.db.session import get_session

router = APIRouter(prefix="/api/inbox", tags=["inbox"])


def _running_label(run: Run) -> str:
    now = datetime.now(timezone.utc)
    started = run.started_at
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    minutes = int((now - started).total_seconds() / 60)
    if minutes < 1:
        return "just now"
    if minutes < 60:
        return f"{minutes}m"
    return f"{minutes // 60}h {minutes % 60}m"


@router.get("", response_model=list[InboxItemRead])
async def list_inbox_items(
    kind: str | None = None,
    session: AsyncSession = Depends(get_session),
) -> list[InboxItemRead]:
    items: list[InboxItemRead] = []
    cutoff = datetime.now(timezone.utc) - timedelta(days=7)

    # "broke" — failed runs in the last 7 days
    for run, wf in (
        await session.execute(
            select(Run, Workflow)
            .join(Workflow, Run.workflow_id == Workflow.id)
            .where(Run.status == "failed")
            .where(Run.started_at > cutoff)
            .order_by(Run.started_at.desc())
            .limit(50)
        )
    ).all():
        items.append(
            InboxItemRead(
                id=f"broke:{run.id}",
                kind="broke",
                run_id=str(run.id),
                workflow_id=str(run.workflow_id),
                workflow_name=wf.name,
                agent_id=None,
                summary=run.error or "Run failed unexpectedly",
                context=f"Failed after running for {_running_label(run)}",
                created_at=run.started_at,
                run_status=run.status,
            )
        )

    # "has_question" — runs that have been running for >2 min (proxy for waiting on input)
    wait_threshold = datetime.now(timezone.utc) - timedelta(minutes=2)
    for run, wf in (
        await session.execute(
            select(Run, Workflow)
            .join(Workflow, Run.workflow_id == Workflow.id)
            .where(Run.status == "running")
            .where(Run.started_at < wait_threshold)
            .where(Run.started_at > cutoff)
            .order_by(Run.started_at.asc())
            .limit(50)
        )
    ).all():
        items.append(
            InboxItemRead(
                id=f"waiting:{run.id}",
                kind="has_question",
                run_id=str(run.id),
                workflow_id=str(run.workflow_id),
                workflow_name=wf.name,
                agent_id=None,
                summary="Waiting for your response",
                context=f"Has been running for {_running_label(run)}",
                created_at=run.started_at,
                run_status=run.status,
            )
        )

    # "needs_approval" — running runs with a guardrail violation event
    seen: set[str] = set()
    for run, wf, event in (
        await session.execute(
            select(Run, Workflow, Event)
            .join(Workflow, Run.workflow_id == Workflow.id)
            .join(Event, Event.run_id == Run.id)
            .where(Run.status == "running")
            .where(Event.kind == "guardrail_failed")
            .where(Run.started_at > cutoff)
            .order_by(Run.started_at.desc())
            .limit(50)
        )
    ).all():
        rid = str(run.id)
        if rid in seen:
            continue
        seen.add(rid)
        rule = event.payload.get("rule", "policy")
        items.append(
            InboxItemRead(
                id=f"approval:{run.id}",
                kind="needs_approval",
                run_id=rid,
                workflow_id=str(run.workflow_id),
                workflow_name=wf.name,
                agent_id=event.agent_id,
                summary=f"Hit a guardrail: {rule}",
                context=(event.payload.get("output") or "")[:200],
                created_at=event.created_at,
                run_status=run.status,
            )
        )

    if kind:
        items = [i for i in items if i.kind == kind]

    return sorted(items, key=lambda x: x.created_at, reverse=True)
