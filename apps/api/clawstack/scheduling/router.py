import uuid

from fastapi import APIRouter, Header, Request, status

from clawstack.api.deps import CurrentUser, DbSession, State
from clawstack.errors import InvalidRequestError, LimitExceededError, NotFoundError
from clawstack.executions.schemas import ExecutionOut
from clawstack.scheduling import service
from clawstack.scheduling.schemas import (
    ScheduleCreate,
    ScheduleCreated,
    ScheduleOut,
    ScheduleUpdate,
    TriggerResult,
    WebhookToken,
)

router = APIRouter(tags=["schedules"])


@router.get("/schedules", response_model=list[ScheduleOut])
async def list_schedules(
    user: CurrentUser, session: DbSession, agent_id: uuid.UUID | None = None
) -> list[ScheduleOut]:
    return [
        ScheduleOut.model_validate(s)
        for s in await service.list_schedules(session, user.id, agent_id)
    ]


@router.post("/schedules", response_model=ScheduleCreated, status_code=status.HTTP_201_CREATED)
async def create_schedule(
    body: ScheduleCreate, user: CurrentUser, state: State, session: DbSession
) -> ScheduleCreated:
    schedule, token = await service.create_schedule(session, user.id, body, state.settings)
    out = ScheduleOut.model_validate(schedule)
    return ScheduleCreated(
        **out.model_dump(), webhook_path=service.WEBHOOK_PREFIX + token if token else None
    )


@router.get("/schedules/{schedule_id}", response_model=ScheduleOut)
async def get_schedule(
    schedule_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> ScheduleOut:
    return ScheduleOut.model_validate(await service.get_schedule(session, user.id, schedule_id))


@router.patch("/schedules/{schedule_id}", response_model=ScheduleOut)
async def update_schedule(
    schedule_id: uuid.UUID,
    body: ScheduleUpdate,
    user: CurrentUser,
    state: State,
    session: DbSession,
) -> ScheduleOut:
    schedule = await service.get_schedule(session, user.id, schedule_id)
    schedule = await service.update_schedule(session, schedule, body, state.settings)
    return ScheduleOut.model_validate(schedule)


@router.delete("/schedules/{schedule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_schedule(schedule_id: uuid.UUID, user: CurrentUser, session: DbSession) -> None:
    await service.delete_schedule(
        session, await service.get_schedule(session, user.id, schedule_id)
    )


@router.post(
    "/schedules/{schedule_id}/run",
    response_model=ExecutionOut,
    status_code=status.HTTP_202_ACCEPTED,
)
async def run_now(
    schedule_id: uuid.UUID, user: CurrentUser, state: State, session: DbSession
) -> ExecutionOut:
    """Start a run now, outside the schedule's timing."""
    schedule = await service.get_schedule(session, user.id, schedule_id)
    execution = await service.fire(session, schedule, state.settings, trigger_type="manual")
    return ExecutionOut.model_validate(execution)


@router.post("/schedules/{schedule_id}/webhook-token", response_model=WebhookToken)
async def rotate_token(
    schedule_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> WebhookToken:
    """Replace the webhook token. The old URL stops working immediately."""
    schedule = await service.get_schedule(session, user.id, schedule_id)
    token = await service.rotate_webhook_token(session, schedule)
    return WebhookToken(webhook_path=service.WEBHOOK_PREFIX + token)


@router.post(
    "/hooks/{token}",
    response_model=TriggerResult,
    status_code=status.HTTP_202_ACCEPTED,
    openapi_extra={"security": []},
)
async def receive_webhook(
    token: str,
    request: Request,
    state: State,
    session: DbSession,
    content_type: str = Header(default="application/octet-stream"),
) -> TriggerResult:
    """Start a run of a webhook schedule. The secret token in the path authenticates
    the caller; the request body is passed to the agent as untrusted data."""
    if not state.webhook_limiter.allow(token[:16]):
        raise LimitExceededError("Too many webhook calls; slow down")
    schedule = await service.find_by_token(session, token)
    if schedule is None or not schedule.enabled:
        raise NotFoundError("Not found")
    limit = state.settings.scheduling.webhook_max_payload_bytes
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > limit:
            raise InvalidRequestError(f"Payload larger than {limit} bytes")
    payload = service.format_payload(body, content_type.lower()) if body else None
    execution = await service.fire(
        session, schedule, state.settings, trigger_type="webhook", payload=payload
    )
    return TriggerResult(execution_id=execution.id)
