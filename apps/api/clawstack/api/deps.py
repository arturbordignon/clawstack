from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from clawstack.auth import service as auth_service
from clawstack.auth.models import AuthToken, Role, TokenKind, User
from clawstack.errors import AuthenticationError, PermissionDeniedError
from clawstack.state import AppState

SESSION_COOKIE = "clawstack_session"
CSRF_HEADER = "x-clawstack-client"
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def get_state(request: Request) -> AppState:
    state: AppState = request.app.state.clawstack
    return state


State = Annotated[AppState, Depends(get_state)]


async def get_session(state: State) -> AsyncIterator[AsyncSession]:
    async with state.sessions() as session:
        yield session


DbSession = Annotated[AsyncSession, Depends(get_session)]


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def bearer_token(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    scheme, _, value = header.partition(" ")
    if scheme.lower() == "bearer" and value:
        return value.strip()
    return None


async def authenticate(request: Request, session: DbSession) -> tuple[User, AuthToken]:
    token = bearer_token(request)
    via_cookie = False
    if token is None:
        token = request.cookies.get(SESSION_COOKIE)
        via_cookie = True
    if not token:
        raise AuthenticationError("Authentication required")
    user, record = await auth_service.authenticate(session, token)
    # Cookie-authenticated writes must carry a custom header. Browsers only send
    # one cross-origin after a CORS preflight, which blocks CSRF.
    if via_cookie and request.method not in _SAFE_METHODS and CSRF_HEADER not in request.headers:
        raise PermissionDeniedError(f"Missing {CSRF_HEADER} header")
    if via_cookie and record.kind != TokenKind.SESSION:
        raise AuthenticationError("Invalid session")
    request.state.user_id = user.id
    return user, record


Authenticated = Annotated[tuple[User, AuthToken], Depends(authenticate)]


async def current_user(auth: Authenticated) -> User:
    return auth[0]


CurrentUser = Annotated[User, Depends(current_user)]


async def require_admin(user: CurrentUser) -> User:
    if user.role != Role.ADMIN:
        raise PermissionDeniedError("Administrator role required")
    return user


AdminUser = Annotated[User, Depends(require_admin)]
