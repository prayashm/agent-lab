from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.temporal_app.events import get_event_bus

log = logging.getLogger("agentlab.ws")
router = APIRouter()


@router.websocket("/ws/runs/{run_id}")
async def run_stream(ws: WebSocket, run_id: str) -> None:
    await ws.accept()
    bus = get_event_bus()
    channel = f"run:{run_id}"

    async def pump() -> None:
        async for msg in bus.subscribe(channel):
            await ws.send_text(json.dumps(msg, default=str))

    task = asyncio.create_task(pump())
    try:
        while True:
            # Keep the connection alive; we don't expect inbound from the UI.
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


@router.websocket("/ws/events")
async def all_stream(ws: WebSocket) -> None:
    await ws.accept()
    bus = get_event_bus()

    async def pump() -> None:
        async for msg in bus.subscribe("*"):
            await ws.send_text(json.dumps(msg, default=str))

    task = asyncio.create_task(pump())
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
