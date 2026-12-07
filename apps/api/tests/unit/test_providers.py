import json
from collections.abc import Callable

import httpx
import pytest

from clawstack.providers.anthropic import AnthropicProvider, convert_messages
from clawstack.providers.base import (
    ChatMessage,
    ChatProvider,
    ChatRequest,
    Finish,
    ProviderError,
    StreamEvent,
    TextDelta,
    ToolCall,
    ToolCallReady,
    ToolSpec,
    Usage,
)
from clawstack.providers.ollama import OllamaProvider
from clawstack.providers.openai_compatible import OpenAICompatibleProvider
from clawstack.providers.scripted import ScriptedProvider

pytestmark = pytest.mark.anyio

Handler = Callable[[httpx.Request], httpx.Response]
CALC = ToolSpec("calculator", "Evaluate arithmetic", {"type": "object", "properties": {}})


def client(handler: Handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def collect(provider: ChatProvider, request: ChatRequest) -> list[StreamEvent]:
    return [event async for event in provider.stream_chat(request)]


def sse(*events: object) -> bytes:
    return "".join(f"data: {json.dumps(e)}\n\n" for e in events).encode()


async def test_ollama_streams_text_tool_calls_and_usage() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        lines = [
            {"message": {"role": "assistant", "content": "Hi"}, "done": False},
            {
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [{"function": {"name": "calculator", "arguments": {"x": 1}}}],
                },
                "done": False,
            },
            {"message": {"content": ""}, "done": True, "prompt_eval_count": 7, "eval_count": 3},
        ]
        return httpx.Response(200, content="\n".join(json.dumps(x) for x in lines))

    provider = OllamaProvider(base_url="http://ollama", api_key=None, client=client(handler))
    events = await collect(
        provider,
        ChatRequest(
            model="m",
            messages=[ChatMessage("user", "hello")],
            tools=[CALC],
            temperature=0.2,
            max_output_tokens=50,
        ),
    )
    assert events[0] == TextDelta("Hi")
    assert isinstance(events[1], ToolCallReady)
    assert events[1].call.name == "calculator"
    assert events[1].call.arguments == {"x": 1}
    assert events[2:] == [Usage(7, 3), Finish("stop")]
    body = seen["body"]
    assert isinstance(body, dict)
    assert body["options"] == {"temperature": 0.2, "num_predict": 50}
    assert body["tools"][0]["function"]["name"] == "calculator"


async def test_ollama_http_error_is_provider_error() -> None:
    provider = OllamaProvider(
        base_url="http://ollama",
        api_key=None,
        client=client(lambda _: httpx.Response(404, json={"error": "model not found"})),
    )
    with pytest.raises(ProviderError, match="model not found") as info:
        await collect(provider, ChatRequest(model="m", messages=[ChatMessage("user", "x")]))
    assert info.value.retryable is False


async def test_ollama_lists_models() -> None:
    provider = OllamaProvider(
        base_url="http://ollama",
        api_key=None,
        client=client(
            lambda _: httpx.Response(
                200, json={"models": [{"name": "llama3.2:3b", "details": {"parameter_size": "3B"}}]}
            )
        ),
    )
    models = await provider.list_models()
    assert [m.id for m in models] == ["llama3.2:3b"]


async def test_openai_assembles_partial_tool_calls() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer sk-test"
        body = (
            sse(
                {"choices": [{"delta": {"content": "Let me "}}]},
                {"choices": [{"delta": {"content": "check."}}]},
                {
                    "choices": [
                        {
                            "delta": {
                                "tool_calls": [
                                    {
                                        "index": 0,
                                        "id": "call_1",
                                        "function": {"name": "calculator", "arguments": '{"expr'},
                                    }
                                ]
                            }
                        }
                    ]
                },
                {
                    "choices": [
                        {
                            "delta": {
                                "tool_calls": [{"index": 0, "function": {"arguments": '": "2+2"}'}}]
                            },
                            "finish_reason": "tool_calls",
                        }
                    ]
                },
                {"choices": [], "usage": {"prompt_tokens": 11, "completion_tokens": 5}},
            )
            + b"data: [DONE]\n\n"
        )
        return httpx.Response(200, content=body)

    provider = OpenAICompatibleProvider(
        base_url="http://openai/v1", api_key="sk-test", client=client(handler)
    )
    events = await collect(
        provider, ChatRequest(model="gpt", messages=[ChatMessage("user", "2+2?")], tools=[CALC])
    )
    assert events == [
        TextDelta("Let me "),
        TextDelta("check."),
        Usage(11, 5),
        ToolCallReady(ToolCall("call_1", "calculator", {"expr": "2+2"})),
        Finish("tool_calls"),
    ]


