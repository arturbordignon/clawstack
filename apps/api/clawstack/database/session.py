from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from clawstack.config.secrets import SecretStore
from clawstack.config.settings import DatabaseSettings


def database_url(settings: DatabaseSettings, secrets: SecretStore) -> URL:
    url = make_url(settings.url)
    if url.drivername in ("postgresql", "postgres"):
        url = url.set(drivername="postgresql+psycopg")
    if settings.password_secret:
        url = url.set(password=secrets.require(settings.password_secret))
    return url


def libpq_dsn(url: URL) -> str:
    """Plain libpq connection string for direct psycopg connections (LISTEN/NOTIFY)."""
    return url.set(drivername="postgresql").render_as_string(hide_password=False)


def create_engine(url: URL, settings: DatabaseSettings) -> AsyncEngine:
    return create_async_engine(
        url,
        pool_size=settings.pool_size,
        max_overflow=settings.pool_size,
        pool_pre_ping=True,
        echo=settings.echo,
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)
