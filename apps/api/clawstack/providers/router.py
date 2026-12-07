import uuid

from fastapi import APIRouter, Request, status

from clawstack.api.deps import AdminUser, CurrentUser, DbSession, State, client_ip
from clawstack.providers import service
from clawstack.providers.schemas import (
    ModelOut,
    ProviderCheck,
    ProviderCreate,
    ProviderOut,
    ProviderUpdate,
)

router = APIRouter(prefix="/providers", tags=["providers"])


@router.get("", response_model=list[ProviderOut])
async def list_providers(user: CurrentUser, session: DbSession) -> list[ProviderOut]:
    return [service.to_out(p) for p in await service.list_providers(session)]


@router.post("", response_model=ProviderOut, status_code=status.HTTP_201_CREATED)
async def create_provider(
    body: ProviderCreate, admin: AdminUser, state: State, session: DbSession, request: Request
) -> ProviderOut:
    record = await service.create_provider(
        session, body, state.cipher, actor_id=admin.id, client_ip=client_ip(request)
    )
    return service.to_out(record)


@router.get("/{provider_id}", response_model=ProviderOut)
async def get_provider(
    provider_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> ProviderOut:
    return service.to_out(await service.get_provider(session, provider_id))


@router.patch("/{provider_id}", response_model=ProviderOut)
async def update_provider(
    provider_id: uuid.UUID,
    body: ProviderUpdate,
    admin: AdminUser,
    state: State,
    session: DbSession,
    request: Request,
) -> ProviderOut:
    record = await service.get_provider(session, provider_id)
    record = await service.update_provider(
        session, record, body, state.cipher, actor_id=admin.id, client_ip=client_ip(request)
    )
    return service.to_out(record)


@router.delete("/{provider_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_provider(
    provider_id: uuid.UUID, admin: AdminUser, session: DbSession, request: Request
) -> None:
    record = await service.get_provider(session, provider_id)
    await service.delete_provider(session, record, actor_id=admin.id, client_ip=client_ip(request))


@router.post("/{provider_id}/check", response_model=ProviderCheck)
async def check_provider(
    provider_id: uuid.UUID, admin: AdminUser, state: State, session: DbSession
) -> ProviderCheck:
    record = await service.get_provider(session, provider_id)
    ok, count, error = await service.check_provider(session, record, state.providers)
    return ProviderCheck(ok=ok, model_count=count, error=error)


@router.get("/{provider_id}/models", response_model=list[ModelOut])
async def list_models(
    provider_id: uuid.UUID, user: CurrentUser, state: State, session: DbSession
) -> list[ModelOut]:
    record = await service.get_provider(session, provider_id)
    models = await service.models_or_error(record, state.providers)
    return [ModelOut(id=m.id, description=m.description) for m in models]