async def test_openai_rate_limit_is_retryable() -> None:
    provider = OpenAICompatibleProvider(
        base_url="http://openai/v1",
        api_key="k",
        client=client(lambda _: httpx.Response(429, json={"error": {"message": "slow down"}})),
    )
    with pytest.raises(ProviderError, match="slow down") as info:
        await collect(provider, ChatRequest(model="m", messages=[ChatMessage("user", "x")]))
    assert info.value.retryable is True
    assert info.value.status == 429


async def test_openai_serializes_tool_history() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        return httpx.Response(200, content=b"data: [DONE]\n\n")

    provider = OpenAICompatibleProvider(
        base_url="http://x/v1", api_key=None, client=client(handler)
    )
    call = ToolCall("c1", "calculator", {"expression": "1+1"})
    await collect(
        provider,
        ChatRequest(
            model="m",
            messages=[
                ChatMessage("user", "q"),
                ChatMessage("assistant", "", tool_calls=(call,)),
                ChatMessage("tool", "2", tool_call_id="c1", tool_name="calculator"),
            ],
        ),
    )
    messages = seen["messages"]
    assert isinstance(messages, list)
    assert messages[1]["content"] is None
    assert json.loads(messages[1]["tool_calls"][0]["function"]["arguments"]) == {
        "expression": "1+1"
    }
    assert messages[2] == {"role": "tool", "tool_call_id": "c1", "content": "2"}


async def test_anthropic_stream_and_headers() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["x-api-key"] == "secret"
        assert request.headers["anthropic-version"] == "2023-06-01"
        body = json.loads(request.content)
        assert body["system"] == "be brief"
        assert body["max_tokens"] == 4096
        return httpx.Response(
            200,
            content=sse(
                {"type": "message_start", "message": {"usage": {"input_tokens": 20}}},
                {"type": "content_block_start", "index": 0, "content_block": {"type": "text"}},
                {
                    "type": "content_block_delta",
                    "index": 0,
                    "delta": {"type": "text_delta", "text": "Sure"},
                },
                {"type": "content_block_stop", "index": 0},
                {
                    "type": "content_block_start",
                    "index": 1,
                    "content_block": {"type": "tool_use", "id": "tu_1", "name": "calculator"},
                },
                {
                    "type": "content_block_delta",
                    "index": 1,
                    "delta": {"type": "input_json_delta", "partial_json": '{"a": '},
                },
                {
                    "type": "content_block_delta",
                    "index": 1,
                    "delta": {"type": "input_json_delta", "partial_json": "2}"},
                },
                {"type": "content_block_stop", "index": 1},
                {
                    "type": "message_delta",
                    "delta": {"stop_reason": "tool_use"},
                    "usage": {"output_tokens": 9},
                },
                {"type": "message_stop"},
            ),
        )

    provider = AnthropicProvider(
        base_url="http://anthropic", api_key="secret", client=client(handler)
    )
    events = await collect(
        provider,
        ChatRequest(
            model="claude",
            messages=[ChatMessage("system", "be brief"), ChatMessage("user", "hi")],
            tools=[CALC],
        ),
    )
    assert events == [
        TextDelta("Sure"),
        ToolCallReady(ToolCall("tu_1", "calculator", {"a": 2})),
        Usage(20, 9),
        Finish("tool_use"),
    ]


async def test_anthropic_requires_api_key() -> None:
    provider = AnthropicProvider(
        base_url="http://anthropic", api_key=None, client=client(lambda _: httpx.Response(200))
    )
    with pytest.raises(ProviderError, match="no API key"):
        await collect(provider, ChatRequest(model="m", messages=[ChatMessage("user", "x")]))


