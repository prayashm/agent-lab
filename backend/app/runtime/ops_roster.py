"""Ops-staff roster helpers.

Anyone who messages the Telegram bot becomes a paired Ops Staff member. Incident
broadcasts fan out to every active member. These helpers are shared by the
Telegram poller (pairing) and the broadcast tool (fan-out).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from app.db.models import OpsStaff
from app.db.session import session_scope


async def pair_staff(
    chat_id: str,
    *,
    display_name: str | None = None,
    username: str | None = None,
    channel: str = "telegram",
) -> tuple[dict[str, Any], bool]:
    """Register (or re-activate) an ops-staff member. Returns (staff_dict, created)."""
    async with session_scope() as s:
        row = (
            await s.execute(
                select(OpsStaff).where(OpsStaff.channel == channel, OpsStaff.chat_id == chat_id)
            )
        ).scalar_one_or_none()
        created = row is None
        if row is None:
            row = OpsStaff(
                channel=channel,
                chat_id=chat_id,
                display_name=display_name,
                username=username,
                active=True,
            )
            s.add(row)
        else:
            row.active = True
            if display_name:
                row.display_name = display_name
            if username:
                row.username = username
        await s.flush()
        return _to_dict(row), created


async def unpair_staff(chat_id: str, *, channel: str = "telegram") -> bool:
    """Deactivate a member. Returns True if a member was found and deactivated."""
    async with session_scope() as s:
        row = (
            await s.execute(
                select(OpsStaff).where(OpsStaff.channel == channel, OpsStaff.chat_id == chat_id)
            )
        ).scalar_one_or_none()
        if row is None or not row.active:
            return False
        row.active = False
        return True


async def list_active_staff(channel: str = "telegram") -> list[dict[str, Any]]:
    async with session_scope() as s:
        rows = (
            (
                await s.execute(
                    select(OpsStaff)
                    .where(OpsStaff.channel == channel, OpsStaff.active == True)  # noqa: E712
                    .order_by(OpsStaff.paired_at.asc())
                )
            )
            .scalars()
            .all()
        )
        return [_to_dict(r) for r in rows]


async def active_count(channel: str = "telegram") -> int:
    return len(await list_active_staff(channel))


def _to_dict(row: OpsStaff) -> dict[str, Any]:
    return {
        "id": row.id,
        "channel": row.channel,
        "chat_id": row.chat_id,
        "display_name": row.display_name,
        "username": row.username,
        "active": row.active,
    }
