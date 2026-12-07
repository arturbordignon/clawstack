import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Computed, DateTime, ForeignKey, Index, Text
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from clawstack.database.base import Base, IdMixin, TimestampMixin
from clawstack.database.types import str_enum


class MemoryKind(enum.StrEnum):
    FACT = "fact"
    """Semantic memory: something true about the world or the user's domain."""
    PREFERENCE = "preference"
    """How the user wants things done."""
    EPISODE = "episode"
    """Episodic memory: what happened in a past interaction."""
    NOTE = "note"


class Memory(IdMixin, TimestampMixin, Base):
    """Long-term memory owned by one user. ``agent_id`` NULL means every agent of
    that user may read it; otherwise only that agent."""

    __tablename__ = "memories"
    __table_args__ = (Index("ix_memories_search", "search_vector", postgresql_using="gin"),)

    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    agent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[MemoryKind] = mapped_column(str_enum(MemoryKind, "memory_kind"))
    content: Mapped[str] = mapped_column(Text)
    source: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    """Provenance: who or what created this memory, e.g. an execution id."""
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    search_vector: Mapped[str] = mapped_column(
        TSVECTOR, Computed("to_tsvector('simple', content)", persisted=True)
    )
