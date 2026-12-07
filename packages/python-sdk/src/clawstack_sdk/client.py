import builtins
import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Self

import httpx

from clawstack_sdk.errors import ClawstackAPIError, ExecutionFailedError
from clawstack_sdk.models import (
    Agent,
    Approval,
    Collection,
    Conversation,
    Execution,
    KnowledgeDocument,
    Memory,
    Message,
    Provider,
    Schedule,
    SearchHit,
    StreamEvent,
    TraceEvent,
)

API_PREFIX = "/api/v1"


class Client:
    """Synchronous client. ``token`` is a personal API token (``cs_...``)."""

    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        timeout: float = 30.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._http = httpx.Client(
            base_url=base_url.rstrip("/") + API_PREFIX,
            headers={"Authorization": f"Bearer {token}", "User-Agent": "clawstack-sdk-python"},
            timeout=timeout,
            transport=transport,
        )
        self.providers = Providers(self)
        self.agents = Agents(self)
        self.executions = Executions(self)
        self.approvals = Approvals(self)
        self.conversations = Conversations(self)
        self.memories = Memories(self)
        self.collections = Collections(self)
        self.schedules = Schedules(self)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    def request(self, method: str, path: str, **kwargs: Any) -> Any:
        response = self._http.request(method, path, **kwargs)
        _raise_for_error(response)
        if response.status_code == 204 or not response.content:
            return None
        return response.json()

    def stream_lines(self, path: str, headers: dict[str, str]) -> Iterator[str]:
        with self._http.stream("GET", path, headers=headers, timeout=None) as response:
            if response.status_code >= 400:
                response.read()
                _raise_for_error(response)
            yield from response.iter_lines()


def _raise_for_error(response: httpx.Response) -> None:
    if response.status_code < 400:
        return
    try:
        error = response.json().get("error", {})
    except ValueError:
        error = {}
    raise ClawstackAPIError(
        response.status_code,
        error.get("code", f"http_{response.status_code}"),
        error.get("message", response.text[:500]),
        error.get("details"),
    )


def _clean(values: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in values.items() if v is not None}


class _Resource:
    def __init__(self, client: Client) -> None:
        self._client = client


class Providers(_Resource):
    def list(self) -> builtins.list[Provider]:
        return [Provider.from_dict(p) for p in self._client.request("GET", "/providers")]

    def models(self, provider_id: str) -> builtins.list[str]:
        models = self._client.request("GET", f"/providers/{provider_id}/models")
        return [m["id"] for m in models]


class Agents(_Resource):
    def list(self, *, include_archived: bool = False) -> builtins.list[Agent]:
        data = self._client.request("GET", "/agents", params={"include_archived": include_archived})
        return [Agent.from_dict(a) for a in data]

    def get(self, agent_id: str) -> Agent:
        return Agent.from_dict(self._client.request("GET", f"/agents/{agent_id}"))

    def create(self, *, name: str, provider_id: str, model: str, **fields: Any) -> Agent:
        """Create an agent. ``fields`` accepts any other agent field, such as
        ``instructions``, ``tools``, ``limits`` or ``memory``."""
        body = {"name": name, "provider_id": provider_id, "model": model, **fields}
        return Agent.from_dict(self._client.request("POST", "/agents", json=body))

    def create_from_template(
        self, template_id: str, *, provider_id: str, model: str, name: str | None = None
    ) -> Agent:
        body = _clean(
            {"template_id": template_id, "provider_id": provider_id, "model": model, "name": name}
        )
        return Agent.from_dict(self._client.request("POST", "/agents/from-template", json=body))

    def update(self, agent_id: str, **fields: Any) -> Agent:
        return Agent.from_dict(self._client.request("PATCH", f"/agents/{agent_id}", json=fields))

    def duplicate(self, agent_id: str) -> Agent:
        return Agent.from_dict(self._client.request("POST", f"/agents/{agent_id}/duplicate"))

    def delete(self, agent_id: str) -> None:
        self._client.request("DELETE", f"/agents/{agent_id}")

    def run(self, agent_id: str, input: str, *, conversation_id: str | None = None) -> Execution:
        """Queue a run and return immediately. Use ``executions.wait`` or
        ``executions.stream`` to follow it."""
        body = _clean({"input": input, "conversation_id": conversation_id})
        return Execution.from_dict(
            self._client.request("POST", f"/agents/{agent_id}/runs", json=body)
        )


