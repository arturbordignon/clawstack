import enum
import uuid
from typing import Any

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from clawstack.database.base import Base, IdMixin, TimestampMixin
from clawstack.database.types import str_enum


class AgentStatus(enum.StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class Agent(IdMixin, TimestampMixin, Base):
    """An agent definition. Execution state lives in ``executions``; each run
    stores a snapshot of the definition it used."""

    __tablename__ = "agents"

    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    avatar: Mapped[str] = mapped_column(String(16), default="")
    instructions: Mapped[str] = mapped_column(Text, default="")
    personality: Mapped[str] = mapped_column(Text, default="")
    goals: Mapped[list[str]] = mapped_column(JSONB, default=list)
    provider_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("providers.id", ondelete="SET NULL")
    )
    model: Mapped[str] = mapped_column(String(200))
    model_params: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    response_schema: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    tools: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    memory: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    limits: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    status: Mapped[AgentStatus] = mapped_column(
        str_enum(AgentStatus, "agent_status"), default=AgentStatus.ACTIVE
    )
