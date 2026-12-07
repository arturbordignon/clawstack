import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from clawstack.audit.models import AuditEvent
from clawstack.observability.redaction import redact


def record(
    session: AsyncSession,
    action: str,
    *,
    actor_id: uuid.UUID | None,
    target_type: str | None = None,
    target_id: uuid.UUID | None = None,
    details: dict[str, Any] | None = None,
    client_ip: str | None = None,
) -> None:
    """Add an audit event to the session. It commits with the caller's transaction."""
    session.add(
        AuditEvent(
            actor_id=actor_id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            details=redact(details or {}),
            client_ip=client_ip,
        )
    )
