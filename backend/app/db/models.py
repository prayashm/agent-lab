from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, TIMESTAMP, ForeignKey, String, Text, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# Postgres requires timezone-aware columns when inserting tz-aware datetimes.
_ts = TIMESTAMP(timezone=True)


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class Agent(Base):
    """An agent definition. The runtime materializes one Pydantic AI Agent
    per row, with tools allowlisted per `tools` field.
    """

    __tablename__ = "agents"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String, unique=True, index=True)
    role: Mapped[str] = mapped_column(String, default="")
    system_prompt: Mapped[str] = mapped_column(Text, default="")
    model: Mapped[str] = mapped_column(String, default="openrouter/moonshotai/kimi-k2.6")
    temperature: Mapped[float] = mapped_column(default=0.3, server_default="0.3")
    # Allowlist of tool names from app.runtime.tool_registry
    tools: Mapped[list[str]] = mapped_column(JSON, default=list)
    # E.g. ["telegram"] — channels this agent listens on
    channels: Mapped[list[str]] = mapped_column(JSON, default=list)
    # {cron|interval, enabled} or null
    schedule: Mapped[str | None] = mapped_column(String, nullable=True)
    memory_enabled: Mapped[bool] = mapped_column(default=True)
    # List of {kind: "max_words"|"forbid_substring"|"regex_must_match"|"max_cost_usd", value: ...}
    guardrails: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    skills: Mapped[list[str]] = mapped_column(JSON, default=list)
    interaction_rules: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(_ts, default=_now, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        _ts, default=_now, onupdate=_now, server_default=func.now()
    )


class Workflow(Base):
    """A workflow graph. Nodes reference agent IDs; edges encode conditions."""

    __tablename__ = "workflows"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String, unique=True, index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    # graph: {"nodes": [{"id","agent_id","label","x","y","config":{}}],
    #         "edges": [{"id","source","target","condition":"...","label":""}],
    #         "entry": "node_id",
    #         "max_iters": 10}
    graph: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    is_template: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(_ts, default=_now, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        _ts, default=_now, onupdate=_now, server_default=func.now()
    )


class Run(Base):
    __tablename__ = "runs"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflows.id"))
    workflow: Mapped[Workflow] = relationship()
    status: Mapped[str] = mapped_column(
        String, default="pending"
    )  # pending|running|completed|failed|cancelled
    input: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    output: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    temporal_workflow_id: Mapped[str | None] = mapped_column(String, nullable=True)
    trigger: Mapped[str] = mapped_column(String, default="manual")  # manual|schedule|telegram
    started_at: Mapped[datetime] = mapped_column(_ts, default=_now, server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(_ts, nullable=True)


class Event(Base):
    """Append-only event log. Powers UI replay + live monitor.

    kind: agent_start | agent_finish | tool_call | tool_result |
          agent_message (inter-agent) | guardrail_failed | error | log
    """

    __tablename__ = "events"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"), index=True)
    agent_id: Mapped[str | None] = mapped_column(String, nullable=True)
    kind: Mapped[str] = mapped_column(String, index=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(_ts, default=_now, server_default=func.now())


class Message(Base):
    """Telegram + inter-agent messages. Persisted for UI chat mirror."""

    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    run_id: Mapped[str | None] = mapped_column(ForeignKey("runs.id"), nullable=True, index=True)
    channel: Mapped[str] = mapped_column(String, index=True)  # telegram | agent
    direction: Mapped[str] = mapped_column(String)  # inbound | outbound
    from_id: Mapped[str | None] = mapped_column(String, nullable=True)  # agent_id or telegram user
    to_id: Mapped[str | None] = mapped_column(String, nullable=True)
    chat_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    content: Mapped[str] = mapped_column(Text)
    extra: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(_ts, default=_now, server_default=func.now())


class TokenUsage(Base):
    __tablename__ = "token_usage"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"), index=True)
    agent_id: Mapped[str] = mapped_column(String, index=True)
    model: Mapped[str] = mapped_column(String)
    prompt_tokens: Mapped[int] = mapped_column(default=0)
    completion_tokens: Mapped[int] = mapped_column(default=0)
    total_tokens: Mapped[int] = mapped_column(default=0)
    cost_usd: Mapped[float] = mapped_column(default=0.0)
    created_at: Mapped[datetime] = mapped_column(_ts, default=_now, server_default=func.now())


class MemoryNote(Base):
    """Per-agent long-term notes."""

    __tablename__ = "memory_notes"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    agent_id: Mapped[str] = mapped_column(String, index=True)
    key: Mapped[str] = mapped_column(String, index=True)
    value: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(_ts, default=_now, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        _ts, default=_now, onupdate=_now, server_default=func.now()
    )


class AppSetting(Base):
    """Persistent key/value store for runtime-configurable settings (BYOK keys, etc.).

    Values here take precedence over env vars and survive redeployments because
    they live in Postgres rather than the ephemeral filesystem.
    """

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String, primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(
        _ts, default=_now, onupdate=_now, server_default=func.now()
    )


class ChannelBinding(Base):
    """Maps an external channel chat (e.g., Telegram chat_id) to a workflow + entry agent.
    Used by the Telegram poller to route inbound messages.
    """

    __tablename__ = "channel_bindings"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    channel: Mapped[str] = mapped_column(String, index=True)
    chat_id: Mapped[str] = mapped_column(String, index=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflows.id"))
    # Optional override: pin the run to a specific agent ID. If null, use workflow entry.
    agent_id: Mapped[str | None] = mapped_column(String, nullable=True)
    active_run_id: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(_ts, default=_now, server_default=func.now())


class OpsStaff(Base):
    """A paired on-call operator reachable over a channel (Telegram).

    Anyone who messages the bot is registered here. Incident broadcasts fan out
    to every row with active=True. Pairing/unpairing is driven by /start and
    /stop commands in the Telegram poller.
    """

    __tablename__ = "ops_staff"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    channel: Mapped[str] = mapped_column(String, index=True, default="telegram")
    chat_id: Mapped[str] = mapped_column(String, index=True)
    display_name: Mapped[str | None] = mapped_column(String, nullable=True)
    username: Mapped[str | None] = mapped_column(String, nullable=True)
    active: Mapped[bool] = mapped_column(default=True)
    paired_at: Mapped[datetime] = mapped_column(_ts, default=_now, server_default=func.now())


class Incident(Base):
    """Payment incident raised by the NOC Monitor agent."""

    __tablename__ = "incidents"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    run_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    psp: Mapped[str] = mapped_column(String, index=True)
    metric: Mapped[str] = mapped_column(String, default="approval_rate")
    severity: Mapped[str] = mapped_column(String, default="medium")  # low|medium|high
    detail: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    postmortem: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(_ts, default=_now, server_default=func.now())


class AgentMessage(Base):
    """Async message bus — agent-to-agent messages persisted for routing and UI visibility."""

    __tablename__ = "agent_messages"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    run_id: Mapped[str | None] = mapped_column(ForeignKey("runs.id"), nullable=True, index=True)
    from_agent: Mapped[str | None] = mapped_column(String, nullable=True)
    to_agent: Mapped[str | None] = mapped_column(String, nullable=True)
    topic: Mapped[str] = mapped_column(String, index=True)  # "incident.raised", "report.requested"
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String, default="pending")  # pending|delivered|consumed
    created_at: Mapped[datetime] = mapped_column(_ts, default=_now, server_default=func.now())
