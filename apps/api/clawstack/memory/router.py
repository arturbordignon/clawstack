import uuid

from fastapi import APIRouter, Query, status

from clawstack.api.deps import CurrentUser, DbSession
from clawstack.memory import service
from clawstack.memory.models import MemoryKind
from clawstack.memory.schemas import MemoryCreate, MemoryOut, MemoryUpdate

router = APIRouter(prefix="/memories", tags=["memory"])


@router.get("", response_model=list[MemoryOut])
async def list_memories(
    user: CurrentUser,
    session: DbSession,
    q: str | None = None,
    agent_id: uuid.UUID | None = None,
    kind: MemoryKind | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> list[MemoryOut]:
    found = await service.search(
        session, user.id, agent_id=agent_id, query=q, kind=kind, limit=limit
    )
    return [MemoryOut.model_validate(m) for m in found]


@router.post("", response_model=MemoryOut, status_code=status.HTTP_201_CREATED)
async def create_memory(body: MemoryCreate, user: CurrentUser, session: DbSession) -> MemoryOut:
    memory = await service.create(
        session,
        user.id,
        content=body.content,
        kind=body.kind,
        agent_id=body.agent_id,
        source={"type": "user", "user_id": str(user.id)},
        expires_at=body.expires_at,
    )
    return MemoryOut.model_validate(memory)


@router.patch("/{memory_id}", response_model=MemoryOut)
async def update_memory(
    memory_id: uuid.UUID, body: MemoryUpdate, user: CurrentUser, session: DbSession
) -> MemoryOut:
    memory = await service.get(session, user.id, memory_id)
    changes = body.model_dump(exclude_unset=True)
    if changes.get("content") is None:
        changes.pop("content", None)
    if changes.get("kind") is None:
        changes.pop("kind", None)
    return MemoryOut.model_validate(await service.update(session, memory, changes))


@router.delete("/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_memory(memory_id: uuid.UUID, user: CurrentUser, session: DbSession) -> None:
    memory = await service.get(session, user.id, memory_id)
    await service.remove(session, memory, user.id)
