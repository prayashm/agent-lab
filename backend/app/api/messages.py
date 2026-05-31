from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import (
    AgentMessageRead,
    MessageRead,
    OpsStaffRead,
)
from app.db.models import AgentMessage, Message, OpsStaff
from app.db.session import get_session

router = APIRouter(prefix="/api", tags=["messages"])


@router.get("/messages", response_model=list[MessageRead])
async def list_messages(
    chat_id: str | None = None,
    channel: str | None = None,
    limit: int = 200,
    session: AsyncSession = Depends(get_session),
) -> list[Message]:
    q = select(Message).order_by(Message.id.desc())
    if chat_id:
        q = q.where(Message.chat_id == chat_id)
    if channel:
        q = q.where(Message.channel == channel)
    rows = (await session.execute(q.limit(limit))).scalars().all()
    return list(reversed(rows))


@router.get("/ops-staff", response_model=list[OpsStaffRead])
async def list_ops_staff(
    active_only: bool = True,
    session: AsyncSession = Depends(get_session),
) -> list[OpsStaff]:
    """List paired Ops Staff members. Incident broadcasts fan out to active ones."""
    q = select(OpsStaff).order_by(OpsStaff.paired_at.asc())
    if active_only:
        q = q.where(OpsStaff.active == True)  # noqa: E712
    rows = (await session.execute(q)).scalars().all()
    return list(rows)


@router.get("/agent-messages", response_model=list[AgentMessageRead])
async def list_agent_messages(
    run_id: str | None = None,
    topic: str | None = None,
    status: str | None = None,
    limit: int = 200,
    session: AsyncSession = Depends(get_session),
) -> list[AgentMessage]:
    """List async bus messages (agent-to-agent). Visible in the Live Monitor bus feed."""
    q = select(AgentMessage).order_by(AgentMessage.created_at.asc())
    if run_id:
        q = q.where(AgentMessage.run_id == run_id)
    if topic:
        q = q.where(AgentMessage.topic == topic)
    if status:
        q = q.where(AgentMessage.status == status)
    rows = (await session.execute(q.limit(limit))).scalars().all()
    return list(rows)
