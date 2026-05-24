"""In-process pub/sub for live event streaming.

The Temporal worker writes events to Postgres via the `persist_event` activity,
which then publishes the event on this bus. WebSocket handlers in the FastAPI
process subscribe and fan out to connected clients.

Because everything runs in one process for the demo, this is the simplest path.
For multi-process deployments, swap this for Redis pub-sub / NATS / SSE bridge.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import AsyncIterator
from typing import Any


class EventBus:
    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue]] = defaultdict(set)

    async def publish(self, channel: str, message: dict[str, Any]) -> None:
        for q in list(self._subscribers[channel]):
            await q.put(message)
        for q in list(self._subscribers["*"]):
            await q.put({"channel": channel, **message})

    async def subscribe(self, channel: str) -> AsyncIterator[dict[str, Any]]:
        queue: asyncio.Queue = asyncio.Queue()
        self._subscribers[channel].add(queue)
        try:
            while True:
                msg = await queue.get()
                yield msg
        finally:
            self._subscribers[channel].discard(queue)


_BUS: EventBus | None = None


def get_event_bus() -> EventBus:
    global _BUS
    if _BUS is None:
        _BUS = EventBus()
    return _BUS
