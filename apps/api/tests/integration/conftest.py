"""Integration fixtures. They need PostgreSQL: set CLAWSTACK_TEST_DATABASE_URL or
start the development database with ``make dev-db``."""

import asyncio
import os
import time
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import httpx
import psycopg
import pytest
from psycopg import sql
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.engine import make_url

from clawstack.config.settings import Settings
from clawstack.database.migrate import upgrade_to_head
from clawstack.database.registry import Base
from clawstack.main import create_app
from clawstack.state import AppState, build_state
from clawstack.tools.base import NoConfig, Tool, ToolContext
from clawstack.tools.registry import ToolRegistry, default_registry

DEFAULT_URL = "postgresql+psycopg://clawstack:clawstack-dev@127.0.0.1:5440/clawstack_test"
TEST_URL = os.environ.get("CLAWSTACK_TEST_DATABASE_URL", DEFAULT_URL)
PASSWORD = "correct-horse-battery"
TERMINAL = {"succeeded", "failed", "cancelled", "timed_out"}


class SleepInput(BaseModel):
    seconds: float = 30


class SleepOutput(BaseModel):
    slept: float


class SleepTool(Tool[SleepInput, SleepOutput, NoConfig]):
    """Test-only tool for timeout and cancellation scenarios."""

    name = "sleep"
    description = "Sleep for a number of seconds."
    input_model = SleepInput
    output_model = SleepOutput
    config_model = NoConfig
    timeout_seconds = 60.0

    async def run(
        self, arguments: SleepInput, config: NoConfig, context: ToolContext
    ) -> SleepOutput:
        await asyncio.sleep(arguments.seconds)
        return SleepOutput(slept=arguments.seconds)


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    url = make_url(TEST_URL)
    admin_dsn = url.set(drivername="postgresql", database="postgres").render_as_string(
        hide_password=False
    )
    try:
        with psycopg.connect(admin_dsn, autocommit=True, connect_timeout=5) as conn:
            name = sql.Identifier(url.database or "clawstack_test")
            conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(name))
            conn.execute(sql.SQL("CREATE DATABASE {}").format(name))
    except psycopg.OperationalError as exc:
        pytest.fail(
            f"PostgreSQL is not reachable for integration tests ({exc}). Run `make dev-db` "
            "or set CLAWSTACK_TEST_DATABASE_URL.",
            pytrace=False,
        )
    rendered = url.render_as_string(hide_password=False)
    upgrade_to_head(rendered)
    yield rendered


@pytest.fixture
def settings(database_url: str, tmp_path: Path) -> Settings:
    return Settings(
        database={"url": database_url, "pool_size": 5},
        storage={"path": tmp_path / "data"},
        secrets={"directories": []},
        worker={"embedded": True, "poll_interval_seconds": 0.2, "lease_seconds": 30},
        agents={"max_concurrent_runs": 4},
        auth={"login_attempts_per_minute": 1000},
    )


@pytest.fixture
async def state(settings: Settings) -> AsyncIterator[AppState]:
    registry = ToolRegistry([*default_registry().all(), SleepTool()])
    app_state = build_state(settings, tools=registry)
    async with app_state.engine.begin() as conn:
        tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
        await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    yield app_state
    await app_state.aclose()


@pytest.fixture
async def app_client(settings: Settings, state: AppState) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(settings, state)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client


class Api:
    """A logged-in API client using a bearer token."""

    def __init__(self, client: httpx.AsyncClient, token: str, user: dict[str, Any]) -> None:
        self.client = client
        self.user = user
        self.headers = {"Authorization": f"Bearer {token}"}

    async def request(
        self, method: str, path: str, expect: int | None = None, **kwargs: Any
    ) -> Any:
        response = await self.client.request(
            method, f"/api/v1{path}", headers=self.headers, **kwargs
        )
        if expect is not None:
            assert response.status_code == expect, response.text
        if response.status_code == 204 or not response.content:
            return None
        if response.headers.get("content-type", "").startswith("application/json"):
            return response.json()
        return response.text

    async def get(self, path: str, expect: int = 200, **kwargs: Any) -> Any:
        return await self.request("GET", path, expect, **kwargs)

    async def post(self, path: str, json: Any = None, expect: int = 200) -> Any:
        return await self.request("POST", path, expect, json=json)

    async def patch(self, path: str, json: Any, expect: int = 200) -> Any:
        return await self.request("PATCH", path, expect, json=json)

    async def delete(self, path: str, expect: int = 204) -> Any:
        return await self.request("DELETE", path, expect)

    async def wait(
        self, execution_id: str, statuses: set[str] = TERMINAL, wait_seconds: float = 15
    ) -> dict[str, Any]:
        deadline = time.monotonic() + wait_seconds
        while True:
            execution: dict[str, Any] = await self.get(f"/executions/{execution_id}")
            if execution["status"] in statuses:
                return execution
            if time.monotonic() > deadline:
                raise AssertionError(f"execution stuck in {execution['status']}")
            await asyncio.sleep(0.1)

    async def events(self, execution_id: str) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = await self.get(f"/executions/{execution_id}/events")
        return events


async def login_api(client: httpx.AsyncClient, email: str) -> Api:
    response = await client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text
    session_token = response.cookies["clawstack_session"]
    api = Api(client, session_token, response.json()["user"])
    client.cookies.clear()
    return api


@pytest.fixture
async def admin(app_client: httpx.AsyncClient) -> Api:
    response = await app_client.post(
        "/api/v1/auth/setup",
        json={"email": "admin@example.com", "display_name": "Admin", "password": PASSWORD},
    )
    assert response.status_code == 201, response.text
    app_client.cookies.clear()
    return await login_api(app_client, "admin@example.com")


async def make_member(admin: Api, email: str) -> Api:
    await admin.post(
        "/users",
        {"email": email, "display_name": email.split("@")[0], "password": PASSWORD},
        expect=201,
    )
    return await login_api(admin.client, email)


@pytest.fixture
async def member(admin: Api) -> Api:
    return await make_member(admin, "member@example.com")


@pytest.fixture
async def scripted_provider(admin: Api) -> dict[str, Any]:
    provider: dict[str, Any] = await admin.post(
        "/providers", {"name": "scripted", "kind": "scripted"}, expect=201
    )
    return provider


async def make_agent(api: Api, provider: dict[str, Any], **overrides: Any) -> dict[str, Any]:
    body = {
        "name": "Test agent",
        "provider_id": provider["id"],
        "model": "scripted-echo",
        "instructions": "Be helpful.",
        **overrides,
    }
    agent: dict[str, Any] = await api.post("/agents", body, expect=201)
    return agent


async def run(api: Api, agent: dict[str, Any], text: str, **extra: Any) -> dict[str, Any]:
    execution: dict[str, Any] = await api.post(
        f"/agents/{agent['id']}/runs", {"input": text, **extra}, expect=202
    )
    return execution
