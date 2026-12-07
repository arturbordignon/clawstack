import hashlib
import uuid
from pathlib import PurePosixPath
from urllib.parse import urlsplit

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from clawstack.audit import service as audit
from clawstack.config.settings import Settings
from clawstack.errors import ConflictError, InvalidRequestError, NotFoundError
from clawstack.executions.events import notify
from clawstack.knowledge.extract import ExtractionError, detect_format
from clawstack.knowledge.models import (
    Chunk,
    Collection,
    Document,
    DocumentBlob,
    DocumentStatus,
)
from clawstack.knowledge.schemas import (
    ChunkingConfig,
    CollectionCreate,
    CollectionOut,
    CollectionUpdate,
)
from clawstack.providers.models import Provider, ProviderKind
from clawstack.tools.base import ToolError
from clawstack.tools.builtin.http_fetch import fetch_url

INGEST_CHANNEL = "clawstack_ingest"
EMBEDDING_KINDS = frozenset(
    {ProviderKind.OLLAMA, ProviderKind.OPENAI_COMPATIBLE, ProviderKind.SCRIPTED}
)


async def _check_embedding_provider(session: AsyncSession, provider_id: uuid.UUID) -> None:
    provider = await session.get(Provider, provider_id)
    if provider is None:
        raise InvalidRequestError("embedding_provider_id does not name a provider")
    if not provider.enabled:
        raise InvalidRequestError(f"Provider {provider.name!r} is disabled")
    if provider.kind not in EMBEDDING_KINDS:
        raise InvalidRequestError(f"{provider.kind.value} providers do not offer embeddings")


async def collection_out(session: AsyncSession, collection: Collection) -> CollectionOut:
    documents = await session.scalar(
        select(func.count()).select_from(Document).where(Document.collection_id == collection.id)
    )
    chunks = await session.scalar(
        select(func.count()).select_from(Chunk).where(Chunk.collection_id == collection.id)
    )
    return CollectionOut(
        id=collection.id,
        name=collection.name,
        description=collection.description,
        embedding_provider_id=collection.embedding_provider_id,
        embedding_model=collection.embedding_model,
        embedding_dimensions=collection.embedding_dimensions,
        chunking=ChunkingConfig.model_validate(collection.chunking),
        retrieval_mode=collection.retrieval_mode,
        document_count=documents or 0,
        chunk_count=chunks or 0,
        created_at=collection.created_at,
        updated_at=collection.updated_at,
    )


async def list_collections(session: AsyncSession, owner_id: uuid.UUID) -> list[Collection]:
    return list(
        await session.scalars(
            select(Collection).where(Collection.owner_id == owner_id).order_by(Collection.name)
        )
    )


async def get_collection(
    session: AsyncSession, owner_id: uuid.UUID, collection_id: uuid.UUID
) -> Collection:
    collection = await session.scalar(
        select(Collection).where(Collection.id == collection_id, Collection.owner_id == owner_id)
    )
    if collection is None:
        raise NotFoundError("Collection not found")
    return collection


async def create_collection(
    session: AsyncSession, owner_id: uuid.UUID, data: CollectionCreate
) -> Collection:
    await _check_embedding_provider(session, data.embedding_provider_id)
    collection = Collection(
        owner_id=owner_id,
        name=data.name,
        description=data.description,
        embedding_provider_id=data.embedding_provider_id,
        embedding_model=data.embedding_model,
        chunking=data.chunking.model_dump(mode="json"),
        retrieval_mode=data.retrieval_mode,
    )
    session.add(collection)
    await session.flush()
    audit.record(
        session,
        "collection.create",
        actor_id=owner_id,
        target_type="collection",
        target_id=collection.id,
    )
    await session.commit()
    return collection


async def update_collection(
    session: AsyncSession, collection: Collection, data: CollectionUpdate
) -> Collection:
    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    if data.embedding_provider_id is not None:
        await _check_embedding_provider(session, data.embedding_provider_id)
    reindex = False
    for field in ("embedding_provider_id", "embedding_model"):
        if field in changes and changes[field] != getattr(collection, field):
            setattr(collection, field, changes[field])
            reindex = True
    if data.chunking is not None:
        chunking = data.chunking.model_dump(mode="json")
        reindex = reindex or chunking != collection.chunking
        collection.chunking = chunking
    if data.name is not None:
        collection.name = data.name
    if data.description is not None:
        collection.description = data.description
    if data.retrieval_mode is not None:
        collection.retrieval_mode = data.retrieval_mode
    if reindex:
        collection.embedding_dimensions = None
        await session.execute(delete(Chunk).where(Chunk.collection_id == collection.id))
        await session.execute(
            update(Document)
            .where(Document.collection_id == collection.id)
            .values(status=DocumentStatus.PENDING, chunk_count=0, error=None)
        )
        await notify(session, INGEST_CHANNEL, {"collection_id": str(collection.id)})
    audit.record(
        session,
        "collection.update",
        actor_id=collection.owner_id,
        target_type="collection",
        target_id=collection.id,
        details={"fields": sorted(changes), "reindex": reindex},
    )
    await session.commit()
    await session.refresh(collection)
    return collection


