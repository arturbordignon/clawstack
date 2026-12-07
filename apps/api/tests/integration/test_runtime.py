import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from clawstack.state import AppState
from tests.integration.conftest import Api, make_agent, make_member, run

pytestmark = pytest.mark.anyio


def types(events: list[dict[str, Any]]) -> list[str]:
    return [e["type"] for e in events]


async def test_simple_run_succeeds_with_trace(
    member: Api, scripted_provider: dict[str, Any]
) -> None:
    agent = await make_agent(member, scripted_provider)
    execution = await run(member, agent, "hello there")
    assert execution["status"] == "queued"
    done = await member.wait(execution["id"])
    assert done["status"] == "succeeded", done
    assert done["output"] == "Echo: hello there"
    assert done["iterations"] == 1
    assert done["input_tokens"] > 0 and done["output_tokens"] > 0
    assert done["cost_estimate_usd"] is None
    events = await member.events(execution["id"])
    assert types(events) == [
        "execution_queued",
        "execution_started",
        "model_call",
        "execution_finished",
    ]
    assert [e["seq"] for e in events] == [1, 2, 3, 4]

    messages = await member.get(f"/conversations/{done['conversation_id']}/messages")
    assert [(m["role"], m["content"]) for m in messages] == [
        ("user", "hello there"),
        ("assistant", "Echo: hello there"),
    ]


async def test_conversation_continues(member: Api, scripted_provider: dict[str, Any]) -> None:
    agent = await make_agent(member, scripted_provider)
    first = await member.wait((await run(member, agent, "one"))["id"])
    second = await member.post(
        f"/conversations/{first['conversation_id']}/messages", {"content": "two"}, expect=202
    )
    await member.wait(second["id"])
    messages = await member.get(f"/conversations/{first['conversation_id']}/messages")
    assert [m["content"] for m in messages] == ["one", "Echo: one", "two", "Echo: two"]
    conversations = await member.get(f"/conversations?agent_id={agent['id']}")
    assert len(conversations) == 1


async def test_tool_call_round_trip(member: Api, scripted_provider: dict[str, Any]) -> None:
    agent = await make_agent(member, scripted_provider, tools=[{"name": "calculator"}])
    execution = await run(member, agent, '/tool calculator {"expression": "6 * 7"}')
    done = await member.wait(execution["id"])
    assert done["status"] == "succeeded", done
    assert done["output"] == 'Tool calculator returned: {"result": 42}'
    assert done["tool_call_count"] == 1
    assert done["iterations"] == 2
    events = await member.events(execution["id"])
    assert types(events)[2:] == [
        "model_call",
        "tool_call",
        "tool_result",
        "model_call",
        "execution_finished",
    ]
    result = events[4]["payload"]
    assert result["ok"] is True and result["tool"] == "calculator"


async def test_tool_errors_are_returned_to_model(
    member: Api, scripted_provider: dict[str, Any]
) -> None:
    agent = await make_agent(member, scripted_provider, tools=[{"name": "calculator"}])
    done = await member.wait(
        (await run(member, agent, '/tool calculator {"expression": "1/0"}'))["id"]
    )
    assert done["status"] == "succeeded"
    assert "Cannot evaluate" in done["output"]


async def test_model_requesting_unknown_tool_gets_denied(
    member: Api, scripted_provider: dict[str, Any], state: AppState
) -> None:
    from clawstack.chat.models import Message

    agent = await make_agent(member, scripted_provider, tools=[{"name": "calculator"}])
    first = await member.wait((await run(member, agent, "start"))["id"])
    # Simulate a model that asked for a tool outside the agent's permissions.
    async with state.sessions() as session:
        session.add(
            Message(
                conversation_id=first["conversation_id"],
                seq=3,
                role="assistant",
                content="",
                tool_calls=[
                    {
                        "id": "rogue",
                        "name": "file_write",
                        "arguments": {"path": "x", "content": "y"},
                    }
                ],
            )
        )
        await session.commit()
    second = await member.post(
        f"/conversations/{first['conversation_id']}/messages",
        {"content": "continue"},
        expect=202,
    )
    await member.wait(second["id"])
    messages = await member.get(f"/conversations/{first['conversation_id']}/messages")
    denied = next(m for m in messages if m["tool_call_id"] == "rogue")
    assert denied["is_error"] is True
    assert "not available" in denied["content"]
    assert "tool_denied" in types(await member.events(second["id"]))


