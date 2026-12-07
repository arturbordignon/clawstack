import uuid
from datetime import timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import Date, cast, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from clawstack.agents.models import Agent, AgentStatus
from clawstack.agents.schemas import ExecutionLimits
from clawstack.agents.service import effective_limits
from clawstack.audit import service as audit
from clawstack.chat import service as chat
from clawstack.chat.models import Conversation
from clawstack.config.settings import AgentSettings
from clawstack.database.base import utcnow
from clawstack.errors import ConflictError, InvalidRequestError, LimitExceededError, NotFoundError
from clawstack.executions.events import (
    CANCEL_CHANNEL,
    QUEUE_CHANNEL,
    execution_channel,
    notify,
)
from clawstack.executions.models import (
    TERMINAL_STATUSES,
    Approval,
    ApprovalStatus,
    Execution,
    ExecutionEvent,
    ExecutionStatus,
)
from clawstack.executions.schemas import UsageBucket, UsageReport
from clawstack.providers.models import Provider

ACTIVE_STATUSES = (
    ExecutionStatus.QUEUED,
    ExecutionStatus.RUNNING,
    ExecutionStatus.AWAITING_APPROVAL,
)


def snapshot_agent(agent: Agent, provider: Provider, settings: AgentSettings) -> dict[str, Any]:
    """The agent definition a run uses. Later edits to the agent do not affect it."""
    limits = effective_limits(ExecutionLimits.model_validate(agent.limits), settings)
    return {
        "agent_id": str(agent.id),
        "name": agent.name,
        "instructions": agent.instructions,
        "personality": agent.personality,
        "goals": list(agent.goals),
        "provider_id": str(provider.id),
        "provider_name": provider.name,
        "model": agent.model,
        "model_params": dict(agent.model_params),
        "response_schema": agent.response_schema,
        "tools": [dict(t) for t in agent.tools],
        "memory": dict(agent.memory),
        "limits": {
            "max_iterations": limits.max_iterations,
            "timeout_seconds": limits.timeout_seconds,
            "max_tool_calls": limits.max_tool_calls,
            "max_total_tokens": limits.max_total_tokens,
        },
        "pricing": provider.pricing.get(agent.model),
    }


async def start_execution(
    session: AsyncSession,
    agent: Agent,
    *,
    text: str,
    conversation: Conversation | None,
    settings: AgentSettings,
    trigger: dict[str, Any] | None = None,
) -> Execution:
    if agent.status != AgentStatus.ACTIVE:
        raise ConflictError("Archived agents cannot run")
    if agent.provider_id is None:
        raise InvalidRequestError("The agent has no provider; choose one before running it")
    provider = await session.get(Provider, agent.provider_id)
    if provider is None or not provider.enabled:
        raise InvalidRequestError("The agent's provider is missing or disabled")
    queued = await session.scalar(
        select(func.count())
        .select_from(Execution)
        .where(Execution.owner_id == agent.owner_id, Execution.status.in_(ACTIVE_STATUSES))
    )
    if (queued or 0) >= settings.max_queued_runs_per_user:
        raise LimitExceededError(f"You already have {queued} active runs; wait for some to finish")
    if conversation is None:
        conversation = await chat.create_conversation(session, agent, title=text[:80])
    else:
        if conversation.agent_id != agent.id:
            raise InvalidRequestError("The conversation belongs to a different agent")
        busy = await session.scalar(
            select(Execution.id).where(
                Execution.conversation_id == conversation.id,
                Execution.status.in_(ACTIVE_STATUSES),
            )
        )
        if busy is not None:
            raise ConflictError("This conversation already has an active run")
        conversation.updated_at = utcnow()

    snapshot = snapshot_agent(agent, provider, settings)
    execution = Execution(
        owner_id=agent.owner_id,
        agent_id=agent.id,
        conversation_id=conversation.id,
        input=text,
        agent_snapshot=snapshot,
        provider_name=provider.name,
        model=agent.model,
        trigger=trigger or {"type": "api"},
        queued_at=utcnow(),
    )
    session.add(execution)
    await session.flush()
    await chat.append_message(
        session, conversation.id, role="user", content=text, execution_id=execution.id
    )
    session.add(
        ExecutionEvent(
            execution_id=execution.id,
            seq=1,
            type="execution_queued",
            payload={"input": text[:2000], "model": agent.model, "provider": provider.name},
        )
    )
    await notify(session, QUEUE_CHANNEL, {"execution_id": str(execution.id)})
    await session.commit()
    return execution


