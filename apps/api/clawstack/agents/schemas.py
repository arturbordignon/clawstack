import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from clawstack.agents.models import AgentStatus

Name = Annotated[str, Field(min_length=1, max_length=120)]
LongText = Annotated[str, Field(max_length=20_000)]


class ModelParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    temperature: Annotated[float | None, Field(ge=0, le=2)] = None
    max_output_tokens: Annotated[int | None, Field(ge=1, le=200_000)] = None


class AgentTool(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, Field(min_length=1, max_length=64)]
    require_approval: bool = False
    """Pause the run and ask the owner before each call to this tool."""
    config: dict[str, Any] = Field(default_factory=dict)


class MemorySettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    auto_recall: bool = False
    """Before each run, add memories matching the request to the context."""
    recall_limit: Annotated[int, Field(ge=1, le=20)] = 5


class ExecutionLimits(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_iterations: Annotated[int | None, Field(ge=1)] = None
    """Model calls per run. Defaults to ``agents.default_max_iterations``."""
    timeout_seconds: Annotated[int | None, Field(ge=1)] = None
    """Active run time. Defaults to ``agents.default_timeout_seconds``."""
    max_tool_calls: Annotated[int, Field(ge=0, le=1000)] = 25
    max_total_tokens: Annotated[int | None, Field(ge=100)] = None
    """Token budget across all model calls of one run. ``None`` means no budget."""


class AgentFields(BaseModel):
    description: LongText = ""
    avatar: Annotated[str, Field(max_length=16)] = ""
    instructions: LongText = ""
    personality: LongText = ""
    goals: Annotated[list[Annotated[str, Field(max_length=500)]], Field(max_length=20)] = Field(
        default_factory=list
    )
    model_params: ModelParams = Field(default_factory=ModelParams)
    response_schema: dict[str, Any] | None = None
    tools: Annotated[list[AgentTool], Field(max_length=50)] = Field(default_factory=list)
    memory: MemorySettings = Field(default_factory=MemorySettings)
    limits: ExecutionLimits = Field(default_factory=ExecutionLimits)

    @field_validator("tools")
    @classmethod
    def _unique_tools(cls, tools: list[AgentTool]) -> list[AgentTool]:
        names = [t.name for t in tools]
        if len(names) != len(set(names)):
            raise ValueError("each tool may appear only once")
        return tools


class AgentCreate(AgentFields):
    name: Name
    provider_id: uuid.UUID
    model: Annotated[str, Field(min_length=1, max_length=200)]


class AgentUpdate(BaseModel):
    name: Name | None = None
    description: LongText | None = None
    avatar: Annotated[str | None, Field(max_length=16)] = None
    instructions: LongText | None = None
    personality: LongText | None = None
    goals: Annotated[list[Annotated[str, Field(max_length=500)]] | None, Field(max_length=20)] = (
        None
    )
    provider_id: uuid.UUID | None = None
    model: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    model_params: ModelParams | None = None
    response_schema: dict[str, Any] | None = None
    tools: Annotated[list[AgentTool] | None, Field(max_length=50)] = None
    memory: MemorySettings | None = None
    limits: ExecutionLimits | None = None
    status: AgentStatus | None = None


class AgentOut(AgentFields):
    model_config = ConfigDict(
        from_attributes=True, json_schema_serialization_defaults_required=True
    )

    id: uuid.UUID
    name: str
    provider_id: uuid.UUID | None
    model: str
    status: AgentStatus
    created_at: datetime
    updated_at: datetime


class AgentTemplate(AgentFields):
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    id: str
    name: str
    summary: str


class FromTemplate(BaseModel):
    template_id: str
    name: Name | None = None
    provider_id: uuid.UUID
    model: Annotated[str, Field(min_length=1, max_length=200)]
