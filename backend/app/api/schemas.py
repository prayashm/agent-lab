from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, Field


def _ensure_utc(v: datetime | None) -> datetime | None:
    if v is None:
        return v
    if v.tzinfo is None:
        return v.replace(tzinfo=UTC)
    return v.astimezone(UTC)


UTCDatetime = Annotated[datetime, BeforeValidator(_ensure_utc)]


KNOWN_TOOLS = [
    "web_search",
    "send_telegram",
    "broadcast_ops",
    "workspace_read",
    "workspace_write",
    "memory_read",
    "memory_write",
    "handoff_to_agent",
    "lookup_merchant",
    "search_transactions",
    "provider_status",
    # NOC Monitor tools
    "get_transaction_window",
    "get_psp_health",
    "detect_anomaly",
    "raise_incident",
    # Comms & Reporting tools
    "get_incident",
    "draft_client_update",
    "write_postmortem",
    "compile_health_report",
]


class AgentBase(BaseModel):
    name: str
    role: str = ""
    system_prompt: str = ""
    model: str = "openrouter/moonshotai/kimi-k2.6"
    temperature: float = 0.3
    tools: list[str] = Field(default_factory=list)
    channels: list[str] = Field(default_factory=list)
    schedule: str | None = None
    memory_enabled: bool = True
    guardrails: list[dict[str, Any]] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    interaction_rules: str = ""


class AgentCreate(AgentBase):
    pass


class AgentUpdate(BaseModel):
    name: str | None = None
    role: str | None = None
    system_prompt: str | None = None
    model: str | None = None
    temperature: float | None = None
    tools: list[str] | None = None
    channels: list[str] | None = None
    schedule: str | None = None
    memory_enabled: bool | None = None
    guardrails: list[dict[str, Any]] | None = None
    skills: list[str] | None = None
    interaction_rules: str | None = None


class AgentRead(AgentBase):
    id: str
    created_at: UTCDatetime
    updated_at: UTCDatetime

    model_config = {"from_attributes": True}


class WorkflowBase(BaseModel):
    name: str
    description: str = ""
    graph: dict[str, Any] = Field(default_factory=dict)
    is_template: bool = False


class WorkflowCreate(WorkflowBase):
    pass


class WorkflowUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    graph: dict[str, Any] | None = None
    is_template: bool | None = None


class WorkflowRead(WorkflowBase):
    id: str
    created_at: UTCDatetime
    updated_at: UTCDatetime

    model_config = {"from_attributes": True}


class RunStartRequest(BaseModel):
    workflow_id: str
    input: str = ""
    chat_id: str | None = None


class RunRead(BaseModel):
    id: str
    workflow_id: str
    status: str
    input: dict[str, Any]
    output: dict[str, Any] | None
    error: str | None
    trigger: str
    temporal_workflow_id: str | None
    started_at: UTCDatetime
    finished_at: UTCDatetime | None

    model_config = {"from_attributes": True}


class EventRead(BaseModel):
    id: int
    run_id: str
    agent_id: str | None
    kind: str
    payload: dict[str, Any]
    created_at: UTCDatetime

    model_config = {"from_attributes": True}


class MessageRead(BaseModel):
    id: int
    run_id: str | None
    channel: str
    direction: str
    from_id: str | None
    to_id: str | None
    chat_id: str | None
    content: str
    created_at: UTCDatetime

    model_config = {"from_attributes": True}


class TokenUsageRead(BaseModel):
    run_id: str
    agent_id: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    cost_usd: float

    model_config = {"from_attributes": True}


class TokenSummary(BaseModel):
    by_agent: dict[str, TokenUsageRead]
    totals: TokenUsageRead


class ChannelBindingRead(BaseModel):
    id: int
    channel: str
    chat_id: str
    workflow_id: str
    agent_id: str | None
    active_run_id: str | None

    model_config = {"from_attributes": True}


class ChannelBindingCreate(BaseModel):
    channel: str
    chat_id: str
    workflow_id: str
    agent_id: str | None = None


class OpsStaffRead(BaseModel):
    id: int
    channel: str
    chat_id: str
    display_name: str | None
    username: str | None
    active: bool
    paired_at: UTCDatetime

    model_config = {"from_attributes": True}


class SettingsRead(BaseModel):
    openrouter_api_key_set: bool
    telegram_bot_token_set: bool
    default_model: str
    available_tools: list[str] = Field(default_factory=lambda: list(KNOWN_TOOLS))


class SettingsUpdate(BaseModel):
    openrouter_api_key: str | None = None
    telegram_bot_token: str | None = None
    default_model: str | None = None


class InboxItemRead(BaseModel):
    id: str
    kind: str  # "needs_approval" | "has_question" | "broke"
    run_id: str
    workflow_id: str
    workflow_name: str
    agent_id: str | None
    summary: str
    context: str
    created_at: UTCDatetime
    run_status: str


class RunReceiptRead(BaseModel):
    run_id: str
    workflow_id: str
    workflow_name: str
    one_liner: str
    steps_completed: int
    tool_calls: int
    guardrail_triggers: int
    total_tokens: int
    cost_usd: float
    duration_seconds: int | None
    started_at: UTCDatetime


class AgentMessageRead(BaseModel):
    id: str
    run_id: str | None
    from_agent: str | None
    to_agent: str | None
    topic: str
    payload: dict[str, Any]
    status: str
    created_at: UTCDatetime

    model_config = {"from_attributes": True}
