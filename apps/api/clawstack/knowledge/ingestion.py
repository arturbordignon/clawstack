"""Turns pending documents into embedded chunks. Runs in the worker."""

import asyncio
import logging
import uuid
from datetime import timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from clawstack.database.base import utcnow
from clawstack.knowledge.chunking import TextChunk, chunk_text, page_for_offset
from clawstack.knowledge.extract import ExtractionError, detect_format, extract
from clawstack.knowledge.models import (
    Chunk,
    ChunkingStrategy,
    Collection,
    Document,
    DocumentBlob,
    DocumentStatus,
)
from clawstack.observability.redaction import redact_text
from clawstack.providers.base import ProviderError
from clawstack.providers.models import Provider
from clawstack.state import AppState

logger = logging.getLogger(__name__)

STALE_AFTER = timedelta(minutes=15)


class IngestionError(Exception):
    """Processing failed for a reason the user can act on."""


async def claim_next(state: AppState) -> uuid.UUID | None:
    async with state.sessions() as db:
        candidate = (
            select(Document.id)
            .where(Document.status == DocumentStatus.PENDING)
            .order_by(Document.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
            .scalar_subquery()
        )
        document_id: uuid.UUID | None = await db.scalar(
            update(Document)
            .where(Document.id == candidate)
            .values(status=DocumentStatus.PROCESSING, processing_started_at=utcnow(), error=None)
            .returning(Document.id)
        )
        await db.commit()
        return document_id


async def fail_stale(state: AppState) -> int:
    """Fail documents whose processing worker disappeared."""
    async with state.sessions() as db:
        result = await db.execute(
            update(Document)
            .where(
                Document.status == DocumentStatus.PROCESSING,
                Document.processing_started_at < utcnow() - STALE_AFTER,
            )
            .values(
                status=DocumentStatus.FAILED,
                error="Processing was interrupted; reprocess the document",
            )
        )
        await db.commit()
        return int(getattr(result, "rowcount", 0) or 0)


async def process(state: AppState, document_id: uuid.UUID) -> None:
    try:
        await _process(state, document_id)
    except (IngestionError, ExtractionError, ProviderError) as exc:
        await _fail(state, document_id, redact_text(str(exc)))
    except Exception:
        logger.exception("Ingestion of document %s failed", document_id)
        await _fail(state, document_id, "Internal error; see the worker logs")


async def _fail(state: AppState, document_id: uuid.UUID, message: str) -> None:
    async with state.sessions() as db:
        await db.execute(
            update(Document)
            .where(Document.id == document_id)
            .values(status=DocumentStatus.FAILED, error=message[:2000], processed_at=utcnow())
        )
        await db.commit()


async def _process(state: AppState, document_id: uuid.UUID) -> None:
    settings = state.settings.knowledge
    async with state.sessions() as db:
        document = await db.get_one(Document, document_id)
        collection = await db.get_one(Collection, document.collection_id)
        blob = await db.get_one(DocumentBlob, document_id)
        provider = (
            await db.get(Provider, collection.embedding_provider_id)
            if collection.embedding_provider_id
            else None
        )
        data = blob.data
    if provider is None or not provider.enabled:
        raise IngestionError("The collection's embedding provider is missing or disabled")

    fmt = detect_format(document.filename, document.content_type)
    extracted = await asyncio.to_thread(extract, data, fmt, document.filename)
    if len(extracted.text) > settings.max_document_chars:
        raise IngestionError(
            f"The extracted text has {len(extracted.text)} characters; the limit is "
            f"{settings.max_document_chars}"
        )
    chunking = collection.chunking or {}
    pieces = chunk_text(
        extracted.text,
        ChunkingStrategy(chunking.get("strategy", ChunkingStrategy.RECURSIVE)),
        int(chunking.get("chunk_size", 1000)),
        int(chunking.get("chunk_overlap", 150)),
    )
    if len(pieces) > settings.max_chunks_per_document:
        raise IngestionError(
            f"The document produced {len(pieces)} chunks; the limit is "
            f"{settings.max_chunks_per_document}"
        )

    adapter = state.providers.build(provider)
    embeddings: list[list[float]] = []
    try:
        for start in range(0, len(pieces), settings.embed_batch_size):
            batch = pieces[start : start + settings.embed_batch_size]
            embeddings.extend(
                await adapter.embed(collection.embedding_model, [embedding_text(p) for p in batch])
            )
    finally:
        await adapter.aclose()
    dimensions = len(embeddings[0])
    page_offsets = extracted.properties.get("page_offsets")

    async with state.sessions() as db:
        await _claim_dimensions(db, collection.id, dimensions)
        await db.execute(delete(Chunk).where(Chunk.document_id == document_id))
        db.add_all(
            Chunk(
                collection_id=collection.id,
                document_id=document_id,
                seq=index,
                text=piece.text,
                char_start=piece.start,
                char_end=piece.end,
                location=_location(piece, page_offsets),
                embedding=vector,
            )
            for index, (piece, vector) in enumerate(zip(pieces, embeddings, strict=True))
        )
        await db.execute(
            update(Document)
            .where(Document.id == document_id)
            .values(
                status=DocumentStatus.READY,
                text=extracted.text,
                title=extracted.title,
                properties=extracted.properties,
                chunk_count=len(pieces),
                processed_at=utcnow(),
                error=None,
            )
        )
        await db.commit()
    logger.info("Ingested document %s into %d chunks", document_id, len(pieces))


async def _claim_dimensions(db: AsyncSession, collection_id: uuid.UUID, dimensions: int) -> None:
    """Record the collection's embedding size on first use; reject mismatches."""
    collection = await db.get_one(Collection, collection_id, with_for_update=True)
    if collection.embedding_dimensions is None:
        collection.embedding_dimensions = dimensions
    elif collection.embedding_dimensions != dimensions:
        raise IngestionError(
            f"The embedding model returned {dimensions} dimensions but the collection uses "
            f"{collection.embedding_dimensions}"
        )


def embedding_text(piece: TextChunk) -> str:
    """Section headings help retrieval, so they are embedded with the chunk text."""
    return f"{piece.heading}\n\n{piece.text}" if piece.heading else piece.text


def _location(piece: TextChunk, page_offsets: list[list[int]] | None) -> dict[str, object]:
    location: dict[str, object] = {}
    if piece.heading:
        location["heading"] = piece.heading
    if page_offsets:
        page = page_for_offset(page_offsets, piece.start)
        if page is not None:
            location["page"] = page
    return location
