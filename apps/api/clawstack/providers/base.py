"""Provider-neutral chat types and the adapter interface.

Adapters translate these types to one vendor API each. The runtime only sees
these types, which keeps agent execution independent of the model provider.
"""

import json
from abc import ABC, abstractmethod
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx

Role = Literal["system", "user", "assistant", "tool"]


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ChatMessage:
    role: Role
    content: str
    tool_calls: tuple[ToolCall, ...] = ()
    tool_call_id: str | None = None
    tool_name: str | None = None
    is_error: bool = False


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True)
class ChatRequest:
    model: str
    messages: list[ChatMessage]
    tools: list[ToolSpec] = field(default_factory=list)
    temperature: float | None = None
    max_output_tokens: int | None = None
    response_schema: dict[str, Any] | None = None
    """JSON Schema the final answer must follow (structured output)."""


@dataclass(frozen=True)
class TextDelta:
    text: str


@dataclass(frozen=True)
class ToolCallReady:
    call: ToolCall


@dataclass(frozen=True)
class Usage:
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class Finish:
    reason: str


StreamEvent = TextDelta | ToolCallReady | Usage | Finish


@dataclass(frozen=True)
class ModelInfo:
    id: str
    description: str | None = None


class ProviderError(Exception):
    """A provider call failed. ``retryable`` marks transient failures."""

    def __init__(self, message: str, *, retryable: bool = False, status: int | None = None):
        super().__init__(message)
        self.retryable = retryable
        self.status = status


class ChatProvider(ABC):
    def __init__(
        self, *, base_url: str, api_key: str | None, client: httpx.AsyncClient | None = None
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._client = client or httpx.AsyncClient(timeout=httpx.Timeout(120, connect=10))
        self._owns_client = client is None

    @abstractmethod
    async def list_models(self) -> list[ModelInfo]: ...

    @abstractmethod
    def stream_chat(self, request: ChatRequest) -> AsyncGenerator[StreamEvent]: ...

    async def embed(self, model: str, texts: list[str]) -> list[list[float]]:
        """Return one embedding per text, in order."""
        raise ProviderError(f"{type(self).__name__} does not support embeddings")

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()


def error_from_response(response: httpx.Response, body: bytes) -> ProviderError:
    status = response.status_code
    detail = body.decode("utf-8", errors="replace")[:500]
    try:
        parsed = json.loads(detail)
        if isinstance(parsed, dict):
            err = parsed.get("error", parsed)
            detail = err.get("message", str(err)) if isinstance(err, dict) else str(err)
    except ValueError:
        pass
    retryable = status == 429 or status >= 500
    return ProviderError(f"HTTP {status}: {detail}", retryable=retryable, status=status)


def transport_error(exc: httpx.HTTPError) -> ProviderError:
    return ProviderError(f"{type(exc).__name__}: {exc}", retryable=True)


def check_embeddings(vectors: object, expected: int) -> list[list[float]]:
    """Validate an embeddings response: one non-empty numeric vector per input,
    all of the same length."""
    if not isinstance(vectors, list) or len(vectors) != expected:
        raise ProviderError(f"Expected {expected} embeddings, got {type(vectors).__name__}")
    result: list[list[float]] = []
    for vector in vectors:
        if not isinstance(vector, list) or not vector:
            raise ProviderError("Provider returned an empty or malformed embedding")
        result.append([float(x) for x in vector])
    if len({len(v) for v in result}) > 1:
        raise ProviderError("Provider returned embeddings of different sizes")
    return result


def parse_arguments(raw: str | dict[str, Any] | None) -> dict[str, Any]:
    """Decode tool-call arguments. Invalid JSON becomes a marker the runtime reports."""
    if raw is None or raw == "":
        return {}
    if isinstance(raw, dict):
        return raw
    try:
        value = json.loads(raw)
    except ValueError:
        return {"__invalid_arguments__": raw[:2000]}
    return value if isinstance(value, dict) else {"__invalid_arguments__": raw[:2000]}
