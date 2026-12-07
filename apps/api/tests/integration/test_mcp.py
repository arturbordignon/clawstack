from typing import Any

import pytest

from tests.integration.conftest import Api, make_agent, make_member

pytestmark = pytest.mark.anyio


async def rpc(
    api: Api,
    method: str,
    params: dict[str, Any] | None = None,
    message_id: int | None = 1,
    headers: dict[str, str] | None = None,
) -> Any:
    message: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
    if message_id is not None:
        message["id"] = message_id
    if params is not None:
        message["params"] = params
    return await api.client.post(
        "/mcp",
        json=message,
        headers={**api.headers, **(headers or {}), "Accept": "application/json, text/event-stream"},
    )


async def call(api: Api, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
    response = await rpc(api, "tools/call", {"name": tool, "arguments": arguments})
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()["result"]
    return result


async def test_requires_a_token(member: Api) -> None:
    anonymous = await member.client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert anonymous.status_code == 401
    assert anonymous.headers["www-authenticate"].startswith("Bearer")
    bad = await member.client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
        headers={"Authorization": "Bearer cs_wrongwrongwrongwrong"},
    )
    assert bad.status_code == 401


async def test_rejects_foreign_origins(member: Api) -> None:
    response = await rpc(member, "ping", headers={"Origin": "https://evil.example"})
    assert response.status_code == 403
    same = await rpc(member, "ping", headers={"Origin": "http://test"})
    assert same.status_code == 200


async def test_handshake_and_discovery_fallback(member: Api) -> None:
    init = (
        await rpc(
            member,
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "t", "version": "1"},
            },
        )
    ).json()
    assert init["result"]["protocolVersion"] == "2025-06-18"
    assert init["result"]["capabilities"] == {"tools": {"listChanged": False}}
    assert init["result"]["serverInfo"]["name"] == "clawstack"
    future = (await rpc(member, "initialize", {"protocolVersion": "2099-01-01"})).json()
    assert future["result"]["protocolVersion"] == "2025-11-25"

    notification = await rpc(member, "notifications/initialized", message_id=None)
    assert notification.status_code == 202 and notification.content == b""
    discover = (await rpc(member, "server/discover", {})).json()
    assert discover["error"]["code"] == -32601
    assert (await rpc(member, "ping")).json()["result"] == {}


async def test_malformed_messages(member: Api) -> None:
    batch = await member.client.post(
        "/mcp", json=[{"jsonrpc": "2.0", "id": 1, "method": "ping"}], headers=member.headers
    )
    assert batch.json()["error"]["code"] == -32600
    broken = await member.client.post("/mcp", content=b"{", headers=member.headers)
    assert broken.status_code == 400
    assert broken.json()["error"]["code"] == -32700
    assert (await member.client.get("/mcp", headers=member.headers)).status_code == 405


async def test_tools_list_excludes_approval_decisions(member: Api) -> None:
    tools = (await rpc(member, "tools/list")).json()["result"]["tools"]
    names = {t["name"] for t in tools}
    assert names == {
        "list_agents",
        "run_agent",
        "get_run",
        "list_collections",
        "search_knowledge",
        "search_memory",
        "save_memory",
    }
    run_agent = next(t for t in tools if t["name"] == "run_agent")
    assert run_agent["inputSchema"]["required"] == ["agent", "input"]
    assert run_agent["annotations"]["readOnlyHint"] is False


async def test_run_agent_through_mcp(member: Api, scripted_provider: dict[str, Any]) -> None:
    await make_agent(member, scripted_provider, name="Calculator", tools=[{"name": "calculator"}])
    listed = await call(member, "list_agents", {})
    assert [a["name"] for a in listed["structuredContent"]["agents"]] == ["Calculator"]

    result = await call(
        member,
        "run_agent",
        {
            "agent": "calculator",
            "input": '/tool calculator {"expression": "21 * 2"}',
            "wait_seconds": 20,
        },
    )
    run = result["structuredContent"]
    assert result["isError"] is False
    assert run["status"] == "succeeded"
    assert run["output"] == 'Tool calculator returned: {"result": 42}'
    execution = await member.get(f"/executions/{run['execution_id']}")
    assert execution["trigger"] == {"type": "mcp"}

    follow_up = await call(
        member,
        "run_agent",
        {
            "agent": "Calculator",
            "input": "thanks",
            "conversation_id": run["conversation_id"],
            "wait_seconds": 20,
        },
    )
    assert follow_up["structuredContent"]["conversation_id"] == run["conversation_id"]
    status = await call(member, "get_run", {"execution_id": run["execution_id"]})
    assert status["structuredContent"]["status"] == "succeeded"

    missing = await call(member, "run_agent", {"agent": "Nobody", "input": "hi"})
    assert missing["isError"] is True
    assert "Your agents: Calculator" in missing["content"][0]["text"]
    invalid = await call(member, "run_agent", {"agent": "Calculator"})
    assert invalid["isError"] is True and "input" in invalid["content"][0]["text"]


async def test_memory_and_knowledge_are_scoped_to_the_token_owner(
    admin: Api, member: Api, scripted_provider: dict[str, Any]
) -> None:
    saved = await call(
        member, "save_memory", {"content": "Prefers metric units", "kind": "preference"}
    )
    assert saved["structuredContent"]["saved"] is True
    found = await call(member, "search_memory", {"query": "metric"})
    assert found["structuredContent"]["memories"][0]["content"] == "Prefers metric units"
    memories = await member.get("/memories")
    assert memories[0]["source"] == {"type": "mcp"}

    other = await make_member(admin, "mcp-other@example.com")
    assert (await call(other, "search_memory", {"query": "metric"}))["structuredContent"][
        "memories"
    ] == []
    empty = await call(other, "search_knowledge", {"query": "anything"})
    assert empty["structuredContent"]["results"] == []

    collection = await member.post(
        "/collections",
        {
            "name": "Notes",
            "embedding_provider_id": scripted_provider["id"],
            "embedding_model": "scripted-embed",
        },
        expect=201,
    )
    other_search = await call(
        other, "search_knowledge", {"query": "x", "collections": [collection["id"]]}
    )
    assert other_search["isError"] is True
