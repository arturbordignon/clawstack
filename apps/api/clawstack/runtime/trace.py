"""Writes an execution's trace and streams text deltas to listeners."""

import time
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from clawstack.executions.events import execution_channel, notify
from clawstack.executions.service import append_event
from clawstack.observability.redaction import redact

_DELTA_FLUSH_CHARS = 200
_DELTA_FLUSH_SECONDS = 0.1
_DELTA_MAX_CHARS = 3000


class Trace:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], execution_id: uuid.UUID):
        self._sessions = sessions
        self._execution_id = execution_id
        self._channel = execution_channel(execution_id)
        self._buffer: list[str] = []
        self._buffered = 0
        self._last_flush = time.monotonic()
        self._iteration = 0

    async def event(self, event_type: str, payload: dict[str, Any]) -> None:
        await self.flush()
        async with self._sessions() as session:
            await append_event(session, self._execution_id, event_type, redact(payload))
            await session.commit()

    async def delta(self, text: str, iteration: int) -> None:
        if iteration != self._iteration:
            await self.flush()
            self._iteration = iteration
        self._buffer.append(text)
        self._buffered += len(text)
        if (
            self._buffered >= _DELTA_FLUSH_CHARS
            or time.monotonic() - self._last_flush >= _DELTA_FLUSH_SECONDS
        ):
            await self.flush()

    async def flush(self) -> None:
        if not self._buffer:
            return
        text = "".join(self._buffer)
        self._buffer.clear()
        self._buffered = 0
        self._last_flush = time.monotonic()
        async with self._sessions() as session:
            for start in range(0, len(text), _DELTA_MAX_CHARS):
                await notify(
                    session,
                    self._channel,
                    {
                        "kind": "delta",
                        "iteration": self._iteration,
                        "text": text[start : start + _DELTA_MAX_CHARS],
                    },
                )
            await session.commit()
