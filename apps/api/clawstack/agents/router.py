import uuid

from fastapi import APIRouter, status

from clawstack.agents import service
from clawstack.agents.schemas import (
    AgentCreate,
    AgentOut,
    AgentTemplate,
    AgentUpdate,
    FromTemplate,
)
from clawstack.agents.templates import TEMPLATES
from clawstack.api.deps import CurrentUser, DbSession, State

router = APIRouter(tags=["agents"])


@router.get("/agent-templates", response_model=list[AgentTemplate])
async def list_templates(user: CurrentUser) -> list[AgentTemplate]:
    return TEMPLATES


@router.get("/agents", response_model=list[AgentOut])
async def list_agents(
    user: CurrentUser, session: DbSession, include_archived: bool = False
) -> list[AgentOut]:
    agents = await service.list_agents(session, user.id, include_archived=include_archived)
    return [AgentOut.model_validate(a) for a in agents]


@router.post("/agents", response_model=AgentOut, status_code=status.HTTP_201_CREATED)
async def create_agent(
    body: AgentCreate, user: CurrentUser, state: State, session: DbSession
) -> AgentOut:
    agent = await service.create_agent(
        session, user.id, body, registry=state.tools, settings=state.settings.agents
    )
    return AgentOut.model_validate(agent)


@router.post("/agents/from-template", response_model=AgentOut, status_code=status.HTTP_201_CREATED)
async def create_from_template(
    body: FromTemplate, user: CurrentUser, state: State, session: DbSession
) -> AgentOut:
    agent = await service.create_from_template(
        session, user.id, body, registry=state.tools, settings=state.settings.agents
    )
    return AgentOut.model_validate(agent)


@router.get("/agents/{agent_id}", response_model=AgentOut)
async def get_agent(agent_id: uuid.UUID, user: CurrentUser, session: DbSession) -> AgentOut:
    return AgentOut.model_validate(await service.get_agent(session, user.id, agent_id))


@router.patch("/agents/{agent_id}", response_model=AgentOut)
async def update_agent(
    agent_id: uuid.UUID, body: AgentUpdate, user: CurrentUser, state: State, session: DbSession
) -> AgentOut:
    agent = await service.get_agent(session, user.id, agent_id)
    agent = await service.update_agent(
        session, agent, body, registry=state.tools, settings=state.settings.agents
    )
    return AgentOut.model_validate(agent)


@router.post(
    "/agents/{agent_id}/duplicate", response_model=AgentOut, status_code=status.HTTP_201_CREATED
)
async def duplicate_agent(agent_id: uuid.UUID, user: CurrentUser, session: DbSession) -> AgentOut:
    agent = await service.get_agent(session, user.id, agent_id)
    return AgentOut.model_validate(await service.duplicate_agent(session, agent))


@router.delete("/agents/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_agent(agent_id: uuid.UUID, user: CurrentUser, session: DbSession) -> None:
    """Delete an agent with its conversations and execution history. Archive it
    (``PATCH status=archived``) to keep the history."""
    agent = await service.get_agent(session, user.id, agent_id)
    await service.delete_agent(session, agent)
