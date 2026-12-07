import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

from clawstack.memory.models import MemoryKind

Content = Annotated[str, Field(min_length=1, max_length=10_000)]


class MemoryCreate(BaseModel):
    content: Content
    kind: MemoryKind = MemoryKind.NOTE
    agent_id: uuid.UUID | None = None
    """Restrict the memory to one agent. Omit to share it with all your agents."""
    expires_at: datetime | None = None


class MemoryUpdate(BaseModel):
    content: Content | None = None
    kind: MemoryKind | None = None
    expires_at: datetime | None = None


class MemoryOut(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_schema_serialization_defaults_required=True
    )

    id: uuid.UUID
    agent_id: uuid.UUID | None
    kind: MemoryKind
    content: str
    source: dict[str, Any]
    expires_at: datetime | None
    created_at: datetime
    updated_at: datetime
