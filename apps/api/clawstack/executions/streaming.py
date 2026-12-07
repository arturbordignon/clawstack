"""Server-Sent Events for one execution.

Replays persisted events after the client's cursor (``Last-Event-ID`` or
``after_seq``), then follows live notifications. Persisted events carry their
sequence number as the SSE id; text deltas have no id and are not replayed.
The stream ends when the run finishes or pauses for approval.
"""

import json
import uuid
from collections.abc import AsyncIterator

from fastapi import Request

from clawstack.executions import service
from clawstack.executions.events import execution_channel
from clawstack.executions.models import Execution, ExecutionEvent, ExecutionStatus
from clawstack.executions.schemas import EventOut
from clawstack.state import AppState

_STOP_EVENTS = frozenset({"execution_finished", "execution_paused"})
_IDLE_TIMEOUT = 2.0
_KEEPALIVE_EVERY = 15.0


def _format(event: ExecutionEvent) -> str:
    data = EventOut.model_validate(event).model_dump_json()
    return f"id: {event.seq}\nevent: {event.type}\ndata: {data}\n\n"


async def stream_events(
    state: AppState, execution_id: uuid.UUID, after_seq: int, request: Request
) -> AsyncIterator[str]:
    last_seq = after_seq
    idle = 0.0

    async def drain() -> tuple[list[str], bool]:
        nonlocal last_seq
        async with state.sessions() as db:
            events = await service.list_events(db, execution_id, last_seq)
            execution = await db.get_one(Execution, execution_id)
        chunks = [_format(e) for e in events]
        done = any(e.type in _STOP_EVENTS for e in events)
        if events:
            last_seq = events[-1].seq
        if not done and execution.status not in (ExecutionStatus.QUEUED, ExecutionStatus.RUNNING):
            # Stopped before this stream began, or its stop event predates the cursor.
            done = True
        return chunks, done

    async with state.events.listen(execution_channel(execution_id)) as conn:
        chunks, done = await drain()
        for chunk in chunks:
            yield chunk
        if done:
            yield "event: end\ndata: {}\n\n"
            return
        while True:
            received = False
            async for note in conn.notifies(timeout=_IDLE_TIMEOUT, stop_after=20):
                received = True
                message = json.loads(note.payload)
                if message.get("kind") == "delta":
                    data = json.dumps({"iteration": message["iteration"], "text": message["text"]})
                    yield f"event: delta\ndata: {data}\n\n"
                    continue
                chunks, done = await drain()
                for chunk in chunks:
                    yield chunk
                if done:
                    yield "event: end\ndata: {}\n\n"
                    return
            if await request.is_disconnected():
                return
            if not received:
                # Catch events whose notification arrived before LISTEN started.
                chunks, done = await drain()
                for chunk in chunks:
                    yield chunk
                if done:
                    yield "event: end\ndata: {}\n\n"
                    return
                idle += _IDLE_TIMEOUT
                if idle >= _KEEPALIVE_EVERY:
                    idle = 0.0
                    yield ": keepalive\n\n"
            else:
                idle = 0.0
