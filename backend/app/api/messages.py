from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import (
    ChannelBindingCreate,
    ChannelBindingRead,
    MessageRead,
)
from app.db.models import ChannelBinding, Message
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


@router.get("/bindings", response_model=list[ChannelBindingRead])
async def list_bindings(session: AsyncSession = Depends(get_session)) -> list[ChannelBinding]:
    rows = (await session.execute(select(ChannelBinding))).scalars().all()
    return list(rows)


@router.post("/bindings", response_model=ChannelBindingRead, status_code=201)
async def create_binding(
    payload: ChannelBindingCreate, session: AsyncSession = Depends(get_session)
) -> ChannelBinding:
    row = ChannelBinding(**payload.model_dump())
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row
