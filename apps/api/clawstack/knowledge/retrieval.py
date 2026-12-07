"""Search over collections.

Vector search is an exact cosine scan over the chunks of the requested
collections. Hybrid mode also ranks chunks by full-text relevance and fuses
both rankings with Reciprocal Rank Fusion (RRF), which rewards chunks that
rank well in either list without needing comparable scores.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from clawstack.database.fulltext import keyword_query
from clawstack.errors import InvalidRequestError, NotFoundError
from clawstack.knowledge.models import Chunk, Collection, Document, RetrievalMode
from clawstack.providers.base import ProviderError
from clawstack.providers.factory import ProviderFactory
from clawstack.providers.models import Provider

RRF_K = 60
CANDIDATE_FACTOR = 4


@dataclass(frozen=True)
class Hit:
    chunk: Chunk
    document: Document
    score: float
    distance: float | None

    @property
    def ref(self) -> str:
        return citation_ref(self.chunk.id)


def citation_ref(chunk_id: uuid.UUID) -> str:
    return f"c:{chunk_id.hex[:10]}"


async def load_collections(
    session: AsyncSession, owner_id: uuid.UUID, collection_ids: list[uuid.UUID]
) -> list[Collection]:
    wanted = set(collection_ids)
    collections = list(
        await session.scalars(
            select(Collection).where(Collection.id.in_(wanted), Collection.owner_id == owner_id)
        )
    )
    if len(collections) != len(wanted):
        raise NotFoundError("One or more collections were not found")
    return collections


async def search(
    session: AsyncSession,
    providers: ProviderFactory,
    collections: list[Collection],
    query: str,
    *,
    limit: int,
    mode: RetrievalMode | None = None,
) -> tuple[list[Hit], RetrievalMode]:
    if mode is None:
        hybrid = any(c.retrieval_mode == RetrievalMode.HYBRID for c in collections)
        mode = RetrievalMode.HYBRID if hybrid else RetrievalMode.VECTOR
    candidates = limit * CANDIDATE_FACTOR
    groups: dict[tuple[uuid.UUID | None, str], list[uuid.UUID]] = defaultdict(list)
    for collection in collections:
        if collection.embedding_dimensions is not None:
            groups[(collection.embedding_provider_id, collection.embedding_model)].append(
                collection.id
            )

    scores: dict[uuid.UUID, float] = defaultdict(float)
    distances: dict[uuid.UUID, float] = {}
    chunks: dict[uuid.UUID, Chunk] = {}
    for (provider_id, model), ids in groups.items():
        vector = await _embed_query(session, providers, provider_id, model, query)
        distance = Chunk.embedding.cosine_distance(vector).label("distance")
        rows = await session.execute(
            select(Chunk, distance)
            .where(Chunk.collection_id.in_(ids))
            .order_by(distance)
            .limit(candidates)
        )
        for rank, (chunk, chunk_distance) in enumerate(rows, start=1):
            chunks[chunk.id] = chunk
            distances[chunk.id] = float(chunk_distance)
            if mode == RetrievalMode.VECTOR:
                scores[chunk.id] = 1.0 - float(chunk_distance)
            else:
                scores[chunk.id] += 1.0 / (RRF_K + rank)

    if mode == RetrievalMode.HYBRID:
        keywords = keyword_query(query)
        searchable = [cid for ids in groups.values() for cid in ids]
        if keywords and searchable:
            ts_query = func.websearch_to_tsquery("simple", keywords)
            rank_expr = func.ts_rank(Chunk.search_vector, ts_query)
            rows = await session.execute(
                select(Chunk)
                .where(Chunk.collection_id.in_(searchable), Chunk.search_vector.op("@@")(ts_query))
                .order_by(rank_expr.desc())
                .limit(candidates)
            )
            for rank, chunk in enumerate(rows.scalars(), start=1):
                chunks[chunk.id] = chunk
                scores[chunk.id] += 1.0 / (RRF_K + rank)

    best = sorted(scores, key=lambda cid: scores[cid], reverse=True)[:limit]
    if not best:
        return [], mode
    document_ids = {chunks[cid].document_id for cid in best}
    documents = {
        d.id: d
        for d in await session.scalars(select(Document).where(Document.id.in_(document_ids)))
    }
    hits = [
        Hit(
            chunk=chunks[cid],
            document=documents[chunks[cid].document_id],
            score=round(scores[cid], 6),
            distance=round(distances[cid], 6) if cid in distances else None,
        )
        for cid in best
    ]
    return hits, mode


async def _embed_query(
    session: AsyncSession,
    providers: ProviderFactory,
    provider_id: uuid.UUID | None,
    model: str,
    query: str,
) -> list[float]:
    provider = await session.get(Provider, provider_id) if provider_id else None
    if provider is None or not provider.enabled:
        raise InvalidRequestError("A collection's embedding provider is missing or disabled")
    adapter = providers.build(provider)
    try:
        [vector] = await adapter.embed(model, [query])
    except ProviderError as exc:
        raise InvalidRequestError(f"Could not embed the query: {exc}") from exc
    finally:
        await adapter.aclose()
    return vector
