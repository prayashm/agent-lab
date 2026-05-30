from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import WorkflowCreate, WorkflowRead, WorkflowUpdate
from app.config import get_settings
from app.db.models import ChannelBinding, Event, Message, Run, TokenUsage, Workflow
from app.db.session import get_session
from app.runtime.posthog_client import get_posthog

router = APIRouter(prefix="/api/workflows", tags=["workflows"])


@router.get("", response_model=list[WorkflowRead])
async def list_workflows(session: AsyncSession = Depends(get_session)) -> list[Workflow]:
    rows = (await session.execute(select(Workflow).order_by(Workflow.created_at))).scalars().all()
    return list(rows)


@router.post("", response_model=WorkflowRead, status_code=status.HTTP_201_CREATED)
async def create_workflow(
    payload: WorkflowCreate, session: AsyncSession = Depends(get_session)
) -> Workflow:
    existing = (
        await session.execute(select(Workflow).where(Workflow.name == payload.name))
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(409, f"workflow name already exists: {payload.name}")
    row = Workflow(**payload.model_dump())
    session.add(row)
    await session.commit()
    await session.refresh(row)
    ph = get_posthog()
    if ph:
        ph.capture(
            "workflow_created",
            distinct_id=get_settings().posthog_distinct_id,
            properties={"workflow_id": str(row.id), "is_template": row.is_template},
        )
    return row


@router.get("/{workflow_id}", response_model=WorkflowRead)
async def read_workflow(workflow_id: str, session: AsyncSession = Depends(get_session)) -> Workflow:
    row = (
        await session.execute(select(Workflow).where(Workflow.id == workflow_id))
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "workflow not found")
    return row


@router.patch("/{workflow_id}", response_model=WorkflowRead)
async def update_workflow(
    workflow_id: str,
    payload: WorkflowUpdate,
    session: AsyncSession = Depends(get_session),
) -> Workflow:
    row = (
        await session.execute(select(Workflow).where(Workflow.id == workflow_id))
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "workflow not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(row, k, v)
    await session.commit()
    await session.refresh(row)
    ph = get_posthog()
    if ph:
        ph.capture(
            "workflow_updated",
            distinct_id=get_settings().posthog_distinct_id,
            properties={"workflow_id": str(row.id), "is_template": row.is_template},
        )
    return row


@router.delete("/{workflow_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_workflow(workflow_id: str, session: AsyncSession = Depends(get_session)) -> None:
    row = (
        await session.execute(select(Workflow).where(Workflow.id == workflow_id))
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "workflow not found")
    run_ids = (
        (await session.execute(select(Run.id).where(Run.workflow_id == workflow_id)))
        .scalars()
        .all()
    )
    if run_ids:
        await session.execute(delete(Event).where(Event.run_id.in_(run_ids)))
        await session.execute(delete(TokenUsage).where(TokenUsage.run_id.in_(run_ids)))
        await session.execute(delete(Message).where(Message.run_id.in_(run_ids)))
        await session.execute(delete(Run).where(Run.id.in_(run_ids)))
    await session.execute(delete(ChannelBinding).where(ChannelBinding.workflow_id == workflow_id))
    await session.delete(row)
    await session.commit()
    ph = get_posthog()
    if ph:
        ph.capture(
            "workflow_deleted",
            distinct_id=get_settings().posthog_distinct_id,
            properties={"workflow_id": workflow_id, "run_count": len(run_ids)},
        )