async def test_approval_flow_approve(
    member: Api, scripted_provider: dict[str, Any], settings: Any
) -> None:
    agent = await make_agent(
        member, scripted_provider, tools=[{"name": "file_write", "require_approval": True}]
    )
    execution = await run(
        member, agent, '/tool file_write {"path": "out.txt", "content": "approved text"}'
    )
    paused = await member.wait(execution["id"], {"awaiting_approval"})
    assert paused["tool_call_count"] == 0
    approvals = await member.get("/approvals?status=pending")
    assert len(approvals) == 1
    assert approvals[0]["arguments"] == {"path": "out.txt", "content": "approved text"}

    await member.post(f"/approvals/{approvals[0]['id']}", {"approve": True})
    done = await member.wait(execution["id"])
    assert done["status"] == "succeeded", done
    written = Path(settings.workspaces_dir) / member.user["id"] / agent["id"] / "out.txt"
    assert written.read_text() == "approved text"
    event_types = types(await member.events(execution["id"]))
    assert event_types.index("approval_requested") < event_types.index("execution_paused")
    assert event_types.index("approval_decided") < event_types.index("tool_result")
    await member.post(f"/approvals/{approvals[0]['id']}", {"approve": False}, expect=409)


async def test_approval_flow_reject(
    member: Api, scripted_provider: dict[str, Any], settings: Any
) -> None:
    agent = await make_agent(
        member, scripted_provider, tools=[{"name": "file_write", "require_approval": True}]
    )
    execution = await run(member, agent, '/tool file_write {"path": "no.txt", "content": "x"}')
    await member.wait(execution["id"], {"awaiting_approval"})
    approval = (await member.get(f"/approvals?execution_id={execution['id']}"))[0]
    await member.post(f"/approvals/{approval['id']}", {"approve": False, "note": "not now"})
    done = await member.wait(execution["id"])
    assert done["status"] == "succeeded"
    assert "rejected" in done["output"] and "not now" in done["output"]
    assert not (Path(settings.workspaces_dir) / member.user["id"] / agent["id"] / "no.txt").exists()


async def test_other_users_cannot_decide_approvals(
    admin: Api, member: Api, scripted_provider: dict[str, Any]
) -> None:
    agent = await make_agent(
        member, scripted_provider, tools=[{"name": "file_write", "require_approval": True}]
    )
    execution = await run(member, agent, '/tool file_write {"path": "a", "content": "b"}')
    await member.wait(execution["id"], {"awaiting_approval"})
    approval = (await member.get("/approvals"))[0]
    other = await make_member(admin, "intruder@example.com")
    await other.post(f"/approvals/{approval['id']}", {"approve": True}, expect=404)
    await other.get(f"/executions/{execution['id']}", expect=404)
    assert await other.get("/approvals") == []


async def test_cancel_while_awaiting_approval(
    member: Api, scripted_provider: dict[str, Any]
) -> None:
    agent = await make_agent(
        member, scripted_provider, tools=[{"name": "file_write", "require_approval": True}]
    )
    execution = await run(member, agent, '/tool file_write {"path": "a", "content": "b"}')
    await member.wait(execution["id"], {"awaiting_approval"})
    cancelled = await member.post(f"/executions/{execution['id']}/cancel")
    assert cancelled["status"] == "cancelled"
    approval = (await member.get(f"/approvals?execution_id={execution['id']}"))[0]
    assert approval["status"] == "rejected"
    await member.post(f"/executions/{execution['id']}/cancel", expect=409)


