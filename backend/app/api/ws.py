from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from app.config import get_settings
from app.temporal_app.events import get_event_bus

log = logging.getLogger("agentlab.ws")
router = APIRouter()


def _ws_auth(api_key: str) -> bool:
    secret = get_settings().api_secret
    return not secret or api_key == secret


@router.websocket("/ws/runs/{run_id}")
async def run_stream(ws: WebSocket, run_id: str, api_key: str = Query(default="")) -> None:
    if not _ws_auth(api_key):
        await ws.close(code=4401)
        return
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
async def all_stream(ws: WebSocket, api_key: str = Query(default="")) -> None:
    if not _ws_auth(api_key):
        await ws.close(code=4401)
        return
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
