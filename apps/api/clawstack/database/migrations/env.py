from alembic import context
from sqlalchemy import create_engine, pool

from clawstack.config.secrets import SecretStore
from clawstack.config.settings import load_settings
from clawstack.database.registry import Base
from clawstack.database.session import database_url

config = context.config


def _url() -> str:
    explicit = config.attributes.get("database_url")
    if explicit:
        return str(explicit)
    settings = load_settings()
    secrets = SecretStore(settings.secrets, settings.secrets_dir)
    return database_url(settings.database, secrets).render_as_string(hide_password=False)


def run_migrations() -> None:
    engine = create_engine(_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=Base.metadata,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    raise SystemExit("Offline migrations are not supported; run against a database.")
run_migrations()