async def test_cancel_running_execution(member: Api, scripted_provider: dict[str, Any]) -> None:
    agent = await make_agent(member, scripted_provider, tools=[{"name": "sleep"}])
    execution = await run(member, agent, '/tool sleep {"seconds": 30}')
    await member.wait(execution["id"], {"running"})
    for _ in range(50):
        if "tool_call" in types(await member.events(execution["id"])):
            break
        await asyncio.sleep(0.05)
    await member.post(f"/executions/{execution['id']}/cancel")
    done = await member.wait(execution["id"], wait_seconds=5)
    assert done["status"] == "cancelled"
    assert done["error_code"] == "cancelled"


async def test_timeout(member: Api, scripted_provider: dict[str, Any]) -> None:
    agent = await make_agent(
        member, scripted_provider, tools=[{"name": "sleep"}], limits={"timeout_seconds": 1}
    )
    done = await member.wait((await run(member, agent, '/tool sleep {"seconds": 10}'))["id"])
    assert done["status"] == "timed_out"
    assert done["error_code"] == "timeout"
    assert done["active_ms"] >= 900


async def test_max_iterations(member: Api, scripted_provider: dict[str, Any]) -> None:
    agent = await make_agent(
        member, scripted_provider, tools=[{"name": "calculator"}], limits={"max_iterations": 1}
    )
    done = await member.wait(
        (await run(member, agent, '/tool calculator {"expression": "1+1"}'))["id"]
    )
    assert done["status"] == "failed"
    assert done["error_code"] == "max_iterations"
    assert done["iterations"] == 1


async def test_max_tool_calls(member: Api, scripted_provider: dict[str, Any]) -> None:
    agent = await make_agent(
        member, scripted_provider, tools=[{"name": "calculator"}], limits={"max_tool_calls": 0}
    )
    done = await member.wait(
        (await run(member, agent, '/tool calculator {"expression": "1+1"}'))["id"]
    )
    assert done["status"] == "failed"
    assert done["error_code"] == "max_tool_calls"


async def test_budget_exhaustion(member: Api, scripted_provider: dict[str, Any]) -> None:
    agent = await make_agent(member, scripted_provider, limits={"max_total_tokens": 100})
    done = await member.wait((await run(member, agent, "word " * 150))["id"])
    assert done["status"] == "failed"
    assert done["error_code"] == "budget_exceeded"