class Executions(_Resource):
    def get(self, execution_id: str) -> Execution:
        return Execution.from_dict(self._client.request("GET", f"/executions/{execution_id}"))

    def list(
        self,
        *,
        agent_id: str | None = None,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> builtins.list[Execution]:
        params = _clean({"agent_id": agent_id, "status": status, "limit": limit, "offset": offset})
        return [
            Execution.from_dict(e)
            for e in self._client.request("GET", "/executions", params=params)
        ]

    def events(self, execution_id: str, *, after_seq: int = 0) -> builtins.list[TraceEvent]:
        data = self._client.request(
            "GET", f"/executions/{execution_id}/events", params={"after_seq": after_seq}
        )
        return [TraceEvent.from_dict(e) for e in data]

    def cancel(self, execution_id: str) -> Execution:
        return Execution.from_dict(
            self._client.request("POST", f"/executions/{execution_id}/cancel")
        )

    def stream(self, execution_id: str, *, after_seq: int = 0) -> Iterator[StreamEvent]:
        """Yield trace events and text deltas until the run finishes or pauses."""
        headers = {"Last-Event-ID": str(after_seq)} if after_seq else {}
        lines = self._client.stream_lines(f"/executions/{execution_id}/stream", headers)
        yield from parse_sse(lines)

    def wait(
        self,
        execution_id: str,
        *,
        timeout: float = 600.0,
        poll_interval: float = 0.5,
        raise_on_failure: bool = False,
    ) -> Execution:
        """Poll until the execution finishes or pauses for approval."""
        deadline = time.monotonic() + timeout
        while True:
            execution = self.get(execution_id)
            if execution.is_terminal or execution.status == "awaiting_approval":
                if raise_on_failure and execution.status not in ("succeeded", "awaiting_approval"):
                    raise ExecutionFailedError(execution)
                return execution
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Execution {execution_id} still {execution.status}")
            time.sleep(poll_interval)


def parse_sse(lines: Iterator[str]) -> Iterator[StreamEvent]:
    event_type = "message"
    event_id: str | None = None
    data: list[str] = []
    for line in lines:
        if line == "":
            if data:
                payload = json.loads("\n".join(data))
                seq = int(event_id) if event_id and event_id.isdigit() else None
                yield StreamEvent(type=event_type, data=payload, seq=seq)
                if event_type == "end":
                    return
            event_type, event_id, data = "message", None, []
        elif line.startswith(":"):
            continue
        else:
            name, _, value = line.partition(":")
            value = value.removeprefix(" ")
            if name == "event":
                event_type = value
            elif name == "id":
                event_id = value
            elif name == "data":
                data.append(value)


class Approvals(_Resource):
    def list(
        self, *, status: str | None = "pending", execution_id: str | None = None
    ) -> builtins.list[Approval]:
        params = _clean({"status": status, "execution_id": execution_id})
        return [
            Approval.from_dict(a) for a in self._client.request("GET", "/approvals", params=params)
        ]

    def decide(self, approval_id: str, *, approve: bool, note: str | None = None) -> Approval:
        body = _clean({"approve": approve, "note": note})
        return Approval.from_dict(
            self._client.request("POST", f"/approvals/{approval_id}", json=body)
        )


class Conversations(_Resource):
    def list(self, *, agent_id: str | None = None) -> builtins.list[Conversation]:
        data = self._client.request("GET", "/conversations", params=_clean({"agent_id": agent_id}))
        return [Conversation.from_dict(c) for c in data]

    def messages(self, conversation_id: str) -> builtins.list[Message]:
        data = self._client.request("GET", f"/conversations/{conversation_id}/messages")
        return [Message.from_dict(m) for m in data]

    def send(self, conversation_id: str, content: str) -> Execution:
        data = self._client.request(
            "POST", f"/conversations/{conversation_id}/messages", json={"content": content}
        )
        return Execution.from_dict(data)


class Memories(_Resource):
    def list(
        self, *, query: str | None = None, agent_id: str | None = None, limit: int = 50
    ) -> builtins.list[Memory]:
        params = _clean({"q": query, "agent_id": agent_id, "limit": limit})
        return [
            Memory.from_dict(m) for m in self._client.request("GET", "/memories", params=params)
        ]

    def create(self, content: str, *, kind: str = "note", agent_id: str | None = None) -> Memory:
        body = _clean({"content": content, "kind": kind, "agent_id": agent_id})
        return Memory.from_dict(self._client.request("POST", "/memories", json=body))

    def delete(self, memory_id: str) -> None:
        self._client.request("DELETE", f"/memories/{memory_id}")


class Collections(_Resource):
    def list(self) -> builtins.list[Collection]:
        return [Collection.from_dict(c) for c in self._client.request("GET", "/collections")]

    def get(self, collection_id: str) -> Collection:
        return Collection.from_dict(self._client.request("GET", f"/collections/{collection_id}"))

    def create(
        self, *, name: str, embedding_provider_id: str, embedding_model: str, **fields: Any
    ) -> Collection:
        """Create a collection. ``fields`` accepts ``description``, ``chunking`` and
        ``retrieval_mode``."""
        body = {
            "name": name,
            "embedding_provider_id": embedding_provider_id,
            "embedding_model": embedding_model,
            **fields,
        }
        return Collection.from_dict(self._client.request("POST", "/collections", json=body))

    def update(self, collection_id: str, **fields: Any) -> Collection:
        return Collection.from_dict(
            self._client.request("PATCH", f"/collections/{collection_id}", json=fields)
        )

    def delete(self, collection_id: str) -> None:
        self._client.request("DELETE", f"/collections/{collection_id}")

    def documents(self, collection_id: str) -> builtins.list[KnowledgeDocument]:
        data = self._client.request("GET", f"/collections/{collection_id}/documents")
        return [KnowledgeDocument.from_dict(d) for d in data]

    def upload(
        self, collection_id: str, file: str | Path | bytes, *, filename: str | None = None
    ) -> KnowledgeDocument:
        """Upload a file by path, or raw bytes with ``filename``. Ingestion runs in
        the background; see ``wait_for_document``."""
        if isinstance(file, bytes):
            if not filename:
                raise ValueError("filename is required when uploading bytes")
            data = file
        else:
            path = Path(file)
            data = path.read_bytes()
            filename = filename or path.name
        response = self._client.request(
            "POST",
            f"/collections/{collection_id}/documents",
            params={"filename": filename},
            content=data,
            headers={"Content-Type": "application/octet-stream"},
        )
        return KnowledgeDocument.from_dict(response)

    def add_url(self, collection_id: str, url: str) -> KnowledgeDocument:
        response = self._client.request(
            "POST", f"/collections/{collection_id}/documents/from-url", json={"url": url}
        )
        return KnowledgeDocument.from_dict(response)

    def document(self, document_id: str) -> KnowledgeDocument:
        return KnowledgeDocument.from_dict(self._client.request("GET", f"/documents/{document_id}"))

    def wait_for_document(
        self, document_id: str, *, timeout: float = 300.0, poll_interval: float = 0.5
    ) -> KnowledgeDocument:
        """Poll until ingestion finishes (``ready`` or ``failed``)."""
        deadline = time.monotonic() + timeout
        while True:
            document = self.document(document_id)
            if document.is_done:
                return document
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Document {document_id} still {document.status}")
            time.sleep(poll_interval)

    def delete_document(self, document_id: str) -> None:
        self._client.request("DELETE", f"/documents/{document_id}")

    def search(
        self, collection_id: str, query: str, *, limit: int = 5, mode: str | None = None
    ) -> builtins.list[SearchHit]:
        body = _clean({"query": query, "limit": limit, "mode": mode})
        data = self._client.request("POST", f"/collections/{collection_id}/search", json=body)
        return [SearchHit.from_dict(h) for h in data]

    def evaluate(
        self,
        collection_id: str,
        cases: builtins.list[dict[str, Any]],
        *,
        limit: int = 5,
        mode: str | None = None,
    ) -> dict[str, Any]:
        """Measure retrieval: each case is ``{"query": ..., "expected": [...]}``.
        Returns recall@k, MRR and per-case ranks."""
        body = _clean({"cases": cases, "limit": limit, "mode": mode})
        report: dict[str, Any] = self._client.request(
            "POST", f"/collections/{collection_id}/evaluate", json=body
        )
        return report


class Schedules(_Resource):
    def list(self, *, agent_id: str | None = None) -> builtins.list[Schedule]:
        data = self._client.request("GET", "/schedules", params=_clean({"agent_id": agent_id}))
        return [Schedule.from_dict(s) for s in data]

    def get(self, schedule_id: str) -> Schedule:
        return Schedule.from_dict(self._client.request("GET", f"/schedules/{schedule_id}"))

    def create(self, *, agent_id: str, name: str, input: str, kind: str, **fields: Any) -> Schedule:
        """Create a schedule. ``kind`` is ``once`` (needs ``run_at``), ``interval``
        (``interval_seconds``), ``cron`` (``cron`` and optional ``timezone``) or
        ``webhook``. For webhooks, ``webhook_path`` is returned only here."""
        body = {"agent_id": agent_id, "name": name, "input": input, "kind": kind, **fields}
        return Schedule.from_dict(self._client.request("POST", "/schedules", json=body))

    def update(self, schedule_id: str, **fields: Any) -> Schedule:
        return Schedule.from_dict(
            self._client.request("PATCH", f"/schedules/{schedule_id}", json=fields)
        )

    def delete(self, schedule_id: str) -> None:
        self._client.request("DELETE", f"/schedules/{schedule_id}")

    def run_now(self, schedule_id: str) -> Execution:
        return Execution.from_dict(self._client.request("POST", f"/schedules/{schedule_id}/run"))

    def rotate_webhook(self, schedule_id: str) -> str:
        """Replace a webhook schedule's secret URL; returns the new path."""
        data = self._client.request("POST", f"/schedules/{schedule_id}/webhook-token")
        path: str = data["webhook_path"]
        return path

    def runs(self, schedule_id: str, *, limit: int = 50) -> builtins.list[Execution]:
        data = self._client.request(
            "GET", "/executions", params={"schedule_id": schedule_id, "limit": limit}
        )
        return [Execution.from_dict(e) for e in data]
