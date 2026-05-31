from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, func, select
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


@router.delete("/messages")
async def clear_messages(
    channel: str | None = None,
    chat_id: str | None = None,
    session: AsyncSession = Depends(get_session),
) -> dict[str, int]:
    """Delete persisted messages (the Ops Comms feed). Optionally scoped by channel
    or chat_id. Used to reset the demo to a clean state."""
    q = delete(Message)
    if channel:
        q = q.where(Message.channel == channel)
    if chat_id:
        q = q.where(Message.chat_id == chat_id)
    result = await session.execute(q)
    await session.commit()
    return {"deleted": result.rowcount or 0}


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


@router.delete("/ops-staff")
async def clear_ops_staff(session: AsyncSession = Depends(get_session)) -> dict[str, int]:
    """Unpair every Ops Staff member (clears the on-call roster). Used to reset the
    demo so pairing can be shown live with /start."""
    count = (await session.execute(select(func.count()).select_from(OpsStaff))).scalar_one()
    await session.execute(delete(OpsStaff))
    await session.commit()
    return {"deleted": int(count)}


@router.delete("/ops-staff/{staff_id}", status_code=204)
async def remove_ops_staff(staff_id: int, session: AsyncSession = Depends(get_session)) -> None:
    """Remove a single Ops Staff member from the roster."""
    row = (
        await session.execute(select(OpsStaff).where(OpsStaff.id == staff_id))
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "ops staff not found")
    await session.delete(row)
    await session.commit()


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
