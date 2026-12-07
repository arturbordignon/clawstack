"""The tool agents use to search their owner's collections."""

import uuid
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

from clawstack.errors import ClawstackError
from clawstack.knowledge.retrieval import load_collections, search
from clawstack.tools.base import Tool, ToolContext, ToolError


class KnowledgeConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    collection_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=20)]
    """Collections this agent may search. They must belong to the agent's owner."""


class KnowledgeInput(BaseModel):
    query: Annotated[str, Field(min_length=1, max_length=1000)]
    limit: Annotated[int, Field(ge=1, le=10)] = 5


class KnowledgeResult(BaseModel):
    ref: str
    document: str
    location: dict[str, Any]
    text: str
    score: float
    document_id: str
    chunk_id: str


class KnowledgeOutput(BaseModel):
    results: list[KnowledgeResult]


class KnowledgeSearch(Tool[KnowledgeInput, KnowledgeOutput, KnowledgeConfig]):
    name = "knowledge_search"
    description = (
        "Search the documents in this agent's knowledge collections. Each result has a "
        "ref such as c:0123abcd45. Cite the results you use as [ref], for example "
        "[c:0123abcd45], and only cite refs this tool returned."
    )
    input_model = KnowledgeInput
    output_model = KnowledgeOutput
    config_model = KnowledgeConfig
    timeout_seconds = 30.0

    async def run(
        self, arguments: KnowledgeInput, config: KnowledgeConfig, context: ToolContext
    ) -> KnowledgeOutput:
        async with context.sessions() as session:
            try:
                collections = await load_collections(
                    session, context.owner_id, config.collection_ids
                )
                hits, _ = await search(
                    session,
                    context.providers,
                    collections,
                    arguments.query,
                    limit=arguments.limit,
                )
            except ClawstackError as exc:
                raise ToolError(exc.message) from exc
        return KnowledgeOutput(
            results=[
                KnowledgeResult(
                    ref=hit.ref,
                    document=hit.document.title or hit.document.filename,
                    location=hit.chunk.location,
                    text=hit.chunk.text,
                    score=hit.score,
                    document_id=str(hit.document.id),
                    chunk_id=str(hit.chunk.id),
                )
                for hit in hits
            ]
        )
