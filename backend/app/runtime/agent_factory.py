"""Build a Pydantic AI Agent from a stored AgentModel row.

Tools are bound late so they capture the current run_id + agent_id. The
factory returns an Agent that, on `.run(...)`, produces:
  - a string output (validated against guardrails),
  - tool-call traces (captured via Pydantic AI's message history),
  - token usage we record into Postgres.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pydantic_ai import Agent, RunContext
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openrouter import OpenRouterProvider

from app.config import get_settings
from app.db.models import Agent as AgentModel
from app.runtime import tools as tool_impls
from app.runtime.guardrails import (
    GuardrailViolation,
    render_rules_for_prompt,
    validate_output,
)

settings = get_settings()


@dataclass
class AgentDeps:
    """Carried into every tool call so tools know which run/agent invoked them."""

    run_id: str
    agent_id: str
    agent_name: str
    chat_id: str | None = None  # Telegram chat_id of the run's initiator, if any


# Models are expensive to construct repeatedly; memoize per (model_string).
_model_cache: dict[str, OpenAIChatModel] = {}


def _strip_openrouter_prefix(model: str) -> str:
    """LiteLLM convention prefixes provider via slash (e.g. `openrouter/x/y`).
    OpenRouter's API itself takes the slug after the prefix.
    """
    return model.split("openrouter/", 1)[1] if model.startswith("openrouter/") else model


def get_model(model_string: str) -> OpenAIChatModel:
    """Build (or reuse) a Pydantic AI model bound to the current OpenRouter key.

    We re-read settings each call so changes from the Settings page take effect
    without a process restart. The cache key includes a fingerprint of the key
    so rotating the API key picks up a fresh model instance.
    """
    from app.config import get_settings as _gs

    api_key = _gs().openrouter_api_key or "missing-openrouter-api-key"
    cache_key = f"{model_string}::{api_key[:10]}"
    if cache_key in _model_cache:
        return _model_cache[cache_key]
    provider = OpenRouterProvider(api_key=api_key)
    model = OpenAIChatModel(
        model_name=_strip_openrouter_prefix(model_string),
        provider=provider,
    )
    _model_cache[cache_key] = model
    return model


# Tool names → binding factories. Each factory takes AgentDeps-aware context
# and registers the right callable shape on the agent.


def _build_instructions(row: AgentModel) -> str:
    pieces: list[str] = []
    if row.role:
        pieces.append(f"You are {row.name}. Role: {row.role}.")
    else:
        pieces.append(f"You are {row.name}.")
    if row.system_prompt:
        pieces.append(row.system_prompt)
    if row.interaction_rules:
        pieces.append(f"Interaction rules:\n{row.interaction_rules}")
    rules_text = render_rules_for_prompt(row.guardrails)
    if rules_text:
        pieces.append(rules_text)
    return "\n\n".join(pieces)


def build_agent(row: AgentModel) -> Agent[AgentDeps, str]:
    """Materialize a Pydantic AI Agent from an AgentModel row.

    The returned agent expects `deps=AgentDeps(...)` on `.run(...)`.
    """
    agent: Agent[AgentDeps, str] = Agent(
        model=get_model(row.model),
        deps_type=AgentDeps,
        output_type=str,
        instructions=_build_instructions(row),
        retries=2,
    )

    allow = set(row.tools or [])

    if "web_search" in allow:

        @agent.tool
        async def web_search(  # noqa: D401
            ctx: RunContext[AgentDeps], query: str, max_results: int = 5
        ) -> list[dict[str, str]]:
            """Search the web (DuckDuckGo). Returns title/url/snippet."""
            return await tool_impls.web_search(query, max_results=max_results)

    if "send_telegram" in allow:

        @agent.tool
        async def send_telegram(ctx: RunContext[AgentDeps], text: str) -> dict[str, Any]:
            """Send a Telegram message back to the user who started this run."""
            cid = ctx.deps.chat_id
            if not cid:
                return {"ok": False, "error": "no_chat_id", "message_id": None}
            return await tool_impls.send_telegram(cid, text)

    if "broadcast_ops" in allow:

        @agent.tool
        async def broadcast_ops(ctx: RunContext[AgentDeps], text: str) -> dict[str, Any]:
            """Broadcast an alert to every on-call Ops Staff member over Telegram."""
            return await tool_impls.broadcast_ops(text, run_id=ctx.deps.run_id)

    if "workspace_read" in allow:

        @agent.tool
        async def workspace_read(ctx: RunContext[AgentDeps], path: str) -> dict[str, Any]:
            """Read a file from the run's workspace."""
            return await tool_impls.workspace_read(ctx.deps.run_id, path)

    if "workspace_write" in allow:

        @agent.tool
        async def workspace_write(
            ctx: RunContext[AgentDeps], path: str, content: str
        ) -> dict[str, Any]:
            """Write a file to the run's workspace."""
            return await tool_impls.workspace_write(ctx.deps.run_id, path, content)

    if "memory_read" in allow:

        @agent.tool
        async def memory_read(ctx: RunContext[AgentDeps], key: str | None = None) -> dict[str, Any]:
            """Read your long-term notes. Omit `key` to list all."""
            return await tool_impls.memory_read(ctx.deps.agent_id, key)

    if "memory_write" in allow:

        @agent.tool
        async def memory_write(ctx: RunContext[AgentDeps], key: str, value: str) -> dict[str, Any]:
            """Save a long-term note."""
            return await tool_impls.memory_write(ctx.deps.agent_id, key, value)

    if "handoff_to_agent" in allow:

        @agent.tool
        async def handoff_to_agent(
            ctx: RunContext[AgentDeps], agent_name: str, message: str
        ) -> dict[str, Any]:
            """Ask the orchestrator to deliver `message` to `agent_name`.

            Note: in graph-driven workflows, edges express the canonical handoffs.
            This tool exists for free-form agent loops where edges aren't defined.
            """
            target_id = await tool_impls.lookup_agent_by_name(agent_name)
            return {"ok": target_id is not None, "target_agent_id": target_id, "message": message}

    if "lookup_merchant" in allow:

        @agent.tool
        async def lookup_merchant(
            ctx: RunContext[AgentDeps], merchant_id_or_name: str
        ) -> dict[str, Any]:
            """Look up a mock merchant by id or name."""
            return await tool_impls.lookup_merchant(merchant_id_or_name)

    if "search_transactions" in allow:

        @agent.tool
        async def search_transactions(
            ctx: RunContext[AgentDeps],
            merchant_id: str,
            country: str | None = None,
            payment_method: str | None = None,
            status: str | None = None,
            limit: int = 10,
        ) -> dict[str, Any]:
            """Search deterministic mock transactions for a merchant."""
            return await tool_impls.search_transactions(
                merchant_id,
                country=country,
                payment_method=payment_method,
                status=status,
                limit=limit,
            )

    if "provider_status" in allow:

        @agent.tool
        async def provider_status(
            ctx: RunContext[AgentDeps],
            provider: str | None = None,
            country: str | None = None,
            payment_method: str | None = None,
        ) -> dict[str, Any]:
            """Check deterministic mock PSP/payment-method health."""
            return await tool_impls.provider_status(
                provider=provider,
                country=country,
                payment_method=payment_method,
            )

    # NOC Monitor tools
    if "get_transaction_window" in allow:

        @agent.tool
        async def get_transaction_window(
            ctx: RunContext[AgentDeps], psp: str | None = None, minutes: int = 5
        ) -> dict[str, Any]:
            """Return transaction stats (count, approved, declined, approval_rate) for a PSP."""
            return await tool_impls.get_transaction_window(psp, minutes)

    if "get_psp_health" in allow:

        @agent.tool
        async def get_psp_health(ctx: RunContext[AgentDeps]) -> list[dict[str, Any]]:
            """Return [{psp, approval_rate, status}] for all connected PSPs."""
            return await tool_impls.get_psp_health()

    if "detect_anomaly" in allow:

        @agent.tool
        async def detect_anomaly(
            ctx: RunContext[AgentDeps],
            baseline: float,
            current: float,
            drop_pct: float = 20.0,
        ) -> dict[str, Any]:
            """Return {is_anomaly, severity, drop_pct_actual} for a rate change."""
            return await tool_impls.detect_anomaly(baseline, current, drop_pct)

    if "raise_incident" in allow:

        @agent.tool
        async def raise_incident(
            ctx: RunContext[AgentDeps],
            psp: str,
            metric: str,
            severity: str,
            detail: dict[str, Any],
        ) -> str:
            """Create a payment incident and publish it to the async message bus."""
            return await tool_impls.raise_incident(
                ctx.deps.run_id, ctx.deps.agent_id, psp, metric, severity, detail
            )

    # Comms & Reporting tools
    if "get_incident" in allow:

        @agent.tool
        async def get_incident(ctx: RunContext[AgentDeps], incident_id: str) -> dict[str, Any]:
            """Fetch a payment incident record by ID."""
            return await tool_impls.get_incident(incident_id)

    if "draft_client_update" in allow:

        @agent.tool
        async def draft_client_update(
            ctx: RunContext[AgentDeps], incident: dict[str, Any], audience: str = "ops"
        ) -> str:
            """Draft a status update for ops or executive audience."""
            return await tool_impls.draft_client_update(incident, audience)

    if "write_postmortem" in allow:

        @agent.tool
        async def write_postmortem(
            ctx: RunContext[AgentDeps], incident_id: str, text: str
        ) -> dict[str, Any]:
            """Save a postmortem entry to an incident."""
            return await tool_impls.write_postmortem(incident_id, text)

    if "compile_health_report" in allow:

        @agent.tool
        async def compile_health_report(ctx: RunContext[AgentDeps], period: str = "24h") -> str:
            """Compile a payment operations health report for the given period."""
            return await tool_impls.compile_health_report(period)

    rules = list(row.guardrails or [])
    if rules:

        @agent.output_validator
        async def _validate(ctx: RunContext[AgentDeps], data: str) -> str:
            try:
                validate_output(data, rules)
            except GuardrailViolation as e:
                raise ValueError(str(e)) from e
            return data

    return agent
