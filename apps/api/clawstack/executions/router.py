import uuid
from typing import Annotated

from fastapi import APIRouter, Header, Query, Request, status
from fastapi.responses import StreamingResponse

from clawstack.agents import service as agents
from clawstack.api.deps import CurrentUser, DbSession, State
from clawstack.chat import service as chat
from clawstack.executions import service
from clawstack.executions.models import ApprovalStatus, ExecutionStatus
from clawstack.executions.schemas import (
    ApprovalDecision,
    ApprovalOut,
    ConversationCreate,
    ConversationOut,
    EventOut,
    ExecutionDetail,
    ExecutionOut,
    MessageOut,
    MessageRequest,
    RunRequest,
    UsageReport,
)
from clawstack.executions.streaming import stream_events

router = APIRouter(tags=["executions"])


@router.post(
    "/agents/{agent_id}/runs", response_model=ExecutionOut, status_code=status.HTTP_202_ACCEPTED
)
async def run_agent(
    agent_id: uuid.UUID, body: RunRequest, user: CurrentUser, state: State, session: DbSession
) -> ExecutionOut:
    """Queue a run. Follow it with ``GET /executions/{id}/stream`` or poll
    ``GET /executions/{id}``."""
    agent = await agents.get_agent(session, user.id, agent_id)
    conversation = (
        await chat.get_conversation(session, user.id, body.conversation_id)
        if body.conversation_id
        else None
    )
    execution = await service.start_execution(
        session,
        agent,
        text=body.input,
        conversation=conversation,
        settings=state.settings.agents,
        trigger={"type": "api"},
    )
    return ExecutionOut.model_validate(execution)


@router.get("/executions", response_model=list[ExecutionOut])
async def list_executions(
    user: CurrentUser,
    session: DbSession,
    agent_id: uuid.UUID | None = None,
    status: ExecutionStatus | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    schedule_id: uuid.UUID | None = None,
) -> list[ExecutionOut]:
    found = await service.list_executions(
        session,
        user.id,
        agent_id=agent_id,
        status=status,
        limit=limit,
        offset=offset,
        schedule_id=schedule_id,
    )
    return [ExecutionOut.model_validate(e) for e in found]


@router.get("/executions/{execution_id}", response_model=ExecutionDetail)
async def get_execution(
    execution_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> ExecutionDetail:
    return ExecutionDetail.model_validate(
        await service.get_execution(session, user.id, execution_id)
    )


@router.get("/executions/{execution_id}/events", response_model=list[EventOut])
async def list_events(
    execution_id: uuid.UUID,
    user: CurrentUser,
    session: DbSession,
    after_seq: int = Query(default=0, ge=0),
) -> list[EventOut]:
    await service.get_execution(session, user.id, execution_id)
    return [
        EventOut.model_validate(e)
        for e in await service.list_events(session, execution_id, after_seq)
    ]


@router.get(
    "/executions/{execution_id}/stream",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def stream_execution(
    execution_id: uuid.UUID,
    request: Request,
    user: CurrentUser,
    state: State,
    session: DbSession,
    after_seq: int = Query(default=0, ge=0),
    last_event_id: Annotated[str | None, Header()] = None,
) -> StreamingResponse:
    await service.get_execution(session, user.id, execution_id)
    await session.close()
    cursor = int(last_event_id) if last_event_id and last_event_id.isdigit() else after_seq
    return StreamingResponse(
        stream_events(state, execution_id, cursor, request),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/executions/{execution_id}/cancel", response_model=ExecutionOut)
async def cancel_execution(
    execution_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> ExecutionOut:
    execution = await service.get_execution(session, user.id, execution_id)
    await service.cancel_execution(session, execution, user.id)
    await session.refresh(execution)
    return ExecutionOut.model_validate(execution)


@router.get("/approvals", response_model=list[ApprovalOut])
async def list_approvals(
    user: CurrentUser,
    session: DbSession,
    status: ApprovalStatus | None = None,
    execution_id: uuid.UUID | None = None,
) -> list[ApprovalOut]:
    found = await service.list_approvals(session, user.id, status, execution_id)
    return [ApprovalOut.model_validate(a) for a in found]


@router.post("/approvals/{approval_id}", response_model=ApprovalOut)
async def decide_approval(
    approval_id: uuid.UUID, body: ApprovalDecision, user: CurrentUser, session: DbSession
) -> ApprovalOut:
    approval = await service.decide_approval(
        session, user.id, approval_id, approve=body.approve, note=body.note
    )
    return ApprovalOut.model_validate(approval)


@router.get("/conversations", response_model=list[ConversationOut])
async def list_conversations(
    user: CurrentUser,
    session: DbSession,
    agent_id: uuid.UUID | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> list[ConversationOut]:
    found = await chat.list_conversations(session, user.id, agent_id, limit)
    return [ConversationOut.model_validate(c) for c in found]


@router.post("/conversations", response_model=ConversationOut, status_code=status.HTTP_201_CREATED)
async def create_conversation(
    body: ConversationCreate, user: CurrentUser, session: DbSession
) -> ConversationOut:
    agent = await agents.get_agent(session, user.id, body.agent_id)
    conversation = await chat.create_conversation(session, agent, body.title)
    await session.commit()
    return ConversationOut.model_validate(conversation)


@router.get("/conversations/{conversation_id}", response_model=ConversationOut)
async def get_conversation(
    conversation_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> ConversationOut:
    return ConversationOut.model_validate(
        await chat.get_conversation(session, user.id, conversation_id)
    )


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    conversation_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> None:
    conversation = await chat.get_conversation(session, user.id, conversation_id)
    await session.delete(conversation)
    await session.commit()


@router.get("/conversations/{conversation_id}/messages", response_model=list[MessageOut])
async def list_messages(
    conversation_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> list[MessageOut]:
    conversation = await chat.get_conversation(session, user.id, conversation_id)
    return [
        MessageOut.model_validate(m) for m in await chat.list_messages(session, conversation.id)
    ]


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=ExecutionOut,
    status_code=status.HTTP_202_ACCEPTED,
)
async def send_message(
    conversation_id: uuid.UUID,
    body: MessageRequest,
    user: CurrentUser,
    state: State,
    session: DbSession,
) -> ExecutionOut:
    """Add a user message and queue a run that answers it."""
    conversation = await chat.get_conversation(session, user.id, conversation_id)
    agent = await agents.get_agent(session, user.id, conversation.agent_id)
    execution = await service.start_execution(
        session,
        agent,
        text=body.content,
        conversation=conversation,
        settings=state.settings.agents,
        trigger={"type": "chat"},
    )
    return ExecutionOut.model_validate(execution)


@router.get("/usage", response_model=UsageReport)
async def usage(
    user: CurrentUser, session: DbSession, days: int = Query(default=30, ge=1, le=365)
) -> UsageReport:
    return await service.usage_report(session, user.id, days)
