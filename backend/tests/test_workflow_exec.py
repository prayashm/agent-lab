"""Workflow execution via Temporal — critical path #2.

We run the real OrchestratorWorkflow in a Temporal time-skipping test env, but
stub the `run_agent_step` activity so we don't hit a real LLM. This proves:
- graph traversal (linear, branching)
- conditional edges fire correctly
- feedback loops iterate and exit on counter
- run lifecycle (status transitions, events persisted)
- inbound_message signal delivers to a wait_for_input node
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy import select
from temporalio import activity
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from app.db.models import Agent as AgentModel
from app.db.models import Event, Run, Workflow
from app.db.session import session_scope
from app.temporal_app.activities import (
    persist_event,
    persist_message,
    update_run_status,
)
from app.temporal_app.workflows import OrchestratorWorkflow

pytestmark = pytest.mark.asyncio


# -- Stub activities (replace the LLM-bound ones) --

STUB_OUTPUTS: dict[str, list[str]] = {}


@activity.defn(name="run_agent_step")
async def stub_run_agent_step(
    run_id: str, agent_id: str, prompt: str, history_messages=None
) -> dict[str, Any]:
    queue = STUB_OUTPUTS.get(agent_id, [])
    output = queue.pop(0) if queue else f"echo:{prompt[:50]}"
    await persist_event(run_id, agent_id, "agent_start", {"input": prompt[:200]})
    await persist_event(
        run_id,
        agent_id,
        "agent_finish",
        {
            "output": output,
            "tool_calls": [],
            "prompt_tokens": 10,
            "completion_tokens": 5,
            "total_tokens": 15,
            "cost_usd": 0.0001,
        },
    )
    return {
        "output": output,
        "tool_calls": [],
        "tokens": {"prompt": 10, "completion": 5, "total": 15},
        "cost_usd": 0.0001,
    }


@activity.defn(name="load_workflow_graph")
async def stub_load_workflow_graph(workflow_id: str) -> dict[str, Any]:
    async with session_scope() as s:
        wf = (await s.execute(select(Workflow).where(Workflow.id == workflow_id))).scalar_one()
        return {"id": wf.id, "name": wf.name, "graph": wf.graph}


@activity.defn(name="send_telegram_message")
async def stub_send_telegram(chat_id: str, text: str) -> dict:
    return {"ok": True, "message_id": 1}


@activity.defn(name="load_agent_brief")
async def stub_load_agent_brief(agent_id: str) -> dict:
    return {"id": agent_id, "name": "stub", "tools": []}


@pytest_asyncio.fixture
async def temporal_env():
    env = await WorkflowEnvironment.start_time_skipping()
    try:
        yield env
    finally:
        await env.shutdown()


async def _start_worker(env: WorkflowEnvironment) -> Worker:
    worker = Worker(
        env.client,
        task_queue="test-tq",
        workflows=[OrchestratorWorkflow],
        activities=[
            stub_run_agent_step,
            persist_event,
            persist_message,
            update_run_status,
            stub_send_telegram,
            stub_load_workflow_graph,
            stub_load_agent_brief,
        ],
    )
    return worker


async def _make_run(workflow_id: str) -> str:
    run_id = str(uuid.uuid4())
    async with session_scope() as s:
        s.add(
            Run(
                id=run_id,
                workflow_id=workflow_id,
                status="pending",
                input={},
                temporal_workflow_id=f"run:{run_id}",
            )
        )
    return run_id


async def _make_agent(name: str) -> str:
    aid = str(uuid.uuid4())
    async with session_scope() as s:
        s.add(AgentModel(id=aid, name=name))
    return aid


async def _make_workflow(graph: dict) -> str:
    wid = str(uuid.uuid4())
    async with session_scope() as s:
        s.add(Workflow(id=wid, name=f"wf-{wid[:8]}", graph=graph))
    return wid


# ---------- Tests ----------


async def test_linear_a_to_b(temporal_env: WorkflowEnvironment, patch_session):
    a = await _make_agent("A")
    b = await _make_agent("B")
    STUB_OUTPUTS[a] = ["from-A"]
    STUB_OUTPUTS[b] = ["from-B"]
    wid = await _make_workflow(
        {
            "entry": "n_a",
            "max_iters": 5,
            "nodes": [
                {"id": "n_a", "agent_id": a, "label": "A"},
                {"id": "n_b", "agent_id": b, "label": "B"},
            ],
            "edges": [
                {"id": "e1", "source": "n_a", "target": "n_b", "condition": {"type": "always"}}
            ],
        }
    )
    run_id = await _make_run(wid)

    worker = await _start_worker(temporal_env)
    async with worker:
        handle = await temporal_env.client.start_workflow(
            OrchestratorWorkflow.run,
            {"run_id": run_id, "workflow_id": wid, "input": "hi"},
            id=f"run:{run_id}",
            task_queue="test-tq",
        )
        result = await handle.result()
    assert result["ok"] is True
    assert result["final_output"] == "from-B"
    async with session_scope() as s:
        run = (await s.execute(select(Run).where(Run.id == run_id))).scalar_one()
        assert run.status == "completed"
        # Events should include agent_start / agent_finish for both agents,
        # plus at least one inter-agent agent_message envelope.
        events = (await s.execute(select(Event).where(Event.run_id == run_id))).scalars().all()
        kinds = [e.kind for e in events]
        assert kinds.count("agent_start") == 2
        assert kinds.count("agent_finish") == 2
        assert "agent_message" in kinds


async def test_conditional_branch(temporal_env, patch_session):
    triage = await _make_agent("Triage")
    faq = await _make_agent("FAQ")
    esc = await _make_agent("Esc")
    STUB_OUTPUTS[triage] = ["FAQ"]  # triggers branch to FAQ
    STUB_OUTPUTS[faq] = ["here is the FAQ answer"]
    STUB_OUTPUTS[esc] = ["should not run"]

    wid = await _make_workflow(
        {
            "entry": "n_t",
            "max_iters": 5,
            "nodes": [
                {"id": "n_t", "agent_id": triage},
                {"id": "n_faq", "agent_id": faq},
                {"id": "n_esc", "agent_id": esc},
            ],
            "edges": [
                {
                    "id": "e1",
                    "source": "n_t",
                    "target": "n_faq",
                    "condition": {"type": "contains", "value": "FAQ"},
                },
                {
                    "id": "e2",
                    "source": "n_t",
                    "target": "n_esc",
                    "condition": {"type": "contains", "value": "ESCALATE"},
                },
            ],
        }
    )
    run_id = await _make_run(wid)

    async with await _start_worker(temporal_env):
        h = await temporal_env.client.start_workflow(
            OrchestratorWorkflow.run,
            {"run_id": run_id, "workflow_id": wid, "input": "I have a question."},
            id=f"run:{run_id}",
            task_queue="test-tq",
        )
        result = await h.result()
    assert result["final_output"] == "here is the FAQ answer"


async def test_feedback_loop_then_exit(temporal_env, patch_session):
    writer = await _make_agent("Writer")
    critic = await _make_agent("Critic")
    pub = await _make_agent("Publisher")
    STUB_OUTPUTS[writer] = ["draft v1", "draft v2", "draft v3"]
    # First two critiques say REVISE, third APPROVED — but our edge uses iter_lt(2)
    # to cap revisions. Loop should fire twice then exit to publisher.
    STUB_OUTPUTS[critic] = ["REVISE: be more concise", "REVISE: tighter", "APPROVED"]
    STUB_OUTPUTS[pub] = ["published"]

    wid = await _make_workflow(
        {
            "entry": "n_w",
            "max_iters": 12,
            "nodes": [
                {"id": "n_w", "agent_id": writer},
                {"id": "n_c", "agent_id": critic},
                {"id": "n_p", "agent_id": pub},
            ],
            "edges": [
                {"id": "e1", "source": "n_w", "target": "n_c", "condition": {"type": "always"}},
                {
                    "id": "e2",
                    "source": "n_c",
                    "target": "n_p",
                    "condition": {"type": "contains", "value": "APPROVED"},
                },
                {
                    "id": "e3",
                    "source": "n_c",
                    "target": "n_w",
                    "condition": {"type": "contains", "value": "REVISE"},
                },
            ],
        }
    )
    run_id = await _make_run(wid)

    async with await _start_worker(temporal_env):
        h = await temporal_env.client.start_workflow(
            OrchestratorWorkflow.run,
            {"run_id": run_id, "workflow_id": wid, "input": "write me a brief"},
            id=f"run:{run_id}",
            task_queue="test-tq",
        )
        result = await h.result()
    # The critic on its third turn says APPROVED → goes to publisher
    assert result["final_output"] == "published"


async def test_inbound_signal_unblocks_wait_node(temporal_env, patch_session):
    waiter = await _make_agent("Waiter")
    STUB_OUTPUTS[waiter] = ["got: pong"]
    wid = await _make_workflow(
        {
            "entry": "n_w",
            "max_iters": 4,
            "nodes": [{"id": "n_w", "agent_id": waiter, "config": {"wait_for_input": True}}],
            "edges": [],
        }
    )
    run_id = await _make_run(wid)
    async with await _start_worker(temporal_env):
        h = await temporal_env.client.start_workflow(
            OrchestratorWorkflow.run,
            {"run_id": run_id, "workflow_id": wid, "input": ""},
            id=f"run:{run_id}",
            task_queue="test-tq",
        )
        # send the inbound signal
        await h.signal(OrchestratorWorkflow.inbound_message, {"text": "pong"})
        result = await h.result()
    assert result["ok"] is True
    assert result["final_output"] == "got: pong"


async def test_cancel_run(temporal_env, patch_session):
    a = await _make_agent("A")
    STUB_OUTPUTS[a] = ["x"]
    wid = await _make_workflow(
        {
            "entry": "n",
            "max_iters": 2,
            "nodes": [{"id": "n", "agent_id": a, "config": {"wait_for_input": True}}],
            "edges": [],
        }
    )
    run_id = await _make_run(wid)
    async with await _start_worker(temporal_env):
        h = await temporal_env.client.start_workflow(
            OrchestratorWorkflow.run,
            {"run_id": run_id, "workflow_id": wid, "input": ""},
            id=f"run:{run_id}",
            task_queue="test-tq",
        )
        await h.signal(OrchestratorWorkflow.cancel)
        result = await h.result()
    assert result.get("cancelled") is True
    async with session_scope() as s:
        run = (await s.execute(select(Run).where(Run.id == run_id))).scalar_one()
        assert run.status == "cancelled"
