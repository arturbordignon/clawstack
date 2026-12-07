"""Deterministic provider for tests and offline demos. It is not a language model.

Rules, applied to the conversation:

* If the last message is a tool result, reply ``Tool <name> returned: <content>``.
* If the last user message has a line ``/tool <name> <json-arguments>``, request
  that tool call.
* Otherwise reply ``Echo: <last user message>``.
"""

import asyncio
import json
from collections.abc import AsyncGenerator

from clawstack.providers.base import (
    ChatProvider,
    ChatRequest,
    Finish,
    ModelInfo,
    StreamEvent,
    TextDelta,
    ToolCall,
    ToolCallReady,
    Usage,
)

MODEL_ID = "scripted-echo"


class ScriptedProvider(ChatProvider):
    async def list_models(self) -> list[ModelInfo]:
        return [ModelInfo(id=MODEL_ID, description="Deterministic test model, not an LLM")]

    async def stream_chat(self, request: ChatRequest) -> AsyncGenerator[StreamEvent]:
        prompt_tokens = sum(len(m.content.split()) for m in request.messages)
        last = request.messages[-1] if request.messages else None
        call = _requested_tool_call(request) if last and last.role == "user" else None
        if call is not None:
            yield ToolCallReady(call)
            yield Usage(prompt_tokens, 1)
            yield Finish("tool_calls")
            return
        if last is not None and last.role == "tool":
            reply = f"Tool {last.tool_name} returned: {last.content}"
        else:
            reply = f"Echo: {last.content if last else ''}"
        words = reply.split(" ")
        for index, word in enumerate(words):
            yield TextDelta(word if index == 0 else f" {word}")
            await asyncio.sleep(0)
        yield Usage(prompt_tokens, len(words))
        yield Finish("stop")


def _requested_tool_call(request: ChatRequest) -> ToolCall | None:
    content = request.messages[-1].content
    available = {tool.name for tool in request.tools}
    for line in content.splitlines():
        if not line.startswith("/tool "):
            continue
        name, _, raw_args = line[len("/tool ") :].strip().partition(" ")
        if name not in available:
            return None
        try:
            arguments = json.loads(raw_args) if raw_args.strip() else {}
        except ValueError:
            arguments = {"__invalid_arguments__": raw_args}
        index = sum(1 for m in request.messages if m.tool_calls)
        return ToolCall(id=f"scripted_{index}", name=name, arguments=arguments)
    return None
