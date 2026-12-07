"""Deterministic provider for tests and offline demos. It is not a language model.

Rules, applied to the conversation:

* If the last message is a tool result, reply ``Tool <name> returned: <content>``.
* If the last user message has a line ``/tool <name> <json-arguments>``, request
  that tool call.
* Otherwise reply ``Echo: <last user message>``.

Embeddings (model ``scripted-embed``) use feature hashing of lowercased words, so
texts sharing words are close. That is enough to test retrieval plumbing
deterministically; it is not a semantic embedding.
"""

import asyncio
import hashlib
import json
import math
import re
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
EMBEDDING_MODEL_ID = "scripted-embed"
EMBEDDING_DIMENSIONS = 256
_WORD = re.compile(r"[a-z0-9]+")


class ScriptedProvider(ChatProvider):
    async def list_models(self) -> list[ModelInfo]:
        return [
            ModelInfo(id=MODEL_ID, description="Deterministic test model, not an LLM"),
            ModelInfo(id=EMBEDDING_MODEL_ID, description="Word-hashing test embeddings"),
        ]

    async def embed(self, model: str, texts: list[str]) -> list[list[float]]:
        return [hash_embedding(text) for text in texts]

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


def hash_embedding(text: str) -> list[float]:
    vector = [0.0] * EMBEDDING_DIMENSIONS
    for word in _WORD.findall(text.lower()):
        digest = hashlib.sha256(word.encode()).digest()
        index = int.from_bytes(digest[:4], "big") % EMBEDDING_DIMENSIONS
        vector[index] += 1.0 if digest[4] % 2 == 0 else -1.0
    norm = math.sqrt(sum(x * x for x in vector))
    if norm == 0:
        vector[0] = 1.0
        return vector
    return [x / norm for x in vector]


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