async def get_execution(
    session: AsyncSession, owner_id: uuid.UUID, execution_id: uuid.UUID
) -> Execution:
    execution = await session.scalar(
        select(Execution).where(Execution.id == execution_id, Execution.owner_id == owner_id)
    )
    if execution is None:
        raise NotFoundError("Execution not found")
    return execution


async def list_executions(
    session: AsyncSession,
    owner_id: uuid.UUID,
    *,
    agent_id: uuid.UUID | None,
    status: ExecutionStatus | None,
    limit: int,
    offset: int,
    schedule_id: uuid.UUID | None = None,
) -> list[Execution]:
    query = select(Execution).where(Execution.owner_id == owner_id)
    if schedule_id is not None:
        query = query.where(Execution.trigger["schedule_id"].astext == str(schedule_id))
    if agent_id is not None:
        query = query.where(Execution.agent_id == agent_id)
    if status is not None:
        query = query.where(Execution.status == status)
    query = query.order_by(Execution.queued_at.desc()).limit(limit).offset(offset)
    return list(await session.scalars(query))


async def list_events(
    session: AsyncSession, execution_id: uuid.UUID, after_seq: int = 0
) -> list[ExecutionEvent]:
    return list(
        await session.scalars(
            select(ExecutionEvent)
            .where(ExecutionEvent.execution_id == execution_id, ExecutionEvent.seq > after_seq)
            .order_by(ExecutionEvent.seq)
        )
    )


async def append_event(
    session: AsyncSession, execution_id: uuid.UUID, event_type: str, payload: dict[str, Any]
) -> int:
    """Append a trace event and announce it. Commits are left to the caller."""
    last = await session.scalar(
        select(func.max(ExecutionEvent.seq)).where(ExecutionEvent.execution_id == execution_id)
    )
    seq = (last or 0) + 1
    session.add(
        ExecutionEvent(execution_id=execution_id, seq=seq, type=event_type, payload=payload)
    )
    await session.flush()
    await notify(session, execution_channel(execution_id), {"kind": "event", "seq": seq})
    return seq


async def finish(
    session: AsyncSession,
    execution: Execution,
    status: ExecutionStatus,
    *,
    error_code: str | None = None,
    error_message: str | None = None,
) -> None:
    execution.status = status
    execution.error_code = error_code
    execution.error_message = error_message
    execution.finished_at = utcnow()
    execution.worker_id = None
    execution.lease_expires_at = None
    await append_event(
        session,
        execution.id,
        "execution_finished",
        {"status": status.value, "error_code": error_code, "error_message": error_message},
    )


async def cancel_execution(
    session: AsyncSession, execution: Execution, actor_id: uuid.UUID
) -> None:
    if execution.status in TERMINAL_STATUSES:
        raise ConflictError(f"Execution already {execution.status.value}")
    audit.record(
        session,
        "execution.cancel",
        actor_id=actor_id,
        target_type="execution",
        target_id=execution.id,
    )
    if execution.status == ExecutionStatus.RUNNING:
        # The worker running it notices the flag and stops at the next await point.
        execution.cancel_requested = True
        await notify(session, CANCEL_CHANNEL, {"execution_id": str(execution.id)})
    else:
        await session.execute(
            update(Approval)
            .where(Approval.execution_id == execution.id, Approval.status == ApprovalStatus.PENDING)
            .values(
                status=ApprovalStatus.REJECTED,
                decided_at=utcnow(),
                decided_by=actor_id,
                note="Execution cancelled",
            )
        )
        await finish(
            session,
            execution,
            ExecutionStatus.CANCELLED,
            error_code="cancelled",
            error_message="Cancelled by user",
        )
    await session.commit()


