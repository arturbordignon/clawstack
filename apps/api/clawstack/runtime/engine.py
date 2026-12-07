"""The bounded agent loop.

One call to :meth:`ExecutionEngine.run` advances a claimed execution until it
finishes, fails, hits a limit, or pauses for a human approval. A paused run is
queued again once every approval is decided, and the next call picks up the
unanswered tool calls from the conversation, so fresh and resumed runs share
one code path.
"""

import asyncio
import json
import logging
import random
import time
import uuid
from contextlib import aclosing
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from clawstack.chat import service as chat
from clawstack.database.fulltext import keyword_query
from clawstack.executions import service as executions
from clawstack.executions.events import QUEUE_CHANNEL, notify
from clawstack.executions.models import Approval, ApprovalStatus, Execution, ExecutionStatus
from clawstack.memory import service as memory_service
from clawstack.memory.models import Memory
from clawstack.observability.redaction import redact_text
from clawstack.providers.base import (
    ChatMessage,
    ChatProvider,
    ChatRequest,
    Finish,
    ProviderError,
    TextDelta,
    ToolCall,
    ToolCallReady,
    Usage,
)
from clawstack.providers.models import Provider
from clawstack.runtime.citations import check_citations
from clawstack.runtime.context import pending_tool_calls, system_prompt, to_chat_message
from clawstack.runtime.trace import Trace
from clawstack.state import AppState
from clawstack.tools.base import ToolContext, ToolError

logger = logging.getLogger(__name__)

MAX_MODEL_ATTEMPTS = 3
PREVIEW_CHARS = 2000


