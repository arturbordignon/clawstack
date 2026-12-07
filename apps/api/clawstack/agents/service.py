import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from clawstack.agents.models import Agent, AgentStatus
from clawstack.agents.schemas import (
    AgentCreate,
    AgentFields,
    AgentTool,
    AgentUpdate,
    ExecutionLimits,
    FromTemplate,
)
from clawstack.agents.templates import get_template
from clawstack.audit import service as audit
from clawstack.config.settings import AgentSettings
from clawstack.errors import InvalidRequestError, NotFoundError
from clawstack.providers.models import Provider
from clawstack.tools.registry import ToolRegistry


@dataclass(frozen=True)
class EffectiveLimits:
    max_iterations: int
    timeout_seconds: int
    max_tool_calls: int
    max_total_tokens: int | None


def effective_limits(limits: ExecutionLimits, settings: AgentSettings) -> EffectiveLimits:
    return EffectiveLimits(
        max_iterations=limits.max_iterations or settings.default_max_iterations,
        timeout_seconds=limits.timeout_seconds or settings.default_timeout_seconds,
        max_tool_calls=limits.max_tool_calls,
        max_total_tokens=limits.max_total_tokens,
    )


def _check_limits(limits: ExecutionLimits, settings: AgentSettings) -> None:
    if limits.max_iterations and limits.max_iterations > settings.max_iterations_limit:
        raise InvalidRequestError(
            f"limits.max_iterations may not exceed {settings.max_iterations_limit}"
        )
    if limits.timeout_seconds and limits.timeout_seconds > settings.max_timeout_seconds:
        raise InvalidRequestError(
            f"limits.timeout_seconds may not exceed {settings.max_timeout_seconds}"
        )


def _validated_tools(tools: list[AgentTool], registry: ToolRegistry) -> list[dict[str, Any]]:
    result = []
    for tool in tools:
        if tool.name not in registry:
            raise InvalidRequestError(f"Unknown tool {tool.name!r}")
        try:
            config = registry.validate_config(tool.name, tool.config)
        except ValueError as exc:
            raise InvalidRequestError(str(exc)) from exc
        result.append({**tool.model_dump(mode="json"), "config": config})
    return result


async def _check_provider(session: AsyncSession, provider_id: uuid.UUID) -> None:
    provider = await session.get(Provider, provider_id)
    if provider is None:
        raise InvalidRequestError("provider_id does not name a provider")
    if not provider.enabled:
        raise InvalidRequestError(f"Provider {provider.name!r} is disabled")


def _column_values(fields: AgentFields, registry: ToolRegistry) -> dict[str, Any]:
    return {
        "description": fields.description,
        "avatar": fields.avatar,
        "instructions": fields.instructions,
        "personality": fields.personality,
        "goals": fields.goals,
        "model_params": fields.model_params.model_dump(mode="json"),
        "response_schema": fields.response_schema,
        "tools": _validated_tools(fields.tools, registry),
        "memory": fields.memory.model_dump(mode="json"),
        "limits": fields.limits.model_dump(mode="json"),
    }


async def list_agents(
    session: AsyncSession, owner_id: uuid.UUID, *, include_archived: bool = False
) -> list[Agent]:
    query = select(Agent).where(Agent.owner_id == owner_id)
    if not include_archived:
        query = query.where(Agent.status == AgentStatus.ACTIVE)
    return list(await session.scalars(query.order_by(Agent.created_at.desc())))


async def get_agent(session: AsyncSession, owner_id: uuid.UUID, agent_id: uuid.UUID) -> Agent:
    agent = await session.scalar(
        select(Agent).where(Agent.id == agent_id, Agent.owner_id == owner_id)
    )
    if agent is None:
        raise NotFoundError("Agent not found")
    return agent


async def create_agent(
    session: AsyncSession,
    owner_id: uuid.UUID,
    data: AgentCreate,
    *,
    registry: ToolRegistry,
    settings: AgentSettings,
) -> Agent:
    _check_limits(data.limits, settings)
    await _check_provider(session, data.provider_id)
    agent = Agent(
        owner_id=owner_id,
        name=data.name,
        provider_id=data.provider_id,
        model=data.model,
        **_column_values(data, registry),
    )
    session.add(agent)
    await session.flush()
    audit.record(
        session, "agent.create", actor_id=owner_id, target_type="agent", target_id=agent.id
    )
    await session.commit()
    return agent


async def update_agent(
    session: AsyncSession,
    agent: Agent,
    data: AgentUpdate,
    *,
    registry: ToolRegistry,
    settings: AgentSettings,
) -> Agent:
    changes = data.model_dump(exclude_unset=True)
    if data.limits is not None:
        _check_limits(data.limits, settings)
    if data.provider_id is not None:
        await _check_provider(session, data.provider_id)
    for field in (
        "name",
        "description",
        "avatar",
        "instructions",
        "personality",
        "goals",
        "provider_id",
        "model",
        "status",
    ):
        if field in changes and changes[field] is not None:
            setattr(agent, field, getattr(data, field))
    if "response_schema" in changes:
        agent.response_schema = data.response_schema
    if data.tools is not None:
        agent.tools = _validated_tools(data.tools, registry)
    for field in ("model_params", "memory", "limits"):
        value = getattr(data, field)
        if value is not None:
            setattr(agent, field, value.model_dump(mode="json"))
    audit.record(
        session,
        "agent.update",
        actor_id=agent.owner_id,
        target_type="agent",
        target_id=agent.id,
        details={"fields": sorted(changes)},
    )
    await session.commit()
    await session.refresh(agent)
    return agent


async def duplicate_agent(session: AsyncSession, agent: Agent) -> Agent:
    copy = Agent(
        owner_id=agent.owner_id,
        name=f"{agent.name} (copy)"[:120],
        provider_id=agent.provider_id,
        model=agent.model,
        description=agent.description,
        avatar=agent.avatar,
        instructions=agent.instructions,
        personality=agent.personality,
        goals=list(agent.goals),
        model_params=dict(agent.model_params),
        response_schema=agent.response_schema,
        tools=[dict(t) for t in agent.tools],
        memory=dict(agent.memory),
        limits=dict(agent.limits),
    )
    session.add(copy)
    await session.flush()
    audit.record(
        session,
        "agent.duplicate",
        actor_id=agent.owner_id,
        target_type="agent",
        target_id=copy.id,
        details={"source": str(agent.id)},
    )
    await session.commit()
    return copy


async def create_from_template(
    session: AsyncSession,
    owner_id: uuid.UUID,
    data: FromTemplate,
    *,
    registry: ToolRegistry,
    settings: AgentSettings,
) -> Agent:
    template = get_template(data.template_id)
    if template is None:
        raise NotFoundError(f"Unknown template {data.template_id!r}")
    create = AgentCreate(
        **template.model_dump(exclude={"id", "name", "summary"}),
        name=data.name or template.name,
        provider_id=data.provider_id,
        model=data.model,
    )
    return await create_agent(session, owner_id, create, registry=registry, settings=settings)


async def delete_agent(session: AsyncSession, agent: Agent) -> None:
    audit.record(
        session,
        "agent.delete",
        actor_id=agent.owner_id,
        target_type="agent",
        target_id=agent.id,
        details={"name": agent.name},
    )
    await session.delete(agent)
    await session.commit()
