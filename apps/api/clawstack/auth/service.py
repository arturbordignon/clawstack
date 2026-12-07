import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from clawstack.audit import service as audit
from clawstack.auth.models import AuthToken, Role, TokenKind, User
from clawstack.auth.passwords import DUMMY_HASH, hash_password, needs_rehash, verify_password
from clawstack.auth.tokens import display_prefix, generate_token, hash_token
from clawstack.database.base import utcnow
from clawstack.errors import AuthenticationError, ConflictError, NotFoundError

# Serializes first-admin creation across processes.
_SETUP_LOCK_ID = 7_310_042_001
_TOKEN_TOUCH_INTERVAL = timedelta(minutes=1)


@dataclass(frozen=True)
class IssuedToken:
    token: str
    record: AuthToken


async def user_count(session: AsyncSession) -> int:
    return int(await session.scalar(select(func.count()).select_from(User)) or 0)


async def create_first_admin(
    session: AsyncSession, *, email: str, display_name: str, password: str, client_ip: str | None
) -> User:
    await session.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": _SETUP_LOCK_ID})
    if await user_count(session) > 0:
        raise ConflictError("Setup is already complete")
    user = await _insert_user(session, email, display_name, password, Role.ADMIN)
    audit.record(
        session,
        "auth.setup",
        actor_id=user.id,
        target_type="user",
        target_id=user.id,
        client_ip=client_ip,
    )
    await session.commit()
    return user


async def create_user(
    session: AsyncSession,
    *,
    email: str,
    display_name: str,
    password: str,
    role: Role,
    actor_id: uuid.UUID | None,
    client_ip: str | None,
) -> User:
    user = await _insert_user(session, email, display_name, password, role)
    audit.record(
        session,
        "user.create",
        actor_id=actor_id or user.id,
        target_type="user",
        target_id=user.id,
        details={"role": role.value},
        client_ip=client_ip,
    )
    await session.commit()
    return user


async def _insert_user(
    session: AsyncSession, email: str, display_name: str, password: str, role: Role
) -> User:
    if await session.scalar(select(User.id).where(User.email == email)):
        raise ConflictError("A user with this email already exists")
    user = User(
        email=email, display_name=display_name, password_hash=hash_password(password), role=role
    )
    session.add(user)
    await session.flush()
    return user


async def login(
    session: AsyncSession, *, email: str, password: str, ttl: timedelta, client_ip: str | None
) -> IssuedToken:
    user = await session.scalar(select(User).where(User.email == email))
    if user is None:
        verify_password(DUMMY_HASH, password)
        raise AuthenticationError("Invalid email or password")
    if not verify_password(user.password_hash, password) or not user.is_active:
        audit.record(session, "auth.login_failed", actor_id=user.id, client_ip=client_ip)
        await session.commit()
        raise AuthenticationError("Invalid email or password")
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    issued = _issue(session, user.id, TokenKind.SESSION, "web session", utcnow() + ttl)
    audit.record(session, "auth.login", actor_id=user.id, client_ip=client_ip)
    await session.commit()
    return issued


def _issue(
    session: AsyncSession,
    user_id: uuid.UUID,
    kind: TokenKind,
    name: str,
    expires_at: datetime | None,
) -> IssuedToken:
    token = generate_token()
    record = AuthToken(
        user_id=user_id,
        kind=kind,
        name=name,
        token_hash=hash_token(token),
        prefix=display_prefix(token),
        created_at=utcnow(),
        expires_at=expires_at,
    )
    session.add(record)
    return IssuedToken(token=token, record=record)


async def authenticate(session: AsyncSession, token: str) -> tuple[User, AuthToken]:
    row = (
        await session.execute(
            select(User, AuthToken)
            .join(AuthToken, AuthToken.user_id == User.id)
            .where(AuthToken.token_hash == hash_token(token))
        )
    ).first()
    if row is None:
        raise AuthenticationError("Invalid or expired credentials")
    user, record = row
    now = utcnow()
    if (
        record.revoked_at is not None
        or (record.expires_at is not None and record.expires_at <= now)
        or not user.is_active
    ):
        raise AuthenticationError("Invalid or expired credentials")
    if record.last_used_at is None or now - record.last_used_at > _TOKEN_TOUCH_INTERVAL:
        await session.execute(
            update(AuthToken).where(AuthToken.id == record.id).values(last_used_at=now)
        )
        await session.commit()
    return user, record


