import logging
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from clawstack.audit import service as audit
from clawstack.config.settings import ProvidersSettings
from clawstack.database.base import utcnow
from clawstack.errors import ConflictError, InvalidRequestError, NotFoundError
from clawstack.observability.redaction import redact_text
from clawstack.providers.base import ModelInfo, ProviderError
from clawstack.providers.credentials import CredentialCipher
from clawstack.providers.factory import DEFAULT_BASE_URLS, ProviderFactory
from clawstack.providers.models import Provider, ProviderKind
from clawstack.providers.schemas import ModelPrice, ProviderCreate, ProviderOut, ProviderUpdate

logger = logging.getLogger(__name__)


def to_out(record: Provider) -> ProviderOut:
    return ProviderOut(
        id=record.id,
        name=record.name,
        kind=record.kind,
        base_url=record.base_url,
        has_api_key=bool(record.encrypted_api_key or record.api_key_secret),
        managed_by_config=record.managed_by_config,
        enabled=record.enabled,
        pricing={model: ModelPrice.model_validate(p) for model, p in record.pricing.items()},
        last_checked_at=record.last_checked_at,
        last_check_ok=record.last_check_ok,
        last_error=record.last_error,
        created_at=record.created_at,
    )


async def list_providers(session: AsyncSession) -> list[Provider]:
    return list(await session.scalars(select(Provider).order_by(Provider.name)))


async def get_provider(session: AsyncSession, provider_id: uuid.UUID) -> Provider:
    record = await session.get(Provider, provider_id)
    if record is None:
        raise NotFoundError("Provider not found")
    return record


async def get_provider_by_name(session: AsyncSession, name: str) -> Provider | None:
    return await session.scalar(select(Provider).where(Provider.name == name))


def _pricing(data: dict[str, Any]) -> dict[str, Any]:
    return {model: price.model_dump(mode="json") for model, price in data.items()}


async def create_provider(
    session: AsyncSession,
    data: ProviderCreate,
    cipher: CredentialCipher,
    *,
    actor_id: uuid.UUID,
    client_ip: str | None,
) -> Provider:
    if await get_provider_by_name(session, data.name):
        raise ConflictError(f"A provider named {data.name!r} already exists")
    base_url = data.base_url or DEFAULT_BASE_URLS[data.kind]
    if data.kind == ProviderKind.SCRIPTED:
        base_url = DEFAULT_BASE_URLS[ProviderKind.SCRIPTED]
    record = Provider(
        name=data.name,
        kind=data.kind,
        base_url=base_url,
        encrypted_api_key=cipher.encrypt(data.api_key) if data.api_key else None,
        enabled=data.enabled,
        pricing=_pricing(data.pricing),
    )
    session.add(record)
    await session.flush()
    audit.record(
        session,
        "provider.create",
        actor_id=actor_id,
        target_type="provider",
        target_id=record.id,
        details={"name": data.name, "kind": data.kind.value},
        client_ip=client_ip,
    )
    await session.commit()
    return record


async def update_provider(
    session: AsyncSession,
    record: Provider,
    data: ProviderUpdate,
    cipher: CredentialCipher,
    *,
    actor_id: uuid.UUID,
    client_ip: str | None,
) -> Provider:
    changes = data.model_dump(exclude_unset=True)
    if record.managed_by_config and changes.keys() - {"pricing"}:
        raise ConflictError(
            "This provider is defined in the configuration file; only pricing can change here"
        )
    if data.base_url is not None and record.kind != ProviderKind.SCRIPTED:
        record.base_url = data.base_url
    if "api_key" in changes:
        record.encrypted_api_key = cipher.encrypt(data.api_key) if data.api_key else None
    if data.enabled is not None:
        record.enabled = data.enabled
    if data.pricing is not None:
        record.pricing = _pricing(data.pricing)
    audit.record(
        session,
        "provider.update",
        actor_id=actor_id,
        target_type="provider",
        target_id=record.id,
        details={"fields": sorted(changes)},
        client_ip=client_ip,
    )
    await session.commit()
    return record


async def delete_provider(
    session: AsyncSession, record: Provider, *, actor_id: uuid.UUID, client_ip: str | None
) -> None:
    if record.managed_by_config:
        raise ConflictError("Remove this provider from the configuration file instead")
    audit.record(
        session,
        "provider.delete",
        actor_id=actor_id,
        target_type="provider",
        target_id=record.id,
        details={"name": record.name},
        client_ip=client_ip,
    )
    await session.delete(record)
    await session.commit()


async def fetch_models(record: Provider, factory: ProviderFactory) -> list[ModelInfo]:
    adapter = factory.build(record)
    try:
        return await adapter.list_models()
    finally:
        await adapter.aclose()


async def check_provider(
    session: AsyncSession, record: Provider, factory: ProviderFactory
) -> tuple[bool, int, str | None]:
    """Contact the provider, record the outcome and return (ok, model_count, error)."""
    error: str | None = None
    count = 0
    try:
        count = len(await fetch_models(record, factory))
    except ProviderError as exc:
        error = redact_text(str(exc))
    record.last_checked_at = utcnow()
    record.last_check_ok = error is None
    record.last_error = error
    await session.commit()
    return error is None, count, error


async def models_or_error(record: Provider, factory: ProviderFactory) -> list[ModelInfo]:
    if not record.enabled:
        raise InvalidRequestError("Provider is disabled")
    try:
        return await fetch_models(record, factory)
    except ProviderError as exc:
        raise InvalidRequestError(
            f"Could not list models: {redact_text(str(exc))}", details={"provider": record.name}
        ) from exc


async def sync_from_config(session: AsyncSession, config: ProvidersSettings) -> None:
    """Upsert ``[providers.*]`` entries. Entries removed from the file are disabled,
    not deleted, so agents referencing them keep their history."""
    existing = {
        p.name: p for p in await session.scalars(select(Provider).where(Provider.managed_by_config))
    }
    for name, entry in config.entries.items():
        kind = ProviderKind(entry.kind)
        base_url = entry.base_url or DEFAULT_BASE_URLS[kind]
        record = existing.pop(name, None) or await get_provider_by_name(session, name)
        if record is None:
            record = Provider(name=name, kind=kind, pricing={})
            session.add(record)
        record.kind = kind
        record.base_url = base_url.rstrip("/")
        record.api_key_secret = entry.api_key_secret
        record.encrypted_api_key = None
        record.enabled = entry.enabled
        record.managed_by_config = True
    for record in existing.values():
        record.enabled = False
        logger.info("Provider %s was removed from the configuration; disabled it", record.name)
    await session.commit()