async def list_approvals(
    session: AsyncSession,
    owner_id: uuid.UUID,
    status: ApprovalStatus | None,
    execution_id: uuid.UUID | None,
) -> list[Approval]:
    query = select(Approval).where(Approval.owner_id == owner_id)
    if status is not None:
        query = query.where(Approval.status == status)
    if execution_id is not None:
        query = query.where(Approval.execution_id == execution_id)
    return list(await session.scalars(query.order_by(Approval.created_at.desc()).limit(200)))


async def decide_approval(
    session: AsyncSession,
    owner_id: uuid.UUID,
    approval_id: uuid.UUID,
    *,
    approve: bool,
    note: str | None,
) -> Approval:
    approval = await session.scalar(
        select(Approval)
        .where(Approval.id == approval_id, Approval.owner_id == owner_id)
        .with_for_update()
    )
    if approval is None:
        raise NotFoundError("Approval not found")
    if approval.status != ApprovalStatus.PENDING:
        raise ConflictError(f"Approval already {approval.status.value}")
    execution = await session.get_one(Execution, approval.execution_id, with_for_update=True)
    approval.status = ApprovalStatus.APPROVED if approve else ApprovalStatus.REJECTED
    approval.decided_by = owner_id
    approval.decided_at = utcnow()
    approval.note = note
    await append_event(
        session,
        execution.id,
        "approval_decided",
        {
            "approval_id": str(approval.id),
            "tool": approval.tool_name,
            "tool_call_id": approval.tool_call_id,
            "approved": approve,
            "note": note,
        },
    )
    audit.record(
        session,
        "approval.decide",
        actor_id=owner_id,
        target_type="approval",
        target_id=approval.id,
        details={"approved": approve},
    )
    pending = await session.scalar(
        select(func.count())
        .select_from(Approval)
        .where(Approval.execution_id == execution.id, Approval.status == ApprovalStatus.PENDING)
    )
    if execution.status == ExecutionStatus.AWAITING_APPROVAL and not pending:
        execution.status = ExecutionStatus.QUEUED
        execution.queued_at = utcnow()
        await notify(session, QUEUE_CHANNEL, {"execution_id": str(execution.id)})
    await session.commit()
    return approval


async def usage_report(session: AsyncSession, owner_id: uuid.UUID, days: int) -> UsageReport:
    since = utcnow() - timedelta(days=days)
    base = select(
        func.count(Execution.id),
        func.coalesce(func.sum(Execution.input_tokens), 0),
        func.coalesce(func.sum(Execution.output_tokens), 0),
        func.sum(Execution.cost_estimate_usd),
        func.count(Execution.cost_estimate_usd),
    ).where(Execution.owner_id == owner_id, Execution.queued_at >= since)

    async def grouped(key_column: Any) -> list[UsageBucket]:
        rows = await session.execute(
            base.add_columns(key_column.label("key")).group_by(key_column).order_by(key_column)
        )
        return [
            UsageBucket(
                key=str(row.key) if row.key is not None else "deleted",
                executions=row[0],
                input_tokens=int(row[1]),
                output_tokens=int(row[2]),
                cost_estimate_usd=Decimal(row[3]) if row[3] is not None else None,
                priced_executions=row[4],
            )
            for row in rows
        ]

    by_agent = await grouped(Execution.agent_snapshot["name"].astext)
    return UsageReport(
        days=days,
        by_day=await grouped(cast(Execution.queued_at, Date)),
        by_agent=by_agent,
        by_model=await grouped(Execution.provider_name + "/" + Execution.model),
    )
