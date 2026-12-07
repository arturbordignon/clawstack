import json
from collections.abc import Callable

import httpx
import pytest

from clawstack_sdk import ClawstackAPIError, Client, ExecutionFailedError
from clawstack_sdk.client import parse_sse

Handler = Callable[[httpx.Request], httpx.Response]

EXECUTION = {
    "id": "e1",
    "agent_id": "a1",
    "conversation_id": "c1",
    "status": "succeeded",
    "input": "hi",
    "output": "Echo: hi",
    "future_field": "ignored",
}


def make_client(handler: Handler) -> Client:
    return Client("http://server/", token="cs_test", transport=httpx.MockTransport(handler))


def test_sends_token_and_parses_models() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer cs_test"
        assert request.url.path == "/api/v1/agents/a1/runs"
        assert json.loads(request.content) == {"input": "hi"}
        return httpx.Response(202, json={**EXECUTION, "status": "queued", "output": None})

    with make_client(handler) as client:
        execution = client.agents.run("a1", "hi")
    assert execution.status == "queued"
    assert not execution.is_terminal


def test_errors_carry_code_and_message() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            422, json={"error": {"code": "invalid_request", "message": "Unknown tool 'x'"}}
        )

    with make_client(handler) as client, pytest.raises(ClawstackAPIError) as info:
        client.agents.create(name="a", provider_id="p", model="m", tools=[{"name": "x"}])
    assert info.value.status == 422
    assert info.value.code == "invalid_request"
    assert "Unknown tool" in info.value.message


def test_wait_polls_until_terminal() -> None:
    statuses = iter(["queued", "running", "failed"])

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={**EXECUTION, "status": next(statuses), "error_message": "boom"}
        )

    with make_client(handler) as client, pytest.raises(ExecutionFailedError, match="boom"):
        client.executions.wait("e1", poll_interval=0, raise_on_failure=True)


def test_parse_sse_handles_ids_deltas_and_end() -> None:
    lines = [
        "id: 3",
        "event: model_call",
        'data: {"seq": 3}',
        "",
        ": keepalive",
        "",
        "event: delta",
        'data: {"text": "Hel"}',
        "",
        "event: end",
        "data: {}",
        "",
        "event: ignored_after_end",
        "data: {}",
        "",
    ]
    events = list(parse_sse(iter(lines)))
    assert [(e.type, e.seq) for e in events] == [("model_call", 3), ("delta", None), ("end", None)]
    assert events[1].data == {"text": "Hel"}


def test_stream_sends_last_event_id() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["last-event-id"] == "5"
        return httpx.Response(200, text="event: end\ndata: {}\n\n")

    with make_client(handler) as client:
        events = list(client.executions.stream("e1", after_seq=5))
    assert [e.type for e in events] == ["end"]


def test_upload_sends_raw_bytes_with_filename(tmp_path: object) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/collections/c1/documents"
        assert request.url.params["filename"] == "notes.md"
        assert request.headers["content-type"] == "application/octet-stream"
        assert request.content == b"# Notes"
        return httpx.Response(
            202,
            json={"id": "d1", "collection_id": "c1", "filename": "notes.md", "status": "pending"},
        )

    with make_client(handler) as client:
        document = client.collections.upload("c1", b"# Notes", filename="notes.md")
    assert document.status == "pending"
    assert not document.is_done


def test_upload_bytes_requires_filename() -> None:
    with make_client(lambda r: httpx.Response(500)) as client, pytest.raises(ValueError):
        client.collections.upload("c1", b"data")
