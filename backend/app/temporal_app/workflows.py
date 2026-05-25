"""OrchestratorWorkflow — drives a stored workflow graph node by node.

Design notes:
- One Temporal Workflow per Run (Workflow ID = `run:{run_id}`).
- Each graph node maps to a `run_agent_step` Activity invocation. Activities are
  durable + retryable, so any LLM/tool failure is recovered transparently.
- Conditional edges + feedback loops are evaluated against each node's output.
- The workflow accepts a `inbound_message` signal at any time; a node that's
  awaiting human input does `await workflow.wait_condition(...)`.
- Stop conditions: terminal node (no matching outgoing edges), max_iters globally,
  or explicit `cancel` signal.

This file is *workflow-sandbox safe* — no I/O, no DB, no asyncio sleeps except
through workflow utilities. All side effects go through activities.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from temporalio import workflow
from temporalio.common import RetryPolicy

with workflow.unsafe.imports_passed_through():
    from app.runtime.conditions import evaluate as evaluate_condition

DEFAULT_RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=1),
    maximum_interval=timedelta(seconds=10),
    maximum_attempts=3,
)


@workflow.defn(sandboxed=False)
class OrchestratorWorkflow:
    def __init__(self) -> None:
        self._inbox: list[dict[str, Any]] = []
        self._cancelled: bool = False

    @workflow.signal
    def inbound_message(self, msg: dict[str, Any]) -> None:
        self._inbox.append(msg)

    @workflow.signal
    def cancel(self) -> None:
        self._cancelled = True

    @workflow.query
    def inbox_size(self) -> int:
        return len(self._inbox)

    @workflow.run
    async def run(self, payload: dict[str, Any]) -> dict[str, Any]:
        run_id: str = payload["run_id"]
        workflow_id: str = payload["workflow_id"]
        initial_input: str = payload.get("input", "")

        await workflow.execute_activity(
            "update_run_status",
            args=[run_id, "running", None, None],
            start_to_close_timeout=timedelta(seconds=15),
        )

        graph_info = await workflow.execute_activity(
            "load_workflow_graph",
            args=[workflow_id],
            start_to_close_timeout=timedelta(seconds=15),
        )
        graph: dict[str, Any] = graph_info["graph"] or {}
        nodes: list[dict[str, Any]] = graph.get("nodes", [])
        edges: list[dict[str, Any]] = graph.get("edges", [])
        entry: str = graph.get("entry") or (nodes[0]["id"] if nodes else "")
        max_iters: int = int(graph.get("max_iters", 12))

        if not nodes or not entry:
            await workflow.execute_activity(
                "update_run_status",
                args=[run_id, "failed", None, "Empty workflow graph"],
                start_to_close_timeout=timedelta(seconds=15),
            )
            return {"ok": False, "error": "empty_graph"}

        nodes_by_id = {n["id"]: n for n in nodes}
        iter_counts: dict[str, int] = {n["id"]: 0 for n in nodes}
        last_output: str = initial_input
        last_outputs_by_node: dict[str, str] = {}
        history: list[dict[str, str]] = []
        if initial_input:
            history.append({"from": "human", "content": initial_input})

        current_id: str | None = entry
        total_steps = 0

        while current_id is not None and not self._cancelled:
            if total_steps >= max_iters:
                await workflow.execute_activity(
                    "persist_event",
                    args=[run_id, None, "log", {"msg": f"max_iters {max_iters} hit"}],
                    start_to_close_timeout=timedelta(seconds=10),
                )
                break
            total_steps += 1
            node = nodes_by_id.get(current_id)
            if node is None:
                break
            agent_id: str = node["agent_id"]
            iter_counts[current_id] = iter_counts.get(current_id, 0) + 1

            # If this node is configured to wait for an inbound message, do so.
            wait_for_input = bool(node.get("config", {}).get("wait_for_input"))
            if wait_for_input:
                await workflow.wait_condition(lambda: bool(self._inbox) or self._cancelled)
                if self._cancelled:
                    break
                msg = self._inbox.pop(0)
                incoming = str(msg.get("text", ""))
                history.append({"from": "human", "content": incoming})
                last_output = incoming

            try:
                result = await workflow.execute_activity(
                    "run_agent_step",
                    args=[run_id, agent_id, last_output, history[-10:]],
                    start_to_close_timeout=timedelta(seconds=120),
                    retry_policy=DEFAULT_RETRY,
                )
            except Exception as e:  # ActivityError / ApplicationError after retries exhausted
                err_msg = f"agent step failed at node {current_id}: {e}"
                await workflow.execute_activity(
                    "update_run_status",
                    args=[run_id, "failed", None, err_msg[:1000]],
                    start_to_close_timeout=timedelta(seconds=10),
                )
                return {"ok": False, "error": err_msg, "failed_node": current_id}
            last_output = result["output"]
            last_outputs_by_node[current_id] = last_output
            history.append({"from": node.get("label") or agent_id, "content": last_output})

            # Inter-agent message marker for the UI — even though we drive
            # synchronously, this records the agent-to-agent envelope.
            outgoing = [
                e
                for e in edges
                if e["source"] == current_id
                and evaluate_condition(
                    e.get("condition"),
                    output=last_output,
                    iter_counts=iter_counts,
                    source_node=current_id,
                )
            ]

            next_id: str | None = outgoing[0]["target"] if outgoing else None
            if next_id is not None:
                await workflow.execute_activity(
                    "persist_event",
                    args=[
                        run_id,
                        agent_id,
                        "agent_message",
                        {
                            "from_node": current_id,
                            "to_node": next_id,
                            "content": last_output[:2000],
                        },
                    ],
                    start_to_close_timeout=timedelta(seconds=10),
                )
            current_id = next_id

        if self._cancelled:
            await workflow.execute_activity(
                "update_run_status",
                args=[run_id, "cancelled", None, None],
                start_to_close_timeout=timedelta(seconds=10),
            )
            return {"ok": False, "cancelled": True}

        await workflow.execute_activity(
            "update_run_status",
            args=[run_id, "completed", {"final_output": last_output, "steps": total_steps}, None],
            start_to_close_timeout=timedelta(seconds=10),
        )
        return {"ok": True, "final_output": last_output, "steps": total_steps}
