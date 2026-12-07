import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

from clawstack.executions.models import ApprovalStatus, ExecutionStatus


class RunRequest(BaseModel):
    input: Annotated[str, Field(min_length=1, max_length=100_000)]
    conversation_id: uuid.UUID | None = None
    """Continue an existing conversation. Omit to start a new one."""


class MessageRequest(BaseModel):
    content: Annotated[str, Field(min_length=1, max_length=100_000)]


class ExecutionOut(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_schema_serialization_defaults_required=True
    )

    id: uuid.UUID
    agent_id: uuid.UUID | None
    conversation_id: uuid.UUID
    status: ExecutionStatus
    input: str
    output: str | None
    error_code: str | None
    error_message: str | None
    provider_name: str
    model: str
    iterations: int
    tool_call_count: int
    input_tokens: int
    output_tokens: int
    cost_estimate_usd: Decimal | None
    """Estimate from admin-entered prices; ``None`` when no price is configured."""
    active_ms: int
    trigger: dict[str, Any]
    """What started the run, for example ``{"type": "schedule", "schedule_id": "..."}``."""
    queued_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class ExecutionDetail(ExecutionOut):
    agent_snapshot: dict[str, Any]
    citations: dict[str, Any] | None
    """``sources`` cited in the output that retrieval returned, and ``unverified``
    refs that it did not. Null when the run neither searched nor cited."""


class EventOut(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_schema_serialization_defaults_required=True
    )

    seq: int
    type: str
    payload: dict[str, Any]
    created_at: datetime


class ApprovalOut(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_schema_serialization_defaults_required=True
    )

    id: uuid.UUID
    execution_id: uuid.UUID
    tool_call_id: str
    tool_name: str
    arguments: dict[str, Any]
    status: ApprovalStatus
    decided_at: datetime | None
    note: str | None
    created_at: datetime


class ApprovalDecision(BaseModel):
    approve: bool
    note: Annotated[str | None, Field(max_length=2000)] = None


class ConversationOut(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_schema_serialization_defaults_required=True
    )

    id: uuid.UUID
    agent_id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime


class ConversationCreate(BaseModel):
    agent_id: uuid.UUID
    title: Annotated[str, Field(max_length=200)] = ""


class MessageOut(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_schema_serialization_defaults_required=True
    )

    id: uuid.UUID
    seq: int
    role: str
    content: str
    tool_calls: list[dict[str, Any]]
    tool_call_id: str | None
    tool_name: str | None
    is_error: bool
    execution_id: uuid.UUID | None
    created_at: datetime


class UsageBucket(BaseModel):
    key: str
    executions: int
    input_tokens: int
    output_tokens: int
    cost_estimate_usd: Decimal | None
    priced_executions: int
    """Executions that had a configured price and contribute to the cost estimate."""


class UsageReport(BaseModel):
    days: int
    by_day: list[UsageBucket]
    by_agent: list[UsageBucket]
    by_model: list[UsageBucket]
