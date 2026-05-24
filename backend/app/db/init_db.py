from __future__ import annotations

from app.db.models import Base
from app.db.session import engine


async def init_db() -> None:
    """Create tables if they don't exist. SQLite-friendly; production would use Alembic."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
