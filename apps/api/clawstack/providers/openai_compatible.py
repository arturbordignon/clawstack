"""Adapter for the OpenAI Chat Completions API and servers that implement it
(OpenAI, vLLM, LM Studio, llama.cpp server, OpenRouter and others)."""

import json
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
from typing import Any

import httpx

from clawstack.providers.base import (
    ChatMessage,
    ChatProvider,
    ChatRequest,
    Finish,
    ModelInfo,
    ProviderError,
    StreamEvent,
    TextDelta,
    ToolCall,
    ToolCallReady,
    Usage,
    check_embeddings,
    error_from_response,
    parse_arguments,
    transport_error,
)

DEFAULT_BASE_URL = "https://api.openai.com/v1"


@dataclass
class _PartialCall:
    id: str = ""
    name: str = ""
    arguments: list[str] = field(default_factory=list)


class OpenAICompatibleProvider(ChatProvider):
    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._api_key}"} if self._api_key else {}

    async def list_models(self) -> list[ModelInfo]:
        try:
            response = await self._client.get(f"{self.base_url}/models", headers=self._headers())
        except httpx.HTTPError as exc:
            raise transport_error(exc) from exc
        if response.status_code != 200:
            raise error_from_response(response, response.content)
        return [ModelInfo(id=m["id"]) for m in response.json().get("data", [])]

    async def embed(self, model: str, texts: list[str]) -> list[list[float]]:
        try:
            response = await self._client.post(
                f"{self.base_url}/embeddings",
                json={"model": model, "input": texts},
                headers=self._headers(),
            )
        except httpx.HTTPError as exc:
            raise transport_error(exc) from exc
        if response.status_code != 200:
            raise error_from_response(response, response.content)
        data = sorted(response.json().get("data", []), key=lambda item: item.get("index", 0))
        return check_embeddings([item.get("embedding") for item in data], len(texts))

    async def stream_chat(self, request: ChatRequest) -> AsyncGenerator[StreamEvent]:
        partial: dict[int, _PartialCall] = {}
        finish_reason = "stop"
        try:
            async with self._client.stream(
                "POST",
                f"{self.base_url}/chat/completions",
                json=self._build_body(request),
                headers=self._headers(),
            ) as response:
                if response.status_code != 200:
                    raise error_from_response(response, await response.aread())
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    chunk = json.loads(data)
                    if "error" in chunk:
                        raise ProviderError(str(chunk["error"].get("message", chunk["error"])))
                    usage = chunk.get("usage")
                    if usage:
                        yield Usage(
                            input_tokens=int(usage.get("prompt_tokens") or 0),
                            output_tokens=int(usage.get("completion_tokens") or 0),
                        )
                    for choice in chunk.get("choices") or []:
                        delta = choice.get("delta") or {}
                        if delta.get("content"):
                            yield TextDelta(delta["content"])
                        for raw in delta.get("tool_calls") or []:
                            call = partial.setdefault(int(raw.get("index", 0)), _PartialCall())
                            call.id = raw.get("id") or call.id
                            function = raw.get("function") or {}
                            call.name = function.get("name") or call.name
                            if function.get("arguments"):
                                call.arguments.append(function["arguments"])
                        if choice.get("finish_reason"):
                            finish_reason = choice["finish_reason"]
        except httpx.HTTPError as exc:
            raise transport_error(exc) from exc
        for index in sorted(partial):
            call = partial[index]
            yield ToolCallReady(
                ToolCall(
                    id=call.id or f"call_{index}",
                    name=call.name,
                    arguments=parse_arguments("".join(call.arguments)),
                )
            )
        yield Finish(finish_reason)

    @staticmethod
    def _build_body(request: ChatRequest) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": request.model,
            "messages": [_message(m) for m in request.messages],
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if request.tools:
            body["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.parameters,
                    },
                }
                for t in request.tools
            ]
        if request.temperature is not None:
            body["temperature"] = request.temperature
        if request.max_output_tokens is not None:
            body["max_tokens"] = request.max_output_tokens
        if request.response_schema is not None:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "response", "schema": request.response_schema},
            }
        return body


def _message(message: ChatMessage) -> dict[str, Any]:
    if message.role == "tool":
        return {"role": "tool", "tool_call_id": message.tool_call_id, "content": message.content}
    out: dict[str, Any] = {"role": message.role, "content": message.content}
    if message.tool_calls:
        out["content"] = message.content or None
        out["tool_calls"] = [
            {
                "id": c.id,
                "type": "function",
                "function": {"name": c.name, "arguments": json.dumps(c.arguments)},
            }
            for c in message.tool_calls
        ]
    return out
