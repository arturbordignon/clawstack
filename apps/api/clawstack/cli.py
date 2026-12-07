"""Command line entry point: ``clawstack <command>``."""

import argparse
import asyncio
import getpass
import json
import signal
import sys
from pathlib import Path

from clawstack import __version__
from clawstack.config.secrets import SecretError
from clawstack.config.settings import ConfigError, Settings, load_settings
from clawstack.errors import ClawstackError
from clawstack.observability.logging import configure_logging


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="clawstack", description="CLAWSTACK server")
    parser.add_argument("--version", action="version", version=f"clawstack {__version__}")
    parser.add_argument("--config", type=Path, help="TOML config file (default: ./clawstack.toml)")
    commands = parser.add_subparsers(dest="command", required=True)

    serve = commands.add_parser("serve", help="run the API server")
    serve.add_argument("--migrate", action="store_true", help="apply migrations before starting")
    commands.add_parser("worker", help="run a standalone execution worker")
    commands.add_parser("migrate", help="apply database migrations")
    commands.add_parser("check-config", help="validate configuration and print it")
    commands.add_parser("openapi", help="print the OpenAPI schema as JSON")
    admin = commands.add_parser("create-admin", help="create an administrator account")
    admin.add_argument("--email", required=True)
    admin.add_argument("--name", required=True)
    admin.add_argument(
        "--password-stdin", action="store_true", help="read the password from standard input"
    )

    args = parser.parse_args(argv)
    try:
        settings = load_settings(args.config)
        configure_logging(settings.logging.level, settings.logging.format)
        return _dispatch(args, settings)
    except (ConfigError, SecretError, ClawstackError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


def _dispatch(args: argparse.Namespace, settings: Settings) -> int:
    match args.command:
        case "serve":
            if args.migrate:
                _migrate(settings)
            _serve(settings)
        case "worker":
            asyncio.run(_run_worker(settings))
        case "migrate":
            _migrate(settings)
        case "check-config":
            print(settings.model_dump_json(indent=2))
        case "openapi":
            from clawstack.main import create_app

            print(json.dumps(create_app(settings).openapi(), indent=2))
        case "create-admin":
            password = (
                sys.stdin.readline().rstrip("\n")
                if args.password_stdin
                else getpass.getpass("Password: ")
            )
            asyncio.run(_create_admin(settings, args.email, args.name, password))
            print(f"Created administrator {args.email}")
    return 0


def _migrate(settings: Settings) -> None:
    from clawstack.config.secrets import SecretStore
    from clawstack.database.migrate import upgrade_to_head
    from clawstack.database.session import database_url

    secrets = SecretStore(settings.secrets, settings.secrets_dir)
    url = database_url(settings.database, secrets)
    upgrade_to_head(url.render_as_string(hide_password=False))


def _serve(settings: Settings) -> None:
    import uvicorn

    from clawstack.main import create_app

    uvicorn.run(
        create_app(settings),
        host=settings.server.host,
        port=settings.server.port,
        log_config=None,
        access_log=False,
        proxy_headers=True,
    )


async def _run_worker(settings: Settings) -> None:
    from clawstack.state import build_state
    from clawstack.worker.worker import Worker

    state = build_state(settings)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    try:
        await Worker(state).run(stop)
    finally:
        await state.aclose()


async def _create_admin(settings: Settings, email: str, name: str, password: str) -> None:
    from clawstack.auth import service
    from clawstack.auth.models import Role
    from clawstack.auth.schemas import UserCreate
    from clawstack.state import build_state

    data = UserCreate(email=email, display_name=name, password=password, role=Role.ADMIN)
    state = build_state(settings)
    try:
        async with state.sessions() as session:
            await service.create_user(
                session,
                email=data.email,
                display_name=data.display_name,
                password=data.password,
                role=Role.ADMIN,
                actor_id=None,
                client_ip=None,
            )
    finally:
        await state.aclose()


if __name__ == "__main__":
    raise SystemExit(main())
