"""Process-wide resources shared by the API and the worker."""

from dataclasses import dataclass

from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from clawstack.auth.rate_limit import SlidingWindowLimiter
from clawstack.config.secrets import SecretStore
from clawstack.config.settings import Settings

# Every process (API, standalone worker, CLI) needs all mappers registered so
# foreign keys between modules resolve.
from clawstack.database import registry as _registry  # noqa: F401
from clawstack.database.session import (
    create_engine,
    create_session_factory,
    database_url,
    libpq_dsn,
)
from clawstack.executions.events import EventBus
from clawstack.providers.credentials import CredentialCipher, load_or_create_encryption_key
from clawstack.providers.factory import ProviderFactory
from clawstack.tools.registry import ToolRegistry, default_registry


@dataclass
class AppState:
    settings: Settings
    secrets: SecretStore
    db_url: URL
    engine: AsyncEngine
    sessions: async_sessionmaker[AsyncSession]
    cipher: CredentialCipher
    providers: ProviderFactory
    tools: ToolRegistry
    events: EventBus
    login_limiter: SlidingWindowLimiter
    webhook_limiter: SlidingWindowLimiter

    async def aclose(self) -> None:
        await self.providers.aclose()
        await self.engine.dispose()


def build_state(settings: Settings, tools: ToolRegistry | None = None) -> AppState:
    secrets = SecretStore(settings.secrets, settings.secrets_dir)
    url = database_url(settings.database, secrets)
    engine = create_engine(url, settings.database)
    cipher = CredentialCipher(load_or_create_encryption_key(secrets))
    return AppState(
        settings=settings,
        secrets=secrets,
        db_url=url,
        engine=engine,
        sessions=create_session_factory(engine),
        cipher=cipher,
        providers=ProviderFactory(cipher, secrets),
        tools=tools or default_registry(),
        events=EventBus(libpq_dsn(url)),
        login_limiter=SlidingWindowLimiter(settings.auth.login_attempts_per_minute),
        webhook_limiter=SlidingWindowLimiter(60),
    )