async def test_empty_model_response_fails(
    member: Api, scripted_provider: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    from collections.abc import AsyncGenerator

    from clawstack.providers.base import ChatRequest, Finish, StreamEvent, Usage
    from clawstack.providers.scripted import ScriptedProvider

    async def silent(self: ScriptedProvider, request: ChatRequest) -> AsyncGenerator[StreamEvent]:
        yield Usage(10, 28)
        yield Finish("stop")

    monkeypatch.setattr(ScriptedProvider, "stream_chat", silent)
    agent = await make_agent(member, scripted_provider)
    done = await member.wait((await run(member, agent, "hello"))["id"])
    assert done["status"] == "failed"
    assert done["error_code"] == "empty_response"
    assert done["output_tokens"] == 28


async def test_structured_output_must_be_json(
    member: Api, scripted_provider: dict[str, Any]
) -> None:
    agent = await make_agent(member, scripted_provider, response_schema={"type": "object"})
    done = await member.wait((await run(member, agent, "not json"))["id"])
    assert done["status"] == "failed"
    assert done["error_code"] == "invalid_structured_output"


async def test_cost_estimate_uses_configured_pricing(
    admin: Api, member: Api, scripted_provider: dict[str, Any]
) -> None:
    await admin.patch(
        f"/providers/{scripted_provider['id']}",
        {"pricing": {"scripted-echo": {"input_per_million": "1000", "output_per_million": "2000"}}},
    )
    agent = await make_agent(member, scripted_provider)
    done = await member.wait((await run(member, agent, "price me"))["id"])
    expected = done["input_tokens"] * 1000 / 1e6 + done["output_tokens"] * 2000 / 1e6
    assert float(done["cost_estimate_usd"]) == pytest.approx(expected)
    usage = await member.get("/usage?days=7")
    assert usage["by_agent"][0]["executions"] == 1
    assert usage["by_agent"][0]["priced_executions"] == 1
    assert usage["by_model"][0]["key"] == "scripted/scripted-echo"


async def test_disabled_provider_fails_queued_run(
    admin: Api, member: Api, scripted_provider: dict[str, Any]
) -> None:
    agent = await make_agent(member, scripted_provider)
    await admin.patch(f"/providers/{scripted_provider['id']}", {"enabled": False})
    await member.post(f"/agents/{agent['id']}/runs", {"input": "hi"}, expect=422)


async def test_one_active_run_per_conversation(
    member: Api, scripted_provider: dict[str, Any]
) -> None:
    agent = await make_agent(member, scripted_provider, tools=[{"name": "sleep"}])
    execution = await run(member, agent, '/tool sleep {"seconds": 30}')
    await member.post(
        f"/conversations/{execution['conversation_id']}/messages",
        {"content": "again"},
        expect=409,
    )
    await member.post(f"/executions/{execution['id']}/cancel")


async def test_memory_tools_and_isolation(
    admin: Api, member: Api, scripted_provider: dict[str, Any]
) -> None:
    agent = await make_agent(
        member,
        scripted_provider,
        tools=[{"name": "memory_save"}, {"name": "memory_search"}],
        memory={"auto_recall": True},
    )
    saved = await member.wait(
        (
            await run(
                member,
                agent,
                '/tool memory_save {"content": "Prefers tea over coffee", "kind": "preference"}',
            )
        )["id"]
    )
    assert saved["status"] == "succeeded"
    memories = await member.get("/memories")
    assert memories[0]["content"] == "Prefers tea over coffee"
    assert memories[0]["agent_id"] == agent["id"]
    assert memories[0]["source"]["execution_id"] == saved["id"]

    recall = await member.wait((await run(member, agent, "what about tea"))["id"])
    recall_events = [e for e in await member.events(recall["id"]) if e["type"] == "memory_recall"]
    assert recall_events[0]["payload"]["count"] == 1

    other = await make_member(admin, "nosy@example.com")
    other_agent = await make_agent(other, scripted_provider, tools=[{"name": "memory_search"}])
    searched = await other.wait(
        (await run(other, other_agent, '/tool memory_search {"query": "tea"}'))["id"]
    )
    assert json.loads(searched["output"].split("returned: ", 1)[1]) == {"memories": []}
    assert await other.get("/memories") == []
    await other.delete(f"/memories/{memories[0]['id']}", expect=404)


async def test_memory_crud(member: Api, scripted_provider: dict[str, Any]) -> None:
    created = await member.post(
        "/memories", {"content": "Uses metric units", "kind": "fact"}, expect=201
    )
    assert created["source"]["type"] == "user"
    found = await member.get("/memories?q=metric")
    assert [m["id"] for m in found] == [created["id"]]
    updated = await member.patch(f"/memories/{created['id']}", {"content": "Uses SI units"})
    assert updated["content"] == "Uses SI units"
    assert await member.get("/memories?q=metric") == []
    await member.delete(f"/memories/{created['id']}")
    assert await member.get("/memories") == []
    expired = await member.post(
        "/memories", {"content": "old", "expires_at": "2000-01-01T00:00:00Z"}, expect=201
    )
    assert expired["id"] not in [m["id"] for m in await member.get("/memories")]


async def test_stream_replays_events(member: Api, scripted_provider: dict[str, Any]) -> None:
    agent = await make_agent(member, scripted_provider)
    execution = await run(member, agent, "stream me")
    await member.wait(execution["id"])
    body = await member.get(f"/executions/{execution['id']}/stream")
    assert "event: model_call" in body
    assert body.rstrip().endswith("event: end\ndata: {}")
    resumed = await member.client.get(
        f"/api/v1/executions/{execution['id']}/stream",
        headers={**member.headers, "Last-Event-ID": "3"},
    )
    assert "event: model_call" not in resumed.text
    assert "id: 4\nevent: execution_finished" in resumed.text
