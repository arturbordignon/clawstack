"""Long-term memory. Every query is scoped by owner, and by agent where an agent
reads it, so one user's memories are never visible to another user's agents."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Select, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from clawstack.agents.models import Agent
from clawstack.audit import service as audit
from clawstack.database.base import utcnow
from clawstack.errors import NotFoundError
from clawstack.memory.models import Memory, MemoryKind


def _visible(owner_id: uuid.UUID, agent_id: uuid.UUID | None) -> Select[Memory]:
    query = select(Memory).where(
        Memory.owner_id == owner_id,
        or_(Memory.expires_at.is_(None), Memory.expires_at > utcnow()),
    )
    if agent_id is not None:
        query = query.where(or_(Memory.agent_id.is_(None), Memory.agent_id == agent_id))
    return query


async def search(
    session: AsyncSession,
    owner_id: uuid.UUID,
    *,
    agent_id: uuid.UUID | None,
    query: str | None,
    kind: MemoryKind | None = None,
    limit: int = 20,
) -> list[Memory]:
    statement = _visible(owner_id, agent_id)
    if kind is not None:
        statement = statement.where(Memory.kind == kind)
    if query and query.strip():
        ts_query = func.websearch_to_tsquery("simple", query)
        statement = statement.where(Memory.search_vector.op("@@")(ts_query)).order_by(
            func.ts_rank(Memory.search_vector, ts_query).desc(), Memory.updated_at.desc()
        )
    else:
        statement = statement.order_by(Memory.updated_at.desc())
    return list(await session.scalars(statement.limit(limit)))


async def _check_agent(session: AsyncSession, owner_id: uuid.UUID, agent_id: uuid.UUID) -> None:
    owned = await session.scalar(
        select(Agent.id).where(Agent.id == agent_id, Agent.owner_id == owner_id)
    )
    if owned is None:
        raise NotFoundError("Agent not found")


async def create(
    session: AsyncSession,
    owner_id: uuid.UUID,
    *,
    content: str,
    kind: MemoryKind,
    agent_id: uuid.UUID | None,
    source: dict[str, Any],
    expires_at: datetime | None = None,
) -> Memory:
    if agent_id is not None:
        await _check_agent(session, owner_id, agent_id)
    memory = Memory(
        owner_id=owner_id,
        agent_id=agent_id,
        kind=kind,
        content=content,
        source=source,
        expires_at=expires_at,
    )
    session.add(memory)
    await session.commit()
    await session.refresh(memory)
    return memory


async def get(session: AsyncSession, owner_id: uuid.UUID, memory_id: uuid.UUID) -> Memory:
    memory = await session.scalar(
        select(Memory).where(Memory.id == memory_id, Memory.owner_id == owner_id)
    )
    if memory is None:
        raise NotFoundError("Memory not found")
    return memory


async def update(session: AsyncSession, memory: Memory, changes: dict[str, Any]) -> Memory:
    for field, value in changes.items():
        setattr(memory, field, value)
    await session.commit()
    await session.refresh(memory)
    return memory


async def remove(session: AsyncSession, memory: Memory, actor_id: uuid.UUID) -> None:
    audit.record(
        session, "memory.delete", actor_id=actor_id, target_type="memory", target_id=memory.id
    )
    await session.delete(memory)
    await session.commit()


async def purge_expired(session: AsyncSession) -> int:
    result = await session.execute(
        delete(Memory).where(Memory.expires_at.is_not(None), Memory.expires_at <= utcnow())
    )
    await session.commit()
    return int(getattr(result, "rowcount", 0) or 0)
