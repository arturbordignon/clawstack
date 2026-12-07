"""Response models. Unknown fields are ignored so newer servers stay compatible."""

import dataclasses
from dataclasses import dataclass, field
from typing import Any, Self


class _Model:
    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        names = {f.name for f in dataclasses.fields(cls)}  # type: ignore[arg-type]
        return cls(**{k: v for k, v in data.items() if k in names})


TERMINAL_STATUSES = frozenset({"succeeded", "failed", "cancelled", "timed_out"})


@dataclass(frozen=True)
class Provider(_Model):
    id: str
    name: str
    kind: str
    base_url: str
    enabled: bool
    has_api_key: bool = False
    managed_by_config: bool = False
    last_check_ok: bool | None = None
    last_error: str | None = None


@dataclass(frozen=True)
class Agent(_Model):
    id: str
    name: str
    provider_id: str | None
    model: str
    status: str
    description: str = ""
    instructions: str = ""
    personality: str = ""
    goals: list[str] = field(default_factory=list)
    tools: list[dict[str, Any]] = field(default_factory=list)
    model_params: dict[str, Any] = field(default_factory=dict)
    memory: dict[str, Any] = field(default_factory=dict)
    limits: dict[str, Any] = field(default_factory=dict)
    response_schema: dict[str, Any] | None = None
    avatar: str = ""
    created_at: str = ""
    updated_at: str = ""


@dataclass(frozen=True)
class Execution(_Model):
    id: str
    agent_id: str | None
    conversation_id: str
    status: str
    input: str
    output: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    provider_name: str = ""
    model: str = ""
    iterations: int = 0
    tool_call_count: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_estimate_usd: str | None = None
    active_ms: int = 0
    trigger: dict[str, Any] = field(default_factory=dict)
    queued_at: str = ""
    started_at: str | None = None
    finished_at: str | None = None
    citations: dict[str, Any] | None = None
    """Verified ``sources`` and ``unverified`` refs; only set by ``executions.get``."""

    @property
    def is_terminal(self) -> bool:
        return self.status in TERMINAL_STATUSES


@dataclass(frozen=True)
class TraceEvent(_Model):
    seq: int
    type: str
    payload: dict[str, Any]
    created_at: str


@dataclass(frozen=True)
class StreamEvent:
    """One Server-Sent Event. ``seq`` is set for persisted trace events and
    ``None`` for ephemeral ``delta`` events and the final ``end`` event."""

    type: str
    data: dict[str, Any]
    seq: int | None = None


@dataclass(frozen=True)
class Approval(_Model):
    id: str
    execution_id: str
    tool_call_id: str
    tool_name: str
    arguments: dict[str, Any]
    status: str
    note: str | None = None
    decided_at: str | None = None
    created_at: str = ""


@dataclass(frozen=True)
class Conversation(_Model):
    id: str
    agent_id: str
    title: str
    created_at: str = ""
    updated_at: str = ""


@dataclass(frozen=True)
class Message(_Model):
    id: str
    seq: int
    role: str
    content: str
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    tool_call_id: str | None = None
    tool_name: str | None = None
    is_error: bool = False
    execution_id: str | None = None
    created_at: str = ""


@dataclass(frozen=True)
class Memory(_Model):
    id: str
    kind: str
    content: str
    agent_id: str | None = None
    source: dict[str, Any] = field(default_factory=dict)
    expires_at: str | None = None
    created_at: str = ""
    updated_at: str = ""


@dataclass(frozen=True)
class Collection(_Model):
    id: str
    name: str
    embedding_provider_id: str | None
    embedding_model: str
    description: str = ""
    embedding_dimensions: int | None = None
    chunking: dict[str, Any] = field(default_factory=dict)
    retrieval_mode: str = "hybrid"
    document_count: int = 0
    chunk_count: int = 0
    created_at: str = ""
    updated_at: str = ""


DOCUMENT_DONE = frozenset({"ready", "failed"})


@dataclass(frozen=True)
class KnowledgeDocument(_Model):
    id: str
    collection_id: str
    filename: str
    status: str
    content_type: str = ""
    size_bytes: int = 0
    source_url: str | None = None
    title: str = ""
    error: str | None = None
    chunk_count: int = 0
    created_at: str = ""
    processed_at: str | None = None

    @property
    def is_done(self) -> bool:
        return self.status in DOCUMENT_DONE


@dataclass(frozen=True)
class SearchHit(_Model):
    ref: str
    chunk_id: str
    document_id: str
    collection_id: str
    document_title: str
    filename: str
    text: str
    score: float
    location: dict[str, Any] = field(default_factory=dict)
    source_url: str | None = None
    distance: float | None = None


@dataclass(frozen=True)
class Schedule(_Model):
    id: str
    agent_id: str
    name: str
    input: str
    kind: str
    enabled: bool
    run_at: str | None = None
    interval_seconds: int | None = None
    cron: str | None = None
    timezone: str = "UTC"
    conversation_mode: str = "new"
    conversation_id: str | None = None
    next_run_at: str | None = None
    last_run_at: str | None = None
    last_execution_id: str | None = None
    last_error: str | None = None
    run_count: int = 0
    consecutive_failures: int = 0
    webhook_path: str | None = None
    """Only set when a webhook schedule is created."""
