from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import KNOWN_TOOLS, AgentCreate, AgentRead, AgentUpdate
from app.config import get_settings
from app.db.models import Agent as AgentModel
from app.db.session import get_session
from app.runtime.posthog_client import get_posthog

router = APIRouter(prefix="/api/agents", tags=["agents"])


def _validate(payload: AgentCreate | AgentUpdate) -> None:
    tools = getattr(payload, "tools", None)
    if tools is not None:
        bad = [t for t in tools if t not in KNOWN_TOOLS]
        if bad:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unknown tools: {bad}. Allowed: {KNOWN_TOOLS}",
            )
    model = getattr(payload, "model", None)
    if model is not None and "/" not in model:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="model must be a LiteLLM-style string like 'openrouter/<slug>'",
        )


@router.get("", response_model=list[AgentRead])
async def list_agents(session: AsyncSession = Depends(get_session)) -> list[AgentModel]:
    rows = (
        (await session.execute(select(AgentModel).order_by(AgentModel.created_at))).scalars().all()
    )
    return list(rows)


@router.post("", response_model=AgentRead, status_code=status.HTTP_201_CREATED)
async def create_agent(
    payload: AgentCreate, session: AsyncSession = Depends(get_session)
) -> AgentModel:
    _validate(payload)
    existing = (
        await session.execute(select(AgentModel).where(AgentModel.name == payload.name))
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(409, f"agent name already exists: {payload.name}")
    row = AgentModel(**payload.model_dump())
    session.add(row)
    await session.commit()
    await session.refresh(row)
    ph = get_posthog()
    if ph:
        ph.capture(
            "agent_created",
            distinct_id=get_settings().posthog_distinct_id,
            properties={
                "agent_id": str(row.id),
                "model": row.model,
                "tools_count": len(row.tools or []),
            },
        )
    return row


@router.get("/{agent_id}", response_model=AgentRead)
async def read_agent(agent_id: str, session: AsyncSession = Depends(get_session)) -> AgentModel:
    row = (
        await session.execute(select(AgentModel).where(AgentModel.id == agent_id))
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "agent not found")
    return row


@router.patch("/{agent_id}", response_model=AgentRead)
async def update_agent(
    agent_id: str,
    payload: AgentUpdate,
    session: AsyncSession = Depends(get_session),
) -> AgentModel:
    _validate(payload)
    row = (
        await session.execute(select(AgentModel).where(AgentModel.id == agent_id))
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "agent not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(row, k, v)
    await session.commit()
    await session.refresh(row)
    ph = get_posthog()
    if ph:
        ph.capture(
            "agent_updated",
            distinct_id=get_settings().posthog_distinct_id,
            properties={
                "agent_id": str(row.id),
                "model": row.model,
                "tools_count": len(row.tools or []),
            },
        )
    return row


@router.delete("/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_agent(agent_id: str, session: AsyncSession = Depends(get_session)) -> None:
    row = (
        await session.execute(select(AgentModel).where(AgentModel.id == agent_id))
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "agent not found")
    await session.delete(row)
    await session.commit()
    ph = get_posthog()
    if ph:
        ph.capture(
            "agent_deleted",
            distinct_id=get_settings().posthog_distinct_id,
            properties={"agent_id": agent_id},
        )
