import uuid
from datetime import timedelta

from fastapi import APIRouter, Request, Response, status

from clawstack.api.deps import (
    SESSION_COOKIE,
    AdminUser,
    Authenticated,
    CurrentUser,
    DbSession,
    State,
    client_ip,
)
from clawstack.auth import service
from clawstack.auth.models import Role, TokenKind, User
from clawstack.auth.schemas import (
    ApiTokenCreate,
    ApiTokenCreated,
    ApiTokenOut,
    LoginRequest,
    PasswordChange,
    RegisterRequest,
    SessionOut,
    SetupRequest,
    SetupStatus,
    UserCreate,
    UserOut,
    UserUpdate,
)
from clawstack.errors import LimitExceededError, PermissionDeniedError

router = APIRouter(tags=["auth"])


def _set_cookie(response: Response, token: str, max_age: int, secure: bool) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=max_age,
        httponly=True,
        samesite="strict",
        secure=secure,
        path="/",
    )


def _limit(state: State, request: Request) -> None:
    if not state.login_limiter.allow(client_ip(request) or "unknown"):
        raise LimitExceededError("Too many attempts. Wait a minute and try again.")


async def _start_session(
    state: State,
    session: DbSession,
    request: Request,
    response: Response,
    email: str,
    password: str,
) -> SessionOut:
    ttl = timedelta(hours=state.settings.auth.session_ttl_hours)
    issued = await service.login(
        session, email=email, password=password, ttl=ttl, client_ip=client_ip(request)
    )
    _set_cookie(
        response, issued.token, int(ttl.total_seconds()), state.settings.auth.secure_cookies
    )
    user = await session.get_one(User, issued.record.user_id)
    expires_at = issued.record.expires_at
    if expires_at is None:
        raise RuntimeError("session tokens always expire")
    return SessionOut(user=UserOut.model_validate(user), expires_at=expires_at)


@router.get("/auth/setup", response_model=SetupStatus)
async def setup_status(state: State, session: DbSession) -> SetupStatus:
    return SetupStatus(
        needs_setup=await service.user_count(session) == 0,
        registration_open=state.settings.auth.allow_registration,
    )


@router.post("/auth/setup", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
async def setup(
    body: SetupRequest, state: State, session: DbSession, request: Request, response: Response
) -> SessionOut:
    """Create the first administrator. Only allowed while no user exists."""
    _limit(state, request)
    await service.create_first_admin(
        session,
        email=body.email,
        display_name=body.display_name,
        password=body.password,
        client_ip=client_ip(request),
    )
    return await _start_session(state, session, request, response, body.email, body.password)


@router.post("/auth/register", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
async def register(
    body: RegisterRequest, state: State, session: DbSession, request: Request, response: Response
) -> SessionOut:
    if not state.settings.auth.allow_registration:
        raise PermissionDeniedError("Registration is disabled on this instance")
    _limit(state, request)
    await service.create_user(
        session,
        email=body.email,
        display_name=body.display_name,
        password=body.password,
        role=Role.MEMBER,
        actor_id=None,
        client_ip=client_ip(request),
    )
    return await _start_session(state, session, request, response, body.email, body.password)


@router.post("/auth/login", response_model=SessionOut)
async def login(
    body: LoginRequest, state: State, session: DbSession, request: Request, response: Response
) -> SessionOut:
    _limit(state, request)
    return await _start_session(state, session, request, response, body.email, body.password)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(auth: Authenticated, session: DbSession, response: Response) -> None:
    _, record = auth
    if record.kind == TokenKind.SESSION:
        await service.revoke_token_record(session, record.id)
    response.delete_cookie(SESSION_COOKIE, path="/")


@router.get("/auth/me", response_model=UserOut)
async def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)


@router.post("/auth/password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(
    body: PasswordChange, user: CurrentUser, session: DbSession, request: Request
) -> None:
    await service.change_password(
        session, user, body.current_password, body.new_password, client_ip(request)
    )


@router.get("/auth/tokens", response_model=list[ApiTokenOut])
async def list_tokens(user: CurrentUser, session: DbSession) -> list[ApiTokenOut]:
    return [ApiTokenOut.model_validate(t) for t in await service.list_api_tokens(session, user.id)]


@router.post("/auth/tokens", response_model=ApiTokenCreated, status_code=status.HTTP_201_CREATED)
async def create_token(
    body: ApiTokenCreate, user: CurrentUser, session: DbSession, request: Request
) -> ApiTokenCreated:
    issued = await service.create_api_token(
        session, user, body.name, body.expires_in_days, client_ip(request)
    )
    out = ApiTokenOut.model_validate(issued.record)
    return ApiTokenCreated(**out.model_dump(), token=issued.token)


@router.delete("/auth/tokens/{token_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_token(
    token_id: uuid.UUID, user: CurrentUser, session: DbSession, request: Request
) -> None:
    await service.revoke_api_token(session, user, token_id, client_ip(request))


@router.get("/users", response_model=list[UserOut])
async def list_users(admin: AdminUser, session: DbSession) -> list[UserOut]:
    return [UserOut.model_validate(u) for u in await service.list_users(session)]


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_user(
    body: UserCreate, admin: AdminUser, session: DbSession, request: Request
) -> UserOut:
    user = await service.create_user(
        session,
        email=body.email,
        display_name=body.display_name,
        password=body.password,
        role=body.role,
        actor_id=admin.id,
        client_ip=client_ip(request),
    )
    return UserOut.model_validate(user)


@router.patch("/users/{user_id}", response_model=UserOut)
async def update_user(
    user_id: uuid.UUID, body: UserUpdate, admin: AdminUser, session: DbSession, request: Request
) -> UserOut:
    user = await service.update_user(
        session,
        admin,
        user_id,
        display_name=body.display_name,
        role=body.role,
        is_active=body.is_active,
        client_ip=client_ip(request),
    )
    return UserOut.model_validate(user)
