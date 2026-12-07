import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from clawstack.knowledge.models import ChunkingStrategy, DocumentStatus, RetrievalMode

_OUT = ConfigDict(from_attributes=True, json_schema_serialization_defaults_required=True)


class ChunkingConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    strategy: ChunkingStrategy = ChunkingStrategy.RECURSIVE
    chunk_size: Annotated[int, Field(ge=50, le=8000)] = 1000
    """Maximum characters per chunk."""
    chunk_overlap: Annotated[int, Field(ge=0, le=2000)] = 150

    @model_validator(mode="after")
    def _overlap_smaller_than_size(self) -> "ChunkingConfig":
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("chunk_overlap must be smaller than chunk_size")
        return self


class CollectionCreate(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=120)]
    description: Annotated[str, Field(max_length=2000)] = ""
    embedding_provider_id: uuid.UUID
    embedding_model: Annotated[str, Field(min_length=1, max_length=200)]
    chunking: ChunkingConfig = Field(default_factory=ChunkingConfig)
    retrieval_mode: RetrievalMode = RetrievalMode.HYBRID


class CollectionUpdate(BaseModel):
    """Changing the embedding model or chunking reprocesses every document."""

    name: Annotated[str | None, Field(min_length=1, max_length=120)] = None
    description: Annotated[str | None, Field(max_length=2000)] = None
    embedding_provider_id: uuid.UUID | None = None
    embedding_model: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    chunking: ChunkingConfig | None = None
    retrieval_mode: RetrievalMode | None = None


class CollectionOut(BaseModel):
    model_config = _OUT

    id: uuid.UUID
    name: str
    description: str
    embedding_provider_id: uuid.UUID | None
    embedding_model: str
    embedding_dimensions: int | None
    chunking: ChunkingConfig
    retrieval_mode: RetrievalMode
    document_count: int
    chunk_count: int
    created_at: datetime
    updated_at: datetime


class DocumentOut(BaseModel):
    model_config = _OUT

    id: uuid.UUID
    collection_id: uuid.UUID
    filename: str
    content_type: str
    size_bytes: int
    source_url: str | None
    title: str
    status: DocumentStatus
    error: str | None
    chunk_count: int
    created_at: datetime
    processed_at: datetime | None


class ChunkOut(BaseModel):
    model_config = _OUT

    id: uuid.UUID
    seq: int
    text: str
    char_start: int
    char_end: int
    location: dict[str, Any]


class UrlIngest(BaseModel):
    url: Annotated[str, Field(min_length=8, max_length=2000)]


class SearchRequest(BaseModel):
    query: Annotated[str, Field(min_length=1, max_length=2000)]
    limit: Annotated[int, Field(ge=1, le=50)] = 5
    mode: RetrievalMode | None = None
    """Override the collection's retrieval mode."""


class SearchHit(BaseModel):
    ref: str
    """Citation reference, written as ``[ref]`` in answers."""
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    collection_id: uuid.UUID
    document_title: str
    filename: str
    source_url: str | None
    location: dict[str, Any]
    text: str
    score: float
    """Ranking score. Cosine similarity in vector mode; fused rank score in hybrid mode."""
    distance: float | None
    """Cosine distance, when the chunk was found by vector search."""


class EvalCase(BaseModel):
    query: Annotated[str, Field(min_length=1, max_length=2000)]
    expected: Annotated[
        list[Annotated[str, Field(min_length=1)]], Field(min_length=1, max_length=20)
    ]
    """Text a relevant chunk contains (case-insensitive). Any one match counts."""


class EvalRequest(BaseModel):
    cases: Annotated[list[EvalCase], Field(min_length=1, max_length=500)]
    limit: Annotated[int, Field(ge=1, le=50)] = 5
    mode: RetrievalMode | None = None


class EvalCaseResult(BaseModel):
    query: str
    hit_rank: int | None
    """1-based rank of the first relevant chunk, or null if none was in the top results."""
    top_documents: list[str]


class EvalReport(BaseModel):
    limit: int
    mode: RetrievalMode
    case_count: int
    recall_at_k: float
    """Share of cases with a relevant chunk in the top ``limit`` results."""
    mrr: float
    """Mean reciprocal rank of the first relevant chunk (0 when not found)."""
    results: list[EvalCaseResult]
