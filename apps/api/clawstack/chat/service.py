import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from clawstack.agents.models import Agent
from clawstack.chat.models import Conversation, Message
from clawstack.errors import NotFoundError


async def create_conversation(session: AsyncSession, agent: Agent, title: str) -> Conversation:
    conversation = Conversation(owner_id=agent.owner_id, agent_id=agent.id, title=title[:200])
    session.add(conversation)
    await session.flush()
    return conversation


async def list_conversations(
    session: AsyncSession, owner_id: uuid.UUID, agent_id: uuid.UUID | None, limit: int
) -> list[Conversation]:
    query = select(Conversation).where(Conversation.owner_id == owner_id)
    if agent_id is not None:
        query = query.where(Conversation.agent_id == agent_id)
    query = query.order_by(Conversation.updated_at.desc()).limit(limit)
    return list(await session.scalars(query))


async def get_conversation(
    session: AsyncSession, owner_id: uuid.UUID, conversation_id: uuid.UUID
) -> Conversation:
    conversation = await session.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id, Conversation.owner_id == owner_id
        )
    )
    if conversation is None:
        raise NotFoundError("Conversation not found")
    return conversation


async def list_messages(session: AsyncSession, conversation_id: uuid.UUID) -> list[Message]:
    return list(
        await session.scalars(
            select(Message).where(Message.conversation_id == conversation_id).order_by(Message.seq)
        )
    )


async def append_message(
    session: AsyncSession, conversation_id: uuid.UUID, **fields: Any
) -> Message:
    """Append a message. Callers ensure one active execution per conversation, so
    sequence numbers do not race."""
    last = await session.scalar(
        select(func.max(Message.seq)).where(Message.conversation_id == conversation_id)
    )
    message = Message(conversation_id=conversation_id, seq=(last or 0) + 1, **fields)
    session.add(message)
    await session.flush()
    return message