async def revoke_token_record(session: AsyncSession, record_id: uuid.UUID) -> None:
    await session.execute(
        update(AuthToken).where(AuthToken.id == record_id).values(revoked_at=utcnow())
    )
    await session.commit()


async def create_api_token(
    session: AsyncSession, user: User, name: str, expires_in_days: int | None, client_ip: str | None
) -> IssuedToken:
    expires_at = utcnow() + timedelta(days=expires_in_days) if expires_in_days else None
    issued = _issue(session, user.id, TokenKind.API, name, expires_at)
    await session.flush()
    audit.record(
        session,
        "token.create",
        actor_id=user.id,
        target_type="token",
        target_id=issued.record.id,
        details={"name": name},
        client_ip=client_ip,
    )
    await session.commit()
    return issued


async def list_api_tokens(session: AsyncSession, user_id: uuid.UUID) -> list[AuthToken]:
    result = await session.scalars(
        select(AuthToken)
        .where(
            AuthToken.user_id == user_id,
            AuthToken.kind == TokenKind.API,
            AuthToken.revoked_at.is_(None),
        )
        .order_by(AuthToken.created_at.desc())
    )
    return list(result)


async def revoke_api_token(
    session: AsyncSession, user: User, token_id: uuid.UUID, client_ip: str | None
) -> None:
    record = await session.scalar(
        select(AuthToken).where(
            AuthToken.id == token_id,
            AuthToken.user_id == user.id,
            AuthToken.kind == TokenKind.API,
            AuthToken.revoked_at.is_(None),
        )
    )
    if record is None:
        raise NotFoundError("Token not found")
    record.revoked_at = utcnow()
    audit.record(
        session,
        "token.revoke",
        actor_id=user.id,
        target_type="token",
        target_id=token_id,
        client_ip=client_ip,
    )
    await session.commit()


async def change_password(
    session: AsyncSession, user: User, current: str, new: str, client_ip: str | None
) -> None:
    if not verify_password(user.password_hash, current):
        raise AuthenticationError("Current password is incorrect")
    user.password_hash = hash_password(new)
    # Sign out every other session; API tokens stay valid.
    await session.execute(
        update(AuthToken)
        .where(
            AuthToken.user_id == user.id,
            AuthToken.kind == TokenKind.SESSION,
            AuthToken.revoked_at.is_(None),
        )
        .values(revoked_at=utcnow())
    )
    audit.record(session, "auth.password_change", actor_id=user.id, client_ip=client_ip)
    await session.commit()


async def list_users(session: AsyncSession) -> list[User]:
    return list(await session.scalars(select(User).order_by(User.created_at)))


async def update_user(
    session: AsyncSession,
    actor: User,
    user_id: uuid.UUID,
    *,
    display_name: str | None,
    role: Role | None,
    is_active: bool | None,
    client_ip: str | None,
) -> User:
    user = await session.get(User, user_id)
    if user is None:
        raise NotFoundError("User not found")
    if user.id == actor.id and (role == Role.MEMBER or is_active is False):
        raise ConflictError("Administrators cannot demote or deactivate themselves")
    changes: dict[str, object] = {}
    if display_name is not None:
        user.display_name = display_name
        changes["display_name"] = display_name
    if role is not None:
        user.role = role
        changes["role"] = role.value
    if is_active is not None:
        user.is_active = is_active
        changes["is_active"] = is_active
    audit.record(
        session,
        "user.update",
        actor_id=actor.id,
        target_type="user",
        target_id=user.id,
        details=changes,
        client_ip=client_ip,
    )
    await session.commit()
    return user
