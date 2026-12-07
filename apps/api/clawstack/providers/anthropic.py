"""Anthropic Messages API adapter. Requires an API key from the Anthropic Console;
consumer subscriptions do not grant API access."""

import json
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
    error_from_response,
    parse_arguments,
    transport_error,
)

DEFAULT_BASE_URL = "https://api.anthropic.com"
API_VERSION = "2023-06-01"
DEFAULT_MAX_TOKENS = 4096


class AnthropicProvider(ChatProvider):
    def _headers(self) -> dict[str, str]:
        if not self._api_key:
            raise ProviderError("Anthropic provider has no API key configured")
        return {"x-api-key": self._api_key, "anthropic-version": API_VERSION}

    async def list_models(self) -> list[ModelInfo]:
        try:
            response = await self._client.get(
                f"{self.base_url}/v1/models", headers=self._headers(), params={"limit": 100}
            )
        except httpx.HTTPError as exc:
            raise transport_error(exc) from exc
        if response.status_code != 200:
            raise error_from_response(response, response.content)
        return [
            ModelInfo(id=m["id"], description=m.get("display_name"))
            for m in response.json().get("data", [])
        ]

    async def stream_chat(self, request: ChatRequest) -> AsyncGenerator[StreamEvent]:
        blocks: dict[int, dict[str, Any]] = {}
        input_tokens = 0
        output_tokens = 0
        stop_reason = "end_turn"
        try:
            async with self._client.stream(
                "POST",
                f"{self.base_url}/v1/messages",
                json=build_body(request),
                headers=self._headers(),
            ) as response:
                if response.status_code != 200:
                    raise error_from_response(response, await response.aread())
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    event = json.loads(line[5:].strip())
                    kind = event.get("type")
                    if kind == "error":
                        error = event.get("error", {})
                        raise ProviderError(
                            error.get("message", "stream error"),
                            retryable=error.get("type") == "overloaded_error",
                        )
                    if kind == "message_start":
                        usage = event["message"].get("usage", {})
                        input_tokens = int(usage.get("input_tokens") or 0)
                        output_tokens = int(usage.get("output_tokens") or 0)
                    elif kind == "content_block_start":
                        block = dict(event["content_block"])
                        block["_json"] = []
                        blocks[event["index"]] = block
                    elif kind == "content_block_delta":
                        delta = event["delta"]
                        if delta.get("type") == "text_delta":
                            yield TextDelta(delta["text"])
                        elif delta.get("type") == "input_json_delta":
                            blocks[event["index"]]["_json"].append(delta["partial_json"])
                    elif kind == "content_block_stop":
                        block = blocks.pop(event["index"], {})
                        if block.get("type") == "tool_use":
                            raw = "".join(block["_json"]) or block.get("input") or {}
                            yield ToolCallReady(
                                ToolCall(
                                    id=block["id"],
                                    name=block["name"],
                                    arguments=parse_arguments(raw),
                                )
                            )
                    elif kind == "message_delta":
                        stop_reason = event.get("delta", {}).get("stop_reason") or stop_reason
                        usage = event.get("usage", {})
                        output_tokens = int(usage.get("output_tokens") or output_tokens)
        except httpx.HTTPError as exc:
            raise transport_error(exc) from exc
        yield Usage(input_tokens=input_tokens, output_tokens=output_tokens)
        yield Finish(stop_reason)


def build_body(request: ChatRequest) -> dict[str, Any]:
    system_parts = [m.content for m in request.messages if m.role == "system"]
    if request.response_schema is not None:
        system_parts.append(
            "Respond with a single JSON document that validates against this JSON Schema, "
            "and nothing else:\n" + json.dumps(request.response_schema)
        )
    body: dict[str, Any] = {
        "model": request.model,
        "max_tokens": request.max_output_tokens or DEFAULT_MAX_TOKENS,
        "messages": convert_messages(request.messages),
        "stream": True,
    }
    if system_parts:
        body["system"] = "\n\n".join(system_parts)
    if request.tools:
        body["tools"] = [
            {"name": t.name, "description": t.description, "input_schema": t.parameters}
            for t in request.tools
        ]
    if request.temperature is not None:
        body["temperature"] = request.temperature
    return body


def convert_messages(messages: list[ChatMessage]) -> list[dict[str, Any]]:
    """Map neutral messages to Anthropic turns. Tool results become ``tool_result``
    blocks in a user turn, and consecutive same-role turns are merged."""
    out: list[dict[str, Any]] = []
    for message in messages:
        if message.role == "system":
            continue
        role, blocks = _blocks(message)
        if out and out[-1]["role"] == role:
            out[-1]["content"].extend(blocks)
        else:
            out.append({"role": role, "content": blocks})
    return out


def _blocks(message: ChatMessage) -> tuple[str, list[dict[str, Any]]]:
    if message.role == "tool":
        block: dict[str, Any] = {
            "type": "tool_result",
            "tool_use_id": message.tool_call_id,
            "content": message.content,
        }
        if message.is_error:
            block["is_error"] = True
        return "user", [block]
    blocks: list[dict[str, Any]] = []
    if message.content:
        blocks.append({"type": "text", "text": message.content})
    for call in message.tool_calls:
        blocks.append(
            {"type": "tool_use", "id": call.id, "name": call.name, "input": call.arguments}
        )
    return message.role, blocks
