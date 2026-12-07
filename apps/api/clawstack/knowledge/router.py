import uuid
from typing import Annotated

from fastapi import APIRouter, Header, Query, Request, status

from clawstack.api.deps import CurrentUser, DbSession, State
from clawstack.errors import InvalidRequestError
from clawstack.knowledge import service
from clawstack.knowledge.evaluation import evaluate
from clawstack.knowledge.retrieval import load_collections, search
from clawstack.knowledge.schemas import (
    ChunkOut,
    CollectionCreate,
    CollectionOut,
    CollectionUpdate,
    DocumentOut,
    EvalReport,
    EvalRequest,
    SearchHit,
    SearchRequest,
    UrlIngest,
)

router = APIRouter(tags=["knowledge"])

_BINARY_BODY = {
    "requestBody": {
        "required": True,
        "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
    }
}


async def _read_body(request: Request, limit: int) -> bytes:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise InvalidRequestError(f"Documents may be at most {limit} bytes")
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise InvalidRequestError(f"Documents may be at most {limit} bytes")
        chunks.append(chunk)
    return b"".join(chunks)


@router.get("/collections", response_model=list[CollectionOut])
async def list_collections(user: CurrentUser, session: DbSession) -> list[CollectionOut]:
    return [
        await service.collection_out(session, c)
        for c in await service.list_collections(session, user.id)
    ]


@router.post("/collections", response_model=CollectionOut, status_code=status.HTTP_201_CREATED)
async def create_collection(
    body: CollectionCreate, user: CurrentUser, session: DbSession
) -> CollectionOut:
    collection = await service.create_collection(session, user.id, body)
    return await service.collection_out(session, collection)


@router.get("/collections/{collection_id}", response_model=CollectionOut)
async def get_collection(
    collection_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> CollectionOut:
    collection = await service.get_collection(session, user.id, collection_id)
    return await service.collection_out(session, collection)


@router.patch("/collections/{collection_id}", response_model=CollectionOut)
async def update_collection(
    collection_id: uuid.UUID, body: CollectionUpdate, user: CurrentUser, session: DbSession
) -> CollectionOut:
    collection = await service.get_collection(session, user.id, collection_id)
    collection = await service.update_collection(session, collection, body)
    return await service.collection_out(session, collection)


@router.delete("/collections/{collection_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_collection(
    collection_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> None:
    await service.delete_collection(
        session, await service.get_collection(session, user.id, collection_id)
    )


@router.get("/collections/{collection_id}/documents", response_model=list[DocumentOut])
async def list_documents(
    collection_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> list[DocumentOut]:
    collection = await service.get_collection(session, user.id, collection_id)
    return [
        DocumentOut.model_validate(d) for d in await service.list_documents(session, collection.id)
    ]


@router.post(
    "/collections/{collection_id}/documents",
    response_model=DocumentOut,
    status_code=status.HTTP_202_ACCEPTED,
    openapi_extra=_BINARY_BODY,
)
async def upload_document(
    collection_id: uuid.UUID,
    request: Request,
    user: CurrentUser,
    state: State,
    session: DbSession,
    filename: Annotated[str, Query(min_length=1, max_length=255)],
    content_type: Annotated[str, Header()] = "application/octet-stream",
) -> DocumentOut:
    """Upload a file as the raw request body; ``filename`` decides its format.
    Processing happens in the background; poll the document for its status."""
    collection = await service.get_collection(session, user.id, collection_id)
    data = await _read_body(request, state.settings.knowledge.max_upload_bytes)
    document = await service.add_document(
        session,
        collection,
        filename=filename,
        content_type=content_type,
        data=data,
        settings=state.settings,
    )
    return DocumentOut.model_validate(document)


@router.post(
    "/collections/{collection_id}/documents/from-url",
    response_model=DocumentOut,
    status_code=status.HTTP_202_ACCEPTED,
)
async def ingest_url(
    collection_id: uuid.UUID,
    body: UrlIngest,
    user: CurrentUser,
    state: State,
    session: DbSession,
) -> DocumentOut:
    """Fetch a public web page or file and add it to the collection."""
    collection = await service.get_collection(session, user.id, collection_id)
    document = await service.add_document_from_url(session, collection, body.url, state.settings)
    return DocumentOut.model_validate(document)


@router.get("/documents/{document_id}", response_model=DocumentOut)
async def get_document(
    document_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> DocumentOut:
    return DocumentOut.model_validate(await service.get_document(session, user.id, document_id))


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(document_id: uuid.UUID, user: CurrentUser, session: DbSession) -> None:
    await service.delete_document(
        session, await service.get_document(session, user.id, document_id)
    )


@router.post("/documents/{document_id}/reprocess", response_model=DocumentOut)
async def reprocess_document(
    document_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> DocumentOut:
    document = await service.get_document(session, user.id, document_id)
    return DocumentOut.model_validate(await service.reprocess_document(session, document))


@router.get("/documents/{document_id}/chunks", response_model=list[ChunkOut])
async def list_chunks(
    document_id: uuid.UUID,
    user: CurrentUser,
    session: DbSession,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[ChunkOut]:
    document = await service.get_document(session, user.id, document_id)
    return [
        ChunkOut.model_validate(c)
        for c in await service.list_chunks(session, document.id, limit, offset)
    ]


@router.post("/collections/{collection_id}/search", response_model=list[SearchHit])
async def search_collection(
    collection_id: uuid.UUID,
    body: SearchRequest,
    user: CurrentUser,
    state: State,
    session: DbSession,
) -> list[SearchHit]:
    collections = await load_collections(session, user.id, [collection_id])
    hits, _ = await search(
        session, state.providers, collections, body.query, limit=body.limit, mode=body.mode
    )
    return [
        SearchHit(
            ref=hit.ref,
            chunk_id=hit.chunk.id,
            document_id=hit.document.id,
            collection_id=hit.chunk.collection_id,
            document_title=hit.document.title or hit.document.filename,
            filename=hit.document.filename,
            source_url=hit.document.source_url,
            location=hit.chunk.location,
            text=hit.chunk.text,
            score=hit.score,
            distance=hit.distance,
        )
        for hit in hits
    ]


@router.post("/collections/{collection_id}/evaluate", response_model=EvalReport)
async def evaluate_collection(
    collection_id: uuid.UUID,
    body: EvalRequest,
    user: CurrentUser,
    state: State,
    session: DbSession,
) -> EvalReport:
    """Measure retrieval quality against labeled queries."""
    collections = await load_collections(session, user.id, [collection_id])
    return await evaluate(session, state.providers, collections, body)