async def delete_collection(session: AsyncSession, collection: Collection) -> None:
    audit.record(
        session,
        "collection.delete",
        actor_id=collection.owner_id,
        target_type="collection",
        target_id=collection.id,
        details={"name": collection.name},
    )
    await session.delete(collection)
    await session.commit()


def _safe_filename(filename: str) -> str:
    name = PurePosixPath(filename.replace("\\", "/")).name.strip()
    return name[:255] or "document"


async def add_document(
    session: AsyncSession,
    collection: Collection,
    *,
    filename: str,
    content_type: str,
    data: bytes,
    settings: Settings,
    source_url: str | None = None,
) -> Document:
    filename = _safe_filename(filename)
    if not data:
        raise InvalidRequestError("The upload is empty")
    if len(data) > settings.knowledge.max_upload_bytes:
        raise InvalidRequestError(
            f"Documents may be at most {settings.knowledge.max_upload_bytes} bytes"
        )
    try:
        detect_format(filename, content_type)
    except ExtractionError as exc:
        raise InvalidRequestError(str(exc)) from exc
    digest = hashlib.sha256(data).hexdigest()
    existing = await session.scalar(
        select(Document.id).where(
            Document.collection_id == collection.id, Document.sha256 == digest
        )
    )
    if existing is not None:
        raise ConflictError(
            "This collection already contains the same document",
            details={"document_id": str(existing)},
        )
    document = Document(
        collection_id=collection.id,
        owner_id=collection.owner_id,
        filename=filename,
        content_type=content_type[:120] or "application/octet-stream",
        size_bytes=len(data),
        sha256=digest,
        source_url=source_url,
        properties={},
    )
    session.add(document)
    await session.flush()
    session.add(DocumentBlob(document_id=document.id, data=data))
    await notify(session, INGEST_CHANNEL, {"document_id": str(document.id)})
    await session.commit()
    return document


async def add_document_from_url(
    session: AsyncSession, collection: Collection, url: str, settings: Settings
) -> Document:
    try:
        fetched = await fetch_url(
            url,
            allowed_domains=None,
            settings=settings.tools.http,
            max_bytes=settings.knowledge.max_upload_bytes,
        )
    except ToolError as exc:
        raise InvalidRequestError(f"Cannot fetch {url}: {exc}") from exc
    if fetched.status >= 400:
        raise InvalidRequestError(f"Cannot fetch {url}: HTTP {fetched.status}")
    if fetched.truncated:
        raise InvalidRequestError(
            f"The page is larger than {settings.knowledge.max_upload_bytes} bytes"
        )
    path = urlsplit(fetched.url).path
    filename = PurePosixPath(path).name or urlsplit(fetched.url).hostname or "page"
    if "." not in filename and fetched.content_type in ("text/html", "application/xhtml+xml", ""):
        filename += ".html"
    return await add_document(
        session,
        collection,
        filename=filename,
        content_type=fetched.content_type,
        data=fetched.body,
        settings=settings,
        source_url=fetched.url,
    )


async def list_documents(session: AsyncSession, collection_id: uuid.UUID) -> list[Document]:
    return list(
        await session.scalars(
            select(Document)
            .where(Document.collection_id == collection_id)
            .order_by(Document.created_at.desc())
        )
    )


async def get_document(
    session: AsyncSession, owner_id: uuid.UUID, document_id: uuid.UUID
) -> Document:
    document = await session.scalar(
        select(Document).where(Document.id == document_id, Document.owner_id == owner_id)
    )
    if document is None:
        raise NotFoundError("Document not found")
    return document


async def reprocess_document(session: AsyncSession, document: Document) -> Document:
    if document.status == DocumentStatus.PROCESSING:
        raise ConflictError("The document is being processed")
    document.status = DocumentStatus.PENDING
    document.error = None
    await notify(session, INGEST_CHANNEL, {"document_id": str(document.id)})
    await session.commit()
    return document


async def delete_document(session: AsyncSession, document: Document) -> None:
    audit.record(
        session,
        "document.delete",
        actor_id=document.owner_id,
        target_type="document",
        target_id=document.id,
        details={"filename": document.filename},
    )
    await session.delete(document)
    await session.commit()


async def list_chunks(
    session: AsyncSession, document_id: uuid.UUID, limit: int, offset: int
) -> list[Chunk]:
    return list(
        await session.scalars(
            select(Chunk)
            .where(Chunk.document_id == document_id)
            .order_by(Chunk.seq)
            .limit(limit)
            .offset(offset)
        )
    )
