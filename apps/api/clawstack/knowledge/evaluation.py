"""Retrieval evaluation: recall@k and mean reciprocal rank over labeled queries."""

from sqlalchemy.ext.asyncio import AsyncSession

from clawstack.knowledge.models import Collection, RetrievalMode
from clawstack.knowledge.retrieval import search
from clawstack.knowledge.schemas import EvalCaseResult, EvalReport, EvalRequest
from clawstack.providers.factory import ProviderFactory


async def evaluate(
    session: AsyncSession,
    providers: ProviderFactory,
    collections: list[Collection],
    request: EvalRequest,
) -> EvalReport:
    results: list[EvalCaseResult] = []
    used_mode = RetrievalMode.VECTOR
    for case in request.cases:
        hits, used_mode = await search(
            session, providers, collections, case.query, limit=request.limit, mode=request.mode
        )
        expected = [e.casefold() for e in case.expected]
        rank = next(
            (
                index
                for index, hit in enumerate(hits, start=1)
                if any(e in hit.chunk.text.casefold() for e in expected)
            ),
            None,
        )
        results.append(
            EvalCaseResult(
                query=case.query,
                hit_rank=rank,
                top_documents=[hit.document.title or hit.document.filename for hit in hits],
            )
        )
    found = [r.hit_rank for r in results if r.hit_rank is not None]
    return EvalReport(
        limit=request.limit,
        mode=used_mode,
        case_count=len(results),
        recall_at_k=round(len(found) / len(results), 4),
        mrr=round(sum(1 / rank for rank in found) / len(results), 4),
        results=results,
    )
