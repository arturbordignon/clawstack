"""Tools that let an agent read and write its owner's long-term memory."""

from typing import Annotated

from pydantic import BaseModel, Field

from clawstack.memory import service
from clawstack.memory.models import MemoryKind
from clawstack.tools.base import NoConfig, Tool, ToolContext, ToolRisk


class SearchInput(BaseModel):
    query: Annotated[str, Field(max_length=500)] = ""
    """Keywords to look for. Empty returns the most recent memories."""
    limit: Annotated[int, Field(ge=1, le=50)] = 10


class MemoryItem(BaseModel):
    id: str
    kind: MemoryKind
    content: str


class SearchOutput(BaseModel):
    memories: list[MemoryItem]


class MemorySearch(Tool[SearchInput, SearchOutput, NoConfig]):
    name = "memory_search"
    description = "Search long-term memories saved for this user and agent."
    input_model = SearchInput
    output_model = SearchOutput
    config_model = NoConfig
    timeout_seconds = 10.0

    async def run(
        self, arguments: SearchInput, config: NoConfig, context: ToolContext
    ) -> SearchOutput:
        async with context.sessions() as session:
            found = await service.search(
                session,
                context.owner_id,
                agent_id=context.agent_id,
                query=arguments.query,
                limit=arguments.limit,
            )
        return SearchOutput(
            memories=[MemoryItem(id=str(m.id), kind=m.kind, content=m.content) for m in found]
        )


class SaveInput(BaseModel):
    content: Annotated[str, Field(min_length=1, max_length=4000)]
    kind: MemoryKind = MemoryKind.FACT
    shared: bool = False
    """Make the memory visible to all of the user's agents, not only this one."""


class SaveOutput(BaseModel):
    id: str


class MemorySave(Tool[SaveInput, SaveOutput, NoConfig]):
    name = "memory_save"
    description = (
        "Save a fact, preference or note to long-term memory so it can be recalled "
        "in later conversations."
    )
    input_model = SaveInput
    output_model = SaveOutput
    config_model = NoConfig
    risk = ToolRisk.WRITE
    timeout_seconds = 10.0

    async def run(self, arguments: SaveInput, config: NoConfig, context: ToolContext) -> SaveOutput:
        async with context.sessions() as session:
            memory = await service.create(
                session,
                context.owner_id,
                content=arguments.content,
                kind=arguments.kind,
                agent_id=None if arguments.shared else context.agent_id,
                source={"type": "execution", "execution_id": str(context.execution_id)},
            )
        return SaveOutput(id=str(memory.id))