class Outcome(Exception):  # noqa: N818 (control flow, not always an error)
    """Ends a run with a non-success status."""

    def __init__(self, status: ExecutionStatus, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


@dataclass
class RunControl:
    """Set by the worker before it cancels the run's task."""

    cancel_reason: str | None = None  # "user" or "shutdown"


@dataclass
class RunStats:
    iterations: int
    tool_calls: int
    input_tokens: int
    output_tokens: int
    active_ms: int

    @classmethod
    def of(cls, execution: Execution) -> "RunStats":
        return cls(
            iterations=execution.iterations,
            tool_calls=execution.tool_call_count,
            input_tokens=execution.input_tokens,
            output_tokens=execution.output_tokens,
            active_ms=execution.active_ms,
        )

    def columns(self) -> dict[str, int]:
        return {
            "iterations": self.iterations,
            "tool_call_count": self.tool_calls,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
        }


@dataclass
class ModelResponse:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    finish_reason: str = "stop"


@dataclass(frozen=True)
class LoopResult:
    paused: bool
    output: str | None = None
    citations: dict[str, Any] | None = None


@dataclass(frozen=True)
class RunScope:
    execution_id: uuid.UUID
    owner_id: uuid.UUID
    agent_id: uuid.UUID | None
    conversation_id: uuid.UUID
    input: str
    snapshot: dict[str, Any]


def estimate_cost(pricing: dict[str, Any] | None, stats: RunStats) -> Decimal | None:
    if not pricing:
        return None
    million = Decimal(1_000_000)
    return (
        Decimal(str(pricing["input_per_million"])) * stats.input_tokens / million
        + Decimal(str(pricing["output_per_million"])) * stats.output_tokens / million
    ).quantize(Decimal("0.000001"))


class ExecutionEngine:
    def __init__(self, state: AppState) -> None:
        self._state = state

    async def run(self, execution_id: uuid.UUID, control: RunControl) -> None:
        async with self._state.sessions() as db:
            execution = await db.get(Execution, execution_id)
            if execution is None or execution.status != ExecutionStatus.RUNNING:
                return
            scope = RunScope(
                execution_id=execution.id,
                owner_id=execution.owner_id,
                agent_id=execution.agent_id,
                conversation_id=execution.conversation_id,
                input=execution.input,
                snapshot=execution.agent_snapshot,
            )
            stats = RunStats.of(execution)
        trace = Trace(self._state.sessions, execution_id)
        started = time.monotonic()
        result: LoopResult | None = None
        outcome: Outcome | None = None
        remaining = scope.snapshot["limits"]["timeout_seconds"] - stats.active_ms / 1000
        try:
            if remaining <= 0:
                raise Outcome(ExecutionStatus.TIMED_OUT, "timeout", "Run time limit reached")
            async with asyncio.timeout(remaining) as deadline:
                result = await self._loop(scope, stats, trace)
        except TimeoutError:
            if not deadline.expired():
                raise
            limit = scope.snapshot["limits"]["timeout_seconds"]
            outcome = Outcome(
                ExecutionStatus.TIMED_OUT, "timeout", f"Run exceeded its {limit}s time limit"
            )
        except Outcome as exc:
            outcome = exc
        except ProviderError as exc:
            outcome = Outcome(ExecutionStatus.FAILED, "provider_error", redact_text(str(exc)))
        except asyncio.CancelledError:
            if control.cancel_reason is None:
                raise
            task = asyncio.current_task()
            if task is not None:
                task.uncancel()
            outcome = (
                Outcome(ExecutionStatus.CANCELLED, "cancelled", "Cancelled by user")
                if control.cancel_reason == "user"
                else Outcome(
                    ExecutionStatus.FAILED,
                    "interrupted",
                    "The worker shut down during the run; it was not retried",
                )
            )
        except Exception:
            logger.exception("Execution %s failed with an internal error", execution_id)
            outcome = Outcome(
                ExecutionStatus.FAILED, "internal_error", "Internal error; see the server logs"
            )
        stats.active_ms += int((time.monotonic() - started) * 1000)
        await trace.flush()
        await self._finalize(scope, stats, result, outcome)

    async def _finalize(
        self,
        scope: RunScope,
        stats: RunStats,
        result: LoopResult | None,
        outcome: Outcome | None,
    ) -> None:
        async with self._state.sessions() as db:
            execution = await db.get_one(Execution, scope.execution_id, with_for_update=True)
            for column, value in stats.columns().items():
                setattr(execution, column, value)
            execution.active_ms = stats.active_ms
            execution.cost_estimate_usd = estimate_cost(scope.snapshot.get("pricing"), stats)
            if outcome is not None:
                await executions.finish(
                    db,
                    execution,
                    outcome.status,
                    error_code=outcome.code,
                    error_message=outcome.message,
                )
            elif result is not None and result.paused:
                await self._pause(db, execution)
            else:
                execution.output = result.output if result else None
                if result is not None and result.citations is not None:
                    execution.citations = result.citations
                    await executions.append_event(db, execution.id, "citations", result.citations)
                await executions.finish(db, execution, ExecutionStatus.SUCCEEDED)
            await db.commit()

    @staticmethod
    async def _pause(db: AsyncSession, execution: Execution) -> None:
        execution.worker_id = None
        execution.lease_expires_at = None
        pending = await db.scalar(
            select(func.count())
            .select_from(Approval)
            .where(
                Approval.execution_id == execution.id,
                Approval.status == ApprovalStatus.PENDING,
            )
        )
        if pending:
            execution.status = ExecutionStatus.AWAITING_APPROVAL
            await executions.append_event(
                db, execution.id, "execution_paused", {"pending_approvals": pending}
            )
        else:
            # Every approval was decided while this run was still pausing.
            execution.status = ExecutionStatus.QUEUED
            execution.queued_at = func.now()
            await notify(db, QUEUE_CHANNEL, {"execution_id": str(execution.id)})

    async def _loop(self, scope: RunScope, stats: RunStats, trace: Trace) -> LoopResult:
        snapshot = scope.snapshot
        limits = snapshot["limits"]
        tools_by_name = {t["name"]: t for t in snapshot["tools"]}
        specs = [self._state.tools.spec(n) for n in tools_by_name if n in self._state.tools]
        adapter = await self._adapter(snapshot)
        try:
            async with self._state.sessions() as db:
                memories = await self._recall(db, scope, trace)
                system = ChatMessage("system", system_prompt(snapshot, memories))
                messages = await chat.list_messages(db, scope.conversation_id)
                while True:
                    pending = pending_tool_calls(messages)
                    if pending:
                        for call in pending:
                            if await self._tool_call(
                                db, scope, call, tools_by_name, stats, trace, messages
                            ):
                                return LoopResult(paused=True)
                        continue
                    if stats.iterations >= limits["max_iterations"]:
                        raise Outcome(
                            ExecutionStatus.FAILED,
                            "max_iterations",
                            f"Stopped after {limits['max_iterations']} model calls without "
                            "a final answer",
                        )
                    stats.iterations += 1
                    request = ChatRequest(
                        model=snapshot["model"],
                        messages=[system, *(to_chat_message(m) for m in messages)],
                        tools=specs,
                        temperature=snapshot["model_params"].get("temperature"),
                        max_output_tokens=snapshot["model_params"].get("max_output_tokens"),
                        response_schema=snapshot.get("response_schema"),
                    )
                    began = time.monotonic()
                    response = await self._call_model(adapter, request, trace, stats.iterations)
                    stats.input_tokens += response.input_tokens
                    stats.output_tokens += response.output_tokens
                    messages.append(
                        await chat.append_message(
                            db,
                            scope.conversation_id,
                            role="assistant",
                            content=response.text,
                            tool_calls=[
                                {"id": c.id, "name": c.name, "arguments": c.arguments}
                                for c in response.tool_calls
                            ],
                            execution_id=scope.execution_id,
                        )
                    )
                    await self._save_progress(db, scope.execution_id, stats)
                    await trace.event(
                        "model_call",
                        {
                            "iteration": stats.iterations,
                            "model": snapshot["model"],
                            "input_tokens": response.input_tokens,
                            "output_tokens": response.output_tokens,
                            "duration_ms": int((time.monotonic() - began) * 1000),
                            "finish_reason": response.finish_reason,
                            "text": response.text[:PREVIEW_CHARS],
                            "tool_calls": [c.name for c in response.tool_calls],
                        },
                    )
                    budget = limits.get("max_total_tokens")
                    if budget and stats.input_tokens + stats.output_tokens > budget:
                        raise Outcome(
                            ExecutionStatus.FAILED,
                            "budget_exceeded",
                            f"Token budget of {budget} exhausted",
                        )
                    if not response.tool_calls:
                        if not response.text.strip():
                            # Seen with small local models whose malformed tool calls the
                            # server discards. An empty answer is not a success.
                            raise Outcome(
                                ExecutionStatus.FAILED,
                                "empty_response",
                                "The model returned neither text nor a tool call",
                            )
                        _check_structured_output(snapshot, response.text)
                        return LoopResult(
                            paused=False,
                            output=response.text,
                            citations=check_citations(response.text, messages),
                        )
        finally:
            await adapter.aclose()

    async def _adapter(self, snapshot: dict[str, Any]) -> ChatProvider:
        async with self._state.sessions() as db:
            provider = await db.get(Provider, uuid.UUID(snapshot["provider_id"]))
        if provider is None or not provider.enabled:
            raise Outcome(
                ExecutionStatus.FAILED,
                "provider_unavailable",
                f"Provider {snapshot['provider_name']!r} is missing or disabled",
            )
        return self._state.providers.build(provider)

    async def _recall(self, db: AsyncSession, scope: RunScope, trace: Trace) -> list[Memory]:
        settings = scope.snapshot.get("memory") or {}
        if not settings.get("auto_recall"):
            return []
        found = await memory_service.search(
            db,
            scope.owner_id,
            agent_id=scope.agent_id,
            query=keyword_query(scope.input),
            limit=int(settings.get("recall_limit", 5)),
        )
        await trace.event(
            "memory_recall",
            {
                "count": len(found),
                "memories": [
                    {"id": str(m.id), "kind": m.kind.value, "content": m.content[:300]}
                    for m in found
                ],
            },
        )
        return found

    async def _call_model(
        self, adapter: ChatProvider, request: ChatRequest, trace: Trace, iteration: int
    ) -> ModelResponse:
        for attempt in range(1, MAX_MODEL_ATTEMPTS + 1):
            response = ModelResponse(text="")
            parts: list[str] = []
            try:
                async with aclosing(adapter.stream_chat(request)) as stream:
                    async for event in stream:
                        match event:
                            case TextDelta(text=text):
                                parts.append(text)
                                await trace.delta(text, iteration)
                            case ToolCallReady(call=call):
                                response.tool_calls.append(call)
                            case Usage(input_tokens=inp, output_tokens=out):
                                response.input_tokens += inp
                                response.output_tokens += out
                            case Finish(reason=reason):
                                response.finish_reason = reason
                response.text = "".join(parts)
                return response
            except ProviderError as exc:
                if not exc.retryable or parts or attempt == MAX_MODEL_ATTEMPTS:
                    raise
                delay = 2 ** (attempt - 1) + random.uniform(0, 0.5)  # noqa: S311
                await trace.event(
                    "model_retry",
                    {
                        "attempt": attempt,
                        "error": redact_text(str(exc)),
                        "delay_s": round(delay, 2),
                    },
                )
                await asyncio.sleep(delay)
        raise AssertionError("unreachable")

    async def _tool_call(
        self,
        db: AsyncSession,
        scope: RunScope,
        call: ToolCall,
        tools_by_name: dict[str, dict[str, Any]],
        stats: RunStats,
        trace: Trace,
        messages: list[Any],
    ) -> bool:
        """Handle one requested tool call. Returns True when the run must pause."""
        entry = tools_by_name.get(call.name)
        if entry is None or call.name not in self._state.tools:
            await trace.event(
                "tool_denied",
                {
                    "tool_call_id": call.id,
                    "tool": call.name,
                    "reason": "not enabled for this agent",
                },
            )
            messages.append(
                await self._tool_message(
                    db, scope, call, f"Tool {call.name!r} is not available to this agent.", True
                )
            )
            return False
        if entry.get("require_approval"):
            approval = await db.scalar(
                select(Approval).where(
                    Approval.execution_id == scope.execution_id,
                    Approval.tool_call_id == call.id,
                )
            )
            if approval is None:
                approval = Approval(
                    execution_id=scope.execution_id,
                    owner_id=scope.owner_id,
                    tool_call_id=call.id,
                    tool_name=call.name,
                    arguments=call.arguments,
                )
                db.add(approval)
                await db.flush()
                await db.commit()
                await trace.event(
                    "approval_requested",
                    {
                        "approval_id": str(approval.id),
                        "tool_call_id": call.id,
                        "tool": call.name,
                        "arguments": call.arguments,
                    },
                )
                return True
            if approval.status == ApprovalStatus.PENDING:
                return True
            if approval.status == ApprovalStatus.REJECTED:
                reason = f" Reason: {approval.note}" if approval.note else ""
                messages.append(
                    await self._tool_message(
                        db, scope, call, f"The user rejected this tool call.{reason}", True
                    )
                )
                await trace.event(
                    "tool_result",
                    {"tool_call_id": call.id, "tool": call.name, "ok": False, "rejected": True},
                )
                return False
        if stats.tool_calls >= scope.snapshot["limits"]["max_tool_calls"]:
            raise Outcome(
                ExecutionStatus.FAILED,
                "max_tool_calls",
                f"Tool call limit of {scope.snapshot['limits']['max_tool_calls']} reached",
            )
        stats.tool_calls += 1
        await trace.event(
            "tool_call", {"tool_call_id": call.id, "tool": call.name, "arguments": call.arguments}
        )
        context = ToolContext(
            execution_id=scope.execution_id,
            owner_id=scope.owner_id,
            agent_id=scope.agent_id,
            workspace=self._state.settings.workspaces_dir
            / str(scope.owner_id)
            / str(scope.agent_id or "unassigned"),
            settings=self._state.settings,
            sessions=self._state.sessions,
            providers=self._state.providers,
        )
        began = time.monotonic()
        try:
            content = await self._state.tools.execute(
                call.name, call.arguments, entry.get("config", {}), context
            )
            is_error = False
        except ToolError as exc:
            content = str(exc)
            is_error = True
        messages.append(await self._tool_message(db, scope, call, content, is_error))
        await self._save_progress(db, scope.execution_id, stats)
        await trace.event(
            "tool_result",
            {
                "tool_call_id": call.id,
                "tool": call.name,
                "ok": not is_error,
                "duration_ms": int((time.monotonic() - began) * 1000),
                "content": content[:PREVIEW_CHARS],
                "truncated": len(content) > PREVIEW_CHARS,
            },
        )
        return False

    @staticmethod
    async def _tool_message(
        db: AsyncSession, scope: RunScope, call: ToolCall, content: str, is_error: bool
    ) -> Any:
        message = await chat.append_message(
            db,
            scope.conversation_id,
            role="tool",
            content=content,
            tool_call_id=call.id,
            tool_name=call.name,
            is_error=is_error,
            execution_id=scope.execution_id,
        )
        await db.commit()
        return message

    @staticmethod
    async def _save_progress(db: AsyncSession, execution_id: uuid.UUID, stats: RunStats) -> None:
        await db.execute(
            update(Execution).where(Execution.id == execution_id).values(**stats.columns())
        )
        await db.commit()


def _check_structured_output(snapshot: dict[str, Any], text: str) -> None:
    if snapshot.get("response_schema") is None:
        return
    try:
        json.loads(text)
    except ValueError as exc:
        raise Outcome(
            ExecutionStatus.FAILED,
            "invalid_structured_output",
            "The model's final answer is not valid JSON",
        ) from exc
