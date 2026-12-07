"""Starts ``clawstack serve`` as a subprocess and drives it with the Python SDK.

Covers the CLI (migrate, create-admin, serve), the embedded worker and the
public API contract as an external client sees it. Needs PostgreSQL; see
CLAWSTACK_TEST_DATABASE_URL in apps/api/tests/integration/conftest.py.
"""

import os
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import psycopg
import pytest
from psycopg import sql
from sqlalchemy.engine import make_url

from clawstack_sdk import ClawstackAPIError, Client

BASE_URL = os.environ.get(
    "CLAWSTACK_TEST_DATABASE_URL",
    "postgresql+psycopg://clawstack:clawstack-dev@127.0.0.1:5440/clawstack_test",
)
PASSWORD = "e2e-password-123"


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
        return port


def _cli(config: Path, *args: str, stdin: str | None = None) -> None:
    subprocess.run(  # noqa: S603 (fixed arguments)
        [sys.executable, "-m", "clawstack.cli", "--config", str(config), *args],
        input=stdin,
        text=True,
        check=True,
        capture_output=True,
    )


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    url = make_url(BASE_URL).set(database="clawstack_sdk_e2e")
    admin_dsn = url.set(drivername="postgresql", database="postgres").render_as_string(
        hide_password=False
    )
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS clawstack_sdk_e2e WITH (FORCE)"))
        conn.execute(sql.SQL("CREATE DATABASE clawstack_sdk_e2e"))

    root = tmp_path_factory.mktemp("server")
    port = _free_port()
    config = root / "clawstack.toml"
    config.write_text(
        f"""
[server]
port = {port}

[database]
url = "{url.render_as_string(hide_password=False)}"

[storage]
path = "{root / "data"}"

[secrets]
directories = []

[worker]
# A separate `clawstack worker` process runs executions, as in the Compose setup.
embedded = false
poll_interval_seconds = 0.2

[providers.offline]
kind = "scripted"
""",
        encoding="utf-8",
    )
    _cli(config, "migrate")
    _cli(
        config,
        "create-admin",
        "--email",
        "e2e@example.com",
        "--name",
        "E2E",
        "--password-stdin",
        stdin=PASSWORD + "\n",
    )
    log_path = root / "server.log"
    log = log_path.open("w", encoding="utf-8")
    process = subprocess.Popen(  # noqa: S603 (fixed arguments)
        [sys.executable, "-m", "clawstack.cli", "--config", str(config), "serve"],
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    worker = subprocess.Popen(  # noqa: S603 (fixed arguments)
        [sys.executable, "-m", "clawstack.cli", "--config", str(config), "worker"],
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            try:
                if httpx.get(f"{base}/readyz").status_code == 200:
                    break
            except httpx.TransportError:
                pass
            if process.poll() is not None or worker.poll() is not None:
                raise RuntimeError(log_path.read_text(encoding="utf-8"))
            time.sleep(0.2)
        else:
            raise RuntimeError("server did not become ready:\n" + log_path.read_text("utf-8"))
        yield base
    finally:
        for child in (worker, process):
            child.terminate()
            child.wait(timeout=15)
        log.close()


@pytest.fixture(scope="module")
def client(server: str) -> Iterator[Client]:
    login = httpx.post(
        f"{server}/api/v1/auth/login", json={"email": "e2e@example.com", "password": PASSWORD}
    )
    login.raise_for_status()
    token = httpx.post(
        f"{server}/api/v1/auth/tokens",
        json={"name": "sdk"},
        headers={"Authorization": f"Bearer {login.cookies['clawstack_session']}"},
    ).json()["token"]
    with Client(server, token=token) as sdk:
        yield sdk


def test_run_with_streaming(client: Client) -> None:
    provider = next(p for p in client.providers.list() if p.name == "offline")
    assert provider.managed_by_config
    assert client.providers.models(provider.id) == ["scripted-echo", "scripted-embed"]

    agent = client.agents.create(
        name="SDK agent",
        provider_id=provider.id,
        model="scripted-echo",
        tools=[{"name": "calculator"}],
    )
    execution = client.agents.run(agent.id, '/tool calculator {"expression": "17 * 23"}')
    events = list(client.executions.stream(execution.id))
    names = [e.type for e in events]
    assert names[-1] == "end"
    assert "tool_result" in names
    text = "".join(e.data["text"] for e in events if e.type == "delta")
    assert text == 'Tool calculator returned: {"result": 391}'

    done = client.executions.wait(execution.id, timeout=30, raise_on_failure=True)
    assert done.output == text
    trace = client.executions.events(execution.id)
    assert [e.seq for e in trace] == list(range(1, len(trace) + 1))

    follow_up = client.conversations.send(done.conversation_id, "thanks")
    assert client.executions.wait(follow_up.id, timeout=30).output == "Echo: thanks"
    assert len(client.conversations.messages(done.conversation_id)) == 6


def test_approvals_and_cancellation(client: Client) -> None:
    provider = client.providers.list()[0]
    agent = client.agents.create(
        name="Writer",
        provider_id=provider.id,
        model="scripted-echo",
        tools=[{"name": "file_write", "require_approval": True}],
    )
    execution = client.agents.run(agent.id, '/tool file_write {"path": "a.txt", "content": "x"}')
    paused = client.executions.wait(execution.id, timeout=30)
    assert paused.status == "awaiting_approval"
    approval = client.approvals.list(execution_id=execution.id)[0]
    client.approvals.decide(approval.id, approve=True)
    assert client.executions.wait(execution.id, timeout=30).status == "succeeded"

    second = client.agents.run(agent.id, '/tool file_write {"path": "b.txt", "content": "y"}')
    client.executions.wait(second.id, timeout=30)
    assert client.executions.cancel(second.id).status == "cancelled"
    with pytest.raises(ClawstackAPIError) as info:
        client.executions.cancel(second.id)
    assert info.value.status == 409


def test_memory_round_trip(client: Client) -> None:
    memory = client.memories.create("Deploys happen on Tuesdays", kind="fact")
    assert [m.id for m in client.memories.list(query="tuesdays")] == [memory.id]
    client.memories.delete(memory.id)
    assert client.memories.list(query="tuesdays") == []


def test_knowledge_collection_round_trip(client: Client) -> None:
    provider = next(p for p in client.providers.list() if p.kind == "scripted")
    collection = client.collections.create(
        name="Handbook", embedding_provider_id=provider.id, embedding_model="scripted-embed"
    )
    fixtures = Path(__file__).parents[2] / "apps/api/tests/fixtures/knowledge"
    document = client.collections.upload(collection.id, fixtures / "deployment-guide.md")
    ready = client.collections.wait_for_document(document.id, timeout=30)
    assert ready.status == "ready", ready.error
    hits = client.collections.search(collection.id, "can we deploy on Fridays", limit=2)
    assert "Fridays" in hits[0].text
    report = client.collections.evaluate(
        collection.id, [{"query": "rollback error rate", "expected": ["two percent"]}], limit=3
    )
    assert report["recall_at_k"] == 1.0
    assert client.collections.get(collection.id).chunk_count == ready.chunk_count


def test_schedules(client: Client, server: str) -> None:
    provider = next(p for p in client.providers.list() if p.kind == "scripted")
    agent = client.agents.create(name="Reporter", provider_id=provider.id, model="scripted-echo")
    cron = client.schedules.create(
        agent_id=agent.id,
        name="Weekly",
        input="report",
        kind="cron",
        cron="0 8 * * mon",
        timezone="Europe/Lisbon",
    )
    assert cron.next_run_at is not None
    run = client.schedules.run_now(cron.id)
    assert client.executions.wait(run.id, timeout=30).status == "succeeded"
    assert [r.id for r in client.schedules.runs(cron.id)] == [run.id]

    hook = client.schedules.create(agent_id=agent.id, name="Hook", input="event", kind="webhook")
    assert hook.webhook_path is not None
    response = httpx.post(server + hook.webhook_path, json={"id": 7})
    assert response.status_code == 202
    triggered = client.executions.get(response.json()["execution_id"])
    assert triggered.trigger["type"] == "webhook"
    client.schedules.delete(hook.id)
    assert [s.name for s in client.schedules.list()] == ["Weekly"]


def test_official_mcp_client_can_use_clawstack(client: Client, server: str) -> None:
    """The reference MCP SDK client connects over Streamable HTTP with a bearer token,
    the way Claude Code, Claude Desktop and Codex do, and uses the tools."""
    import anyio
    import httpx2
    from mcp import Client as McpClient
    from mcp.client.streamable_http import streamable_http_client

    provider = next(p for p in client.providers.list() if p.kind == "scripted")
    client.agents.create(name="MCP helper", provider_id=provider.id, model="scripted-echo")
    token = client._http.headers["Authorization"].removeprefix("Bearer ")

    async def scenario() -> dict[str, Any]:
        http = httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=60)
        async with (
            http,
            McpClient(streamable_http_client(f"{server}/mcp", http_client=http)) as mcp,
        ):
            tools = await mcp.list_tools()
            saved = await mcp.call_tool("save_memory", {"content": "Ships on Thursdays"})
            ran = await mcp.call_tool(
                "run_agent", {"agent": "MCP helper", "input": "ping", "wait_seconds": 30}
            )
            return {"tools": sorted(t.name for t in tools.tools), "saved": saved, "ran": ran}

    result = anyio.run(scenario)
    assert "run_agent" in result["tools"] and "search_knowledge" in result["tools"]
    ran = result["ran"]
    assert not ran.is_error
    assert ran.structured_content["output"] == "Echo: ping"
    assert [m.content for m in client.memories.list(query="thursdays")] == ["Ships on Thursdays"]