def test_anthropic_merges_tool_results_into_one_user_turn() -> None:
    call_a = ToolCall("a", "t", {})
    call_b = ToolCall("b", "t", {})
    turns = convert_messages(
        [
            ChatMessage("system", "s"),
            ChatMessage("user", "go"),
            ChatMessage("assistant", "", tool_calls=(call_a, call_b)),
            ChatMessage("tool", "1", tool_call_id="a"),
            ChatMessage("tool", "boom", tool_call_id="b", is_error=True),
        ]
    )
    assert [t["role"] for t in turns] == ["user", "assistant", "user"]
    assert [b["type"] for b in turns[1]["content"]] == ["tool_use", "tool_use"]
    assert turns[2]["content"][1] == {
        "type": "tool_result",
        "tool_use_id": "b",
        "content": "boom",
        "is_error": True,
    }


async def test_scripted_provider_rules() -> None:
    provider = ScriptedProvider(base_url="scripted://", api_key=None)
    echo = await collect(
        provider, ChatRequest(model="m", messages=[ChatMessage("user", "hi there")])
    )
    assert "".join(e.text for e in echo if isinstance(e, TextDelta)) == "Echo: hi there"

    tool = await collect(
        provider,
        ChatRequest(
            model="m",
            messages=[ChatMessage("user", '/tool calculator {"expression": "2*3"}')],
            tools=[CALC],
        ),
    )
    assert isinstance(tool[0], ToolCallReady)
    assert tool[0].call.arguments == {"expression": "2*3"}

    result = await collect(
        provider,
        ChatRequest(
            model="m",
            messages=[ChatMessage("tool", "6", tool_call_id="x", tool_name="calculator")],
        ),
    )
    text = "".join(e.text for e in result if isinstance(e, TextDelta))
    assert text == "Tool calculator returned: 6"


async def test_ollama_embeddings() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/embed"
        assert json.loads(request.content) == {"model": "nomic", "input": ["a", "b"]}
        return httpx.Response(200, json={"embeddings": [[0.1, 0.2], [0.3, 0.4]]})

    provider = OllamaProvider(base_url="http://ollama", api_key=None, client=client(handler))
    assert await provider.embed("nomic", ["a", "b"]) == [[0.1, 0.2], [0.3, 0.4]]


async def test_openai_embeddings_are_ordered_by_index() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer k"
        return httpx.Response(
            200,
            json={"data": [{"index": 1, "embedding": [2.0]}, {"index": 0, "embedding": [1.0]}]},
        )

    provider = OpenAICompatibleProvider(base_url="http://x/v1", api_key="k", client=client(handler))
    assert await provider.embed("m", ["first", "second"]) == [[1.0], [2.0]]


async def test_malformed_embeddings_are_rejected() -> None:
    provider = OllamaProvider(
        base_url="http://ollama",
        api_key=None,
        client=client(lambda _: httpx.Response(200, json={"embeddings": [[0.1], [0.2, 0.3]]})),
    )
    with pytest.raises(ProviderError, match="different sizes"):
        await provider.embed("m", ["a", "b"])
    short = OllamaProvider(
        base_url="http://ollama",
        api_key=None,
        client=client(lambda _: httpx.Response(200, json={"embeddings": [[0.1]]})),
    )
    with pytest.raises(ProviderError, match="Expected 2 embeddings"):
        await short.embed("m", ["a", "b"])


async def test_anthropic_has_no_embeddings() -> None:
    provider = AnthropicProvider(
        base_url="http://anthropic", api_key="k", client=client(lambda _: httpx.Response(200))
    )
    with pytest.raises(ProviderError, match="does not support embeddings"):
        await provider.embed("m", ["a"])


async def test_scripted_embeddings_reflect_shared_words() -> None:
    provider = ScriptedProvider(base_url="scripted://", api_key=None)
    a, b, c = await provider.embed(
        "scripted-embed", ["vacation policy days", "how many vacation days", "deploy to production"]
    )
    assert len(a) == 256
    similar = sum(x * y for x, y in zip(a, b, strict=True))
    different = sum(x * y for x, y in zip(a, c, strict=True))
    assert similar > different
