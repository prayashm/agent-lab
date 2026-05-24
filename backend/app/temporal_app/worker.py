"""Temporal worker lifecycle helpers."""

from __future__ import annotations

import asyncio
import os

from temporalio.client import Client, TLSConfig
from temporalio.worker import Worker

from app.config import get_settings
from app.temporal_app.activities import (
    load_agent_brief,
    load_workflow_graph,
    persist_event,
    persist_message,
    run_agent_step,
    send_telegram_message,
    update_run_status,
)
from app.temporal_app.workflows import OrchestratorWorkflow


_client: Client | None = None
_worker_task: asyncio.Task | None = None


async def get_temporal_client() -> Client:
    global _client
    if _client is None:
        s = get_settings()
        api_key = os.environ.get("TEMPORAL_API_KEY", "")
        cert_pem = os.environ.get("TEMPORAL_TLS_CERT", "")
        key_pem = os.environ.get("TEMPORAL_TLS_KEY", "")

        if api_key:
            # Temporal Cloud API key auth — TLS required but no client certs.
            tls: TLSConfig | bool = True
            _client = await Client.connect(
                s.temporal_host,
                namespace=s.temporal_namespace,
                api_key=api_key,
                tls=tls,
            )
        elif cert_pem and key_pem:
            # Temporal Cloud mTLS cert auth.
            _client = await Client.connect(
                s.temporal_host,
                namespace=s.temporal_namespace,
                tls=TLSConfig(
                    client_cert=cert_pem.encode(),
                    client_private_key=key_pem.encode(),
                ),
            )
        else:
            # Local dev — no TLS.
            _client = await Client.connect(
                s.temporal_host,
                namespace=s.temporal_namespace,
            )
    return _client


async def start_worker() -> asyncio.Task:
    global _worker_task
    if _worker_task and not _worker_task.done():
        return _worker_task
    client = await get_temporal_client()
    s = get_settings()
    worker = Worker(
        client,
        task_queue=s.temporal_task_queue,
        workflows=[OrchestratorWorkflow],
        activities=[
            run_agent_step,
            persist_event,
            persist_message,
            update_run_status,
            send_telegram_message,
            load_workflow_graph,
            load_agent_brief,
        ],
    )
    _worker_task = asyncio.create_task(worker.run(), name="temporal-worker")
    return _worker_task


async def stop_worker() -> None:
    global _worker_task
    if _worker_task and not _worker_task.done():
        _worker_task.cancel()
        try:
            await _worker_task
        except asyncio.CancelledError:
            pass
    _worker_task = None
