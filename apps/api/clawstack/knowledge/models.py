import enum
import uuid
from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column

from clawstack.database.base import Base, IdMixin, TimestampMixin
from clawstack.database.types import str_enum


class ChunkingStrategy(enum.StrEnum):
    FIXED = "fixed"
    """Windows of a fixed size, broken at whitespace."""
    RECURSIVE = "recursive"
    """Split at paragraphs, then lines, sentences and words to fit the size."""
    MARKDOWN = "markdown"
    """Split at Markdown headings first, recording the heading path."""


class RetrievalMode(enum.StrEnum):
    VECTOR = "vector"
    HYBRID = "hybrid"
    """Vector and full-text rankings fused with Reciprocal Rank Fusion."""


class DocumentStatus(enum.StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class Collection(IdMixin, TimestampMixin, Base):
    """A searchable set of documents owned by one user, embedded with one model."""

    __tablename__ = "collections"

    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    embedding_provider_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("providers.id", ondelete="SET NULL")
    )
    embedding_model: Mapped[str] = mapped_column(String(200))
    embedding_dimensions: Mapped[int | None] = mapped_column(Integer)
    """Set by the first embedding; every chunk in the collection has this size."""
    chunking: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    retrieval_mode: Mapped[RetrievalMode] = mapped_column(
        str_enum(RetrievalMode, "retrieval_mode"), default=RetrievalMode.HYBRID
    )


class Document(IdMixin, TimestampMixin, Base):
    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("collection_id", "sha256"),)

    collection_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("collections.id", ondelete="CASCADE"), index=True
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(120))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    source_url: Mapped[str | None] = mapped_column(String(2000))
    title: Mapped[str] = mapped_column(String(300), default="")
    status: Mapped[DocumentStatus] = mapped_column(
        str_enum(DocumentStatus, "document_status"), default=DocumentStatus.PENDING
    )
    error: Mapped[str | None] = mapped_column(Text)
    text: Mapped[str | None] = mapped_column(Text)
    """Normalized extracted text; chunk offsets point into it."""
    properties: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    """Extraction details such as page offsets for PDFs."""
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    processing_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DocumentBlob(Base):
    """The uploaded bytes, kept so documents can be reprocessed."""

    __tablename__ = "document_blobs"

    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )
    data: Mapped[bytes] = mapped_column(LargeBinary)


class Chunk(IdMixin, Base):
    __tablename__ = "chunks"
    __table_args__ = (Index("ix_chunks_search", "search_vector", postgresql_using="gin"),)

    collection_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("collections.id", ondelete="CASCADE"), index=True
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    seq: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    char_start: Mapped[int] = mapped_column(Integer)
    char_end: Mapped[int] = mapped_column(Integer)
    location: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    """Where the chunk came from: ``page`` for PDFs, ``heading`` for structured text."""
    # Dimensionless so collections can use different embedding models. Search is an
    # exact scan within the collections being queried; see docs/ARCHITECTURE.md.
    embedding: Mapped[list[float]] = mapped_column(Vector())
    search_vector: Mapped[str] = mapped_column(
        TSVECTOR, Computed("to_tsvector('simple', text)", persisted=True)
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
