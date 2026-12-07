"""Ollama adapter using the native ``/api/chat`` endpoint."""

import json
import uuid
from collections.abc import AsyncGenerator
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

DEFAULT_BASE_URL = "http://localhost:11434"


class OllamaProvider(ChatProvider):
    async def list_models(self) -> list[ModelInfo]:
        try:
            response = await self._client.get(f"{self.base_url}/api/tags")
        except httpx.HTTPError as exc:
            raise transport_error(exc) from exc
        if response.status_code != 200:
            raise error_from_response(response, response.content)
        models = response.json().get("models", [])
        return [
            ModelInfo(id=m["name"], description=m.get("details", {}).get("parameter_size"))
            for m in models
        ]

    async def embed(self, model: str, texts: list[str]) -> list[list[float]]:
        try:
            response = await self._client.post(
                f"{self.base_url}/api/embed", json={"model": model, "input": texts}
            )
        except httpx.HTTPError as exc:
            raise transport_error(exc) from exc
        if response.status_code != 200:
            raise error_from_response(response, response.content)
        return check_embeddings(response.json().get("embeddings"), len(texts))

    async def stream_chat(self, request: ChatRequest) -> AsyncGenerator[StreamEvent]:
        body = self._build_body(request)
        try:
            async with self._client.stream(
                "POST", f"{self.base_url}/api/chat", json=body
            ) as response:
                if response.status_code != 200:
                    raise error_from_response(response, await response.aread())
                async for line in response.aiter_lines():
                    if not line.strip():
                        continue
                    for event in _parse_chunk(json.loads(line)):
                        yield event
        except httpx.HTTPError as exc:
            raise transport_error(exc) from exc

    @staticmethod
    def _build_body(request: ChatRequest) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": request.model,
            "messages": [_message(m) for m in request.messages],
            "stream": True,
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
        options: dict[str, Any] = {}
        if request.temperature is not None:
            options["temperature"] = request.temperature
        if request.max_output_tokens is not None:
            options["num_predict"] = request.max_output_tokens
        if options:
            body["options"] = options
        if request.response_schema is not None:
            body["format"] = request.response_schema
        return body


def _message(message: ChatMessage) -> dict[str, Any]:
    out: dict[str, Any] = {"role": message.role, "content": message.content}
    if message.tool_calls:
        out["tool_calls"] = [
            {"function": {"name": c.name, "arguments": c.arguments}} for c in message.tool_calls
        ]
    if message.role == "tool" and message.tool_name:
        out["tool_name"] = message.tool_name
    return out


def _parse_chunk(chunk: dict[str, Any]) -> list[StreamEvent]:
    if "error" in chunk:
        raise ProviderError(str(chunk["error"]))
    events: list[StreamEvent] = []
    message = chunk.get("message") or {}
    if message.get("content"):
        events.append(TextDelta(message["content"]))
    for raw in message.get("tool_calls") or []:
        function = raw.get("function", {})
        events.append(
            ToolCallReady(
                ToolCall(
                    id=raw.get("id") or f"call_{uuid.uuid4().hex[:12]}",
                    name=function.get("name", ""),
                    arguments=parse_arguments(function.get("arguments")),
                )
            )
        )
    if chunk.get("done"):
        events.append(
            Usage(
                input_tokens=int(chunk.get("prompt_eval_count") or 0),
                output_tokens=int(chunk.get("eval_count") or 0),
            )
        )
        events.append(Finish(chunk.get("done_reason") or "stop"))
    return events
