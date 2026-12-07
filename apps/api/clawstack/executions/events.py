"""Live notifications over PostgreSQL LISTEN/NOTIFY.

The database stays the source of truth: persisted trace events are announced
by sequence number and readers load them from ``execution_events``. Streaming
text deltas are ephemeral and only travel through notifications.
"""

import json
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import psycopg
from psycopg import sql
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

QUEUE_CHANNEL = "clawstack_queue"
CANCEL_CHANNEL = "clawstack_cancel"
MAX_PAYLOAD_CHARS = 7000


def execution_channel(execution_id: uuid.UUID) -> str:
    return f"exec_{execution_id.hex}"


async def notify(session: AsyncSession, channel: str, message: dict[str, Any]) -> None:
    """Send a notification. It is delivered when the session's transaction commits."""
    payload = json.dumps(message, separators=(",", ":"))
    if len(payload) > MAX_PAYLOAD_CHARS:
        raise ValueError("notification payload too large")
    await session.execute(select(func.pg_notify(channel, payload)))


class EventBus:
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    @asynccontextmanager
    async def listen(self, *channels: str) -> AsyncIterator[psycopg.AsyncConnection[Any]]:
        """A dedicated connection listening on ``channels``. Iterate
        ``conn.notifies(timeout=...)`` to receive notifications."""
        conn = await psycopg.AsyncConnection.connect(self._dsn, autocommit=True)
        try:
            for channel in channels:
                await conn.execute(sql.SQL("LISTEN {}").format(sql.Identifier(channel)))
            yield conn
        finally:
            await conn.close()
