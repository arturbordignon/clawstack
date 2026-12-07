from typing import Any

import pytest

from tests.integration.conftest import Api, make_agent, make_member

pytestmark = pytest.mark.anyio


async def test_agent_crud(member: Api, scripted_provider: dict[str, Any]) -> None:
    agent = await make_agent(
        member,
        scripted_provider,
        goals=["Answer briefly"],
        tools=[{"name": "calculator"}, {"name": "file_write", "require_approval": True}],
        limits={"max_iterations": 5, "max_total_tokens": 5000},
    )
    assert agent["status"] == "active"
    assert agent["tools"][1] == {"name": "file_write", "require_approval": True, "config": {}}

    listed = await member.get("/agents")
    assert [a["id"] for a in listed] == [agent["id"]]

    updated = await member.patch(
        f"/agents/{agent['id']}", {"name": "Renamed", "model_params": {"temperature": 0.3}}
    )
    assert updated["name"] == "Renamed"
    assert updated["model_params"]["temperature"] == 0.3
    assert updated["goals"] == ["Answer briefly"]

    archived = await member.patch(f"/agents/{agent['id']}", {"status": "archived"})
    assert archived["status"] == "archived"
    assert await member.get("/agents") == []
    assert len(await member.get("/agents?include_archived=true")) == 1

    await member.delete(f"/agents/{agent['id']}")
    await member.get(f"/agents/{agent['id']}", expect=404)


async def test_agents_are_isolated_between_users(
    admin: Api, member: Api, scripted_provider: dict[str, Any]
) -> None:
    agent = await make_agent(member, scripted_provider)
    other = await make_member(admin, "other@example.com")
    await other.get(f"/agents/{agent['id']}", expect=404)
    await other.patch(f"/agents/{agent['id']}", {"name": "x"}, expect=404)
    await other.post(f"/agents/{agent['id']}/runs", {"input": "hi"}, expect=404)
    await admin.get(f"/agents/{agent['id']}", expect=404)
    assert await other.get("/agents") == []


async def test_invalid_tool_configuration_is_rejected(
    member: Api, scripted_provider: dict[str, Any]
) -> None:
    base = {"name": "a", "provider_id": scripted_provider["id"], "model": "m"}
    unknown = await member.post("/agents", {**base, "tools": [{"name": "shell"}]}, expect=422)
    assert "Unknown tool" in unknown["error"]["message"]
    await member.post("/agents", {**base, "tools": [{"name": "http_fetch"}]}, expect=422)
    await member.post(
        "/agents",
        {**base, "tools": [{"name": "http_fetch", "config": {"allowed_domains": ["a/b"]}}]},
        expect=422,
    )
    await member.post(
        "/agents",
        {**base, "tools": [{"name": "calculator"}, {"name": "calculator"}]},
        expect=422,
    )


async def test_limits_cannot_exceed_server_ceiling(
    member: Api, scripted_provider: dict[str, Any]
) -> None:
    base = {"name": "a", "provider_id": scripted_provider["id"], "model": "m"}
    response = await member.post(
        "/agents", {**base, "limits": {"max_iterations": 10_000}}, expect=422
    )
    assert "max_iterations" in response["error"]["message"]
    await member.post("/agents", {**base, "limits": {"timeout_seconds": 999_999}}, expect=422)


async def test_templates_and_duplicate(member: Api, scripted_provider: dict[str, Any]) -> None:
    templates = await member.get("/agent-templates")
    assert {t["id"] for t in templates} >= {"assistant", "web-researcher", "workspace-editor"}
    agent = await member.post(
        "/agents/from-template",
        {
            "template_id": "workspace-editor",
            "provider_id": scripted_provider["id"],
            "model": "scripted-echo",
        },
        expect=201,
    )
    assert agent["name"] == "Workspace editor"
    assert any(t["name"] == "file_write" and t["require_approval"] for t in agent["tools"])

    copy = await member.post(f"/agents/{agent['id']}/duplicate", expect=201)
    assert copy["id"] != agent["id"]
    assert copy["name"] == "Workspace editor (copy)"
    assert copy["tools"] == agent["tools"]


async def test_disabled_provider_cannot_be_assigned(
    admin: Api, member: Api, scripted_provider: dict[str, Any]
) -> None:
    await admin.patch(f"/providers/{scripted_provider['id']}", {"enabled": False})
    await member.post(
        "/agents",
        {"name": "a", "provider_id": scripted_provider["id"], "model": "m"},
        expect=422,
    )


async def test_tool_catalog_lists_schemas(member: Api) -> None:
    tools = {t["name"]: t for t in await member.get("/tools")}
    assert {
        "calculator",
        "current_time",
        "file_read",
        "file_write",
        "http_fetch",
        "memory_search",
        "memory_save",
    } <= set(tools)
    assert tools["http_fetch"]["risk"] == "network"
    assert "allowed_domains" in tools["http_fetch"]["config_schema"]["properties"]
    assert tools["calculator"]["input_schema"]["required"] == ["expression"]
