"""Claims queued executions from PostgreSQL and runs them.

Semantics: each run segment executes at most once. A worker holds a lease on
the executions it runs and renews it while running. If a worker dies, its runs
are marked ``failed`` with ``worker_lost`` once the lease expires; they are not
retried automatically, because tool calls may already have had side effects.
"""

import asyncio
import contextlib
import json
import logging
import os
import socket
import uuid
from datetime import timedelta

import psycopg
from sqlalchemy import func, select, update

from clawstack.database.base import utcnow
from clawstack.executions import service as executions
from clawstack.executions.events import CANCEL_CHANNEL, QUEUE_CHANNEL
from clawstack.executions.models import Execution, ExecutionStatus
from clawstack.knowledge import ingestion
from clawstack.knowledge.service import INGEST_CHANNEL
from clawstack.memory import service as memory_service
from clawstack.runtime.engine import ExecutionEngine, RunControl
from clawstack.scheduling.service import fire_due
from clawstack.state import AppState

logger = logging.getLogger(__name__)

_HOUSEKEEPING_INTERVAL = 600.0
_RECONNECT_DELAY = 5.0


class Worker:
    def __init__(self, state: AppState, worker_id: str | None = None) -> None:
        self._state = state
        self.worker_id = worker_id or f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:6]}"
        self._engine = ExecutionEngine(state)
        self._running: dict[uuid.UUID, tuple[asyncio.Task[None], RunControl]] = {}
        self._ingesting: dict[uuid.UUID, asyncio.Task[None]] = {}
        self._ingest_capacity = state.settings.knowledge.ingestion_concurrency
        self._capacity = state.settings.agents.max_concurrent_runs
        self._lease = timedelta(seconds=state.settings.worker.lease_seconds)
        self._last_housekeeping = 0.0

    async def run(self, stop: asyncio.Event) -> None:
        logger.info("Worker %s started (capacity %d)", self.worker_id, self._capacity)
        try:
            while not stop.is_set():
                try:
                    await self._serve(stop)
                except (psycopg.OperationalError, OSError) as exc:
                    logger.warning("Worker lost its database connection (%s); retrying", exc)
                    await _wait(stop, _RECONNECT_DELAY)
        finally:
            await self._shutdown()
            logger.info("Worker %s stopped", self.worker_id)

    async def _serve(self, stop: asyncio.Event) -> None:
        poll = self._state.settings.worker.poll_interval_seconds
        async with self._state.events.listen(QUEUE_CHANNEL, CANCEL_CHANNEL, INGEST_CHANNEL) as conn:
            heartbeat = asyncio.create_task(self._heartbeat(stop))
            try:
                while not stop.is_set():
                    await self._housekeeping()
                    await self._fill()
                    async for note in conn.notifies(timeout=poll, stop_after=1):
                        if note.channel == CANCEL_CHANNEL:
                            self._cancel_local(json.loads(note.payload)["execution_id"])
            finally:
                heartbeat.cancel()
                await asyncio.gather(heartbeat, return_exceptions=True)

    async def _fill(self) -> None:
        while len(self._ingesting) < self._ingest_capacity:
            document_id = await ingestion.claim_next(self._state)
            if document_id is None:
                break
            self._ingesting[document_id] = asyncio.create_task(self._ingest_one(document_id))
        while len(self._running) < self._capacity:
            execution_id = await self._claim()
            if execution_id is None:
                return
            control = RunControl()
            task = asyncio.create_task(self._run_one(execution_id, control))
            self._running[execution_id] = (task, control)

    async def _claim(self) -> uuid.UUID | None:
        async with self._state.sessions() as db:
            candidate = (
                select(Execution.id)
                .where(Execution.status == ExecutionStatus.QUEUED)
                .order_by(Execution.queued_at)
                .limit(1)
                .with_for_update(skip_locked=True)
                .scalar_subquery()
            )
            execution_id: uuid.UUID | None = await db.scalar(
                update(Execution)
                .where(Execution.id == candidate)
                .values(
                    status=ExecutionStatus.RUNNING,
                    worker_id=self.worker_id,
                    lease_expires_at=func.now() + self._lease,
                    started_at=func.coalesce(Execution.started_at, func.now()),
                )
                .returning(Execution.id)
            )
            if execution_id is None:
                await db.rollback()
                return None
            await executions.append_event(
                db, execution_id, "execution_started", {"worker_id": self.worker_id}
            )
            await db.commit()
            return execution_id

    async def _run_one(self, execution_id: uuid.UUID, control: RunControl) -> None:
        try:
            await self._engine.run(execution_id, control)
        except Exception:
            logger.exception("Execution %s crashed outside the engine's handling", execution_id)
            await self._mark_crashed(execution_id)
        finally:
            self._running.pop(execution_id, None)

    async def _mark_crashed(self, execution_id: uuid.UUID) -> None:
        """Fail a run whose engine crashed, so it does not wait for its lease to expire."""
        try:
            async with self._state.sessions() as db:
                execution = await db.get(Execution, execution_id, with_for_update=True)
                if execution is not None and not execution.status.is_terminal:
                    await executions.finish(
                        db,
                        execution,
                        ExecutionStatus.FAILED,
                        error_code="internal_error",
                        error_message="Internal error; see the worker logs",
                    )
                    await db.commit()
        except Exception:
            logger.exception("Could not mark execution %s as failed", execution_id)

    async def _ingest_one(self, document_id: uuid.UUID) -> None:
        try:
            await ingestion.process(self._state, document_id)
        finally:
            self._ingesting.pop(document_id, None)

    def _cancel_local(self, execution_id: str) -> None:
        entry = self._running.get(uuid.UUID(execution_id))
        if entry is not None:
            task, control = entry
            control.cancel_reason = "user"
            task.cancel()

    async def _heartbeat(self, stop: asyncio.Event) -> None:
        interval = self._lease.total_seconds() / 3
        while not stop.is_set():
            await _wait(stop, interval)
            if not self._running:
                continue
            async with self._state.sessions() as db:
                rows = await db.execute(
                    update(Execution)
                    .where(
                        Execution.id.in_(list(self._running)),
                        Execution.worker_id == self.worker_id,
                    )
                    .values(lease_expires_at=func.now() + self._lease)
                    .returning(Execution.id, Execution.cancel_requested)
                )
                flagged = [row.id for row in rows if row.cancel_requested]
                await db.commit()
            for execution_id in flagged:
                self._cancel_local(str(execution_id))

    async def _housekeeping(self) -> None:
        loop_time = asyncio.get_running_loop().time()
        await self._reap_expired()
        await fire_due(self._state.sessions, self._state.settings)
        if loop_time - self._last_housekeeping >= _HOUSEKEEPING_INTERVAL:
            failed = await ingestion.fail_stale(self._state)
            if failed:
                logger.warning("Marked %d interrupted document ingestions as failed", failed)
        if loop_time - self._last_housekeeping < _HOUSEKEEPING_INTERVAL:
            return
        self._last_housekeeping = loop_time
        async with self._state.sessions() as db:
            removed = await memory_service.purge_expired(db)
        if removed:
            logger.info("Removed %d expired memories", removed)

    async def _reap_expired(self) -> None:
        async with self._state.sessions() as db:
            expired = list(
                await db.scalars(
                    select(Execution)
                    .where(
                        Execution.status == ExecutionStatus.RUNNING,
                        Execution.lease_expires_at < utcnow(),
                    )
                    .with_for_update(skip_locked=True)
                )
            )
            for execution in expired:
                logger.warning("Execution %s lost its worker %s", execution.id, execution.worker_id)
                await executions.finish(
                    db,
                    execution,
                    ExecutionStatus.FAILED,
                    error_code="worker_lost",
                    error_message="The worker running this execution stopped responding",
                )
            await db.commit()

    async def _shutdown(self) -> None:
        for task, control in list(self._running.values()):
            control.cancel_reason = "shutdown"
            task.cancel()
        for ingest in self._ingesting.values():
            ingest.cancel()
        tasks = [task for task, _ in self._running.values()] + list(self._ingesting.values())
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)


async def _wait(stop: asyncio.Event, seconds: float) -> None:
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(stop.wait(), timeout=seconds)
