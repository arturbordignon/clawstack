import asyncio
import json
import time
from pathlib import Path
from typing import Any

import pytest

from clawstack.chat.models import Message
from clawstack.runtime.citations import check_citations
from tests.integration.conftest import Api, make_agent, make_member, run

pytestmark = pytest.mark.anyio

FIXTURES = Path(__file__).parent.parent / "fixtures" / "knowledge"
CORPUS = [
    "leave-policy.md",
    "deployment-guide.md",
    "security-incidents.md",
    "expenses.csv",
    "onboarding.html",
]


async def upload(
    api: Api, collection_id: str, name: str, data: bytes | None = None, expect: int = 202
) -> Any:
    response = await api.client.post(
        f"/api/v1/collections/{collection_id}/documents",
        params={"filename": name},
        content=data if data is not None else (FIXTURES / name).read_bytes(),
        headers={**api.headers, "Content-Type": "application/octet-stream"},
    )
    assert response.status_code == expect, response.text
    return response.json()


async def wait_ready(
    api: Api, document_id: str, statuses: tuple[str, ...] = ("ready", "failed"), seconds: float = 15
) -> dict[str, Any]:
    deadline = time.monotonic() + seconds
    while True:
        document: dict[str, Any] = await api.get(f"/documents/{document_id}")
        if document["status"] in statuses:
            return document
        assert time.monotonic() < deadline, f"document stuck in {document['status']}"
        await asyncio.sleep(0.1)


async def make_collection(api: Api, provider: dict[str, Any], **overrides: Any) -> dict[str, Any]:
    body = {
        "name": "Handbook",
        "embedding_provider_id": provider["id"],
        "embedding_model": "scripted-embed",
        "chunking": {"strategy": "markdown", "chunk_size": 400, "chunk_overlap": 0},
        **overrides,
    }
    collection: dict[str, Any] = await api.post("/collections", body, expect=201)
    return collection


async def load_corpus(api: Api, provider: dict[str, Any], **overrides: Any) -> dict[str, Any]:
    collection = await make_collection(api, provider, **overrides)
    for name in CORPUS:
        document = await upload(api, collection["id"], name)
        ready = await wait_ready(api, document["id"])
        assert ready["status"] == "ready", ready
    refreshed: dict[str, Any] = await api.get(f"/collections/{collection['id']}")
    return refreshed


async def test_ingestion_extracts_chunks_and_metadata(
    member: Api, scripted_provider: dict[str, Any]
) -> None:
    collection = await load_corpus(member, scripted_provider)
    assert collection["document_count"] == 5
    assert collection["embedding_dimensions"] == 256
    documents = {
        d["filename"]: d for d in await member.get(f"/collections/{collection['id']}/documents")
    }
    assert documents["onboarding.html"]["title"] == "Onboarding checklist"
    assert documents["leave-policy.md"]["title"] == "Leave policy"
    chunks = await member.get(f"/documents/{documents['leave-policy.md']['id']}/chunks")
    assert {c["location"].get("heading") for c in chunks} >= {
        "Leave policy > Annual leave",
        "Leave policy > Sick leave",
    }
    html_chunks = await member.get(f"/documents/{documents['onboarding.html']['id']}/chunks")
    assert all("trackVisit" not in c["text"] for c in html_chunks)


async def test_upload_validation(member: Api, scripted_provider: dict[str, Any]) -> None:
    collection = await make_collection(member, scripted_provider)
    await upload(member, collection["id"], "leave-policy.md")
    duplicate = await upload(
        member, collection["id"], "copy.md", (FIXTURES / "leave-policy.md").read_bytes(), expect=409
    )
    assert "already contains" in duplicate["error"]["message"]
    unsupported = await upload(member, collection["id"], "tool.exe", b"MZ", expect=422)
    assert "Unsupported file type" in unsupported["error"]["message"]
    await upload(member, collection["id"], "empty.txt", b"", expect=422)
    bad = await upload(member, collection["id"], "broken.json", b"{not json")
    failed = await wait_ready(member, bad["id"])
    assert failed["status"] == "failed"
    assert "Invalid JSON" in failed["error"]


async def test_collections_are_private(
    admin: Api, member: Api, scripted_provider: dict[str, Any]
) -> None:
    collection = await make_collection(member, scripted_provider)
    document = await upload(member, collection["id"], "leave-policy.md")
    other = await make_member(admin, "outsider@example.com")
    await other.get(f"/collections/{collection['id']}", expect=404)
    await other.get(f"/documents/{document['id']}", expect=404)
    await other.post(f"/collections/{collection['id']}/search", {"query": "leave"}, expect=404)
    assert await other.get("/collections") == []


async def test_providers_without_embeddings_are_rejected(admin: Api, member: Api) -> None:
    anthropic = await admin.post(
        "/providers",
        {"name": "claude", "kind": "anthropic", "api_key": "sk-ant-test-123456"},
        expect=201,
    )
    response = await member.post(
        "/collections",
        {"name": "x", "embedding_provider_id": anthropic["id"], "embedding_model": "m"},
        expect=422,
    )
    assert "do not offer embeddings" in response["error"]["message"]


async def test_hybrid_search_finds_the_right_chunk(
    member: Api, scripted_provider: dict[str, Any]
) -> None:
    collection = await load_corpus(member, scripted_provider)
    hits = await member.post(
        f"/collections/{collection['id']}/search",
        {"query": "how many days of paid annual leave", "limit": 3},
    )
    assert "24 days of paid annual leave" in hits[0]["text"]
    assert hits[0]["ref"].startswith("c:") and len(hits[0]["ref"]) == 12
    assert hits[0]["location"]["heading"] == "Leave policy > Annual leave"
    assert hits[0]["document_title"] == "Leave policy"


async def test_retrieval_evaluation_meets_baseline(
    member: Api, scripted_provider: dict[str, Any]
) -> None:
    """Baselines measured with the word-hashing test embedder on this corpus:
    hybrid recall@3 1.0 and MRR 0.89, vector recall@3 0.93 and MRR 0.82. A drop
    means a regression in extraction, chunking, ranking or fusion."""
    collection = await load_corpus(member, scripted_provider)
    cases = json.loads((FIXTURES / "eval-cases.json").read_text())
    reports = {}
    for mode in ("vector", "hybrid"):
        reports[mode] = await member.post(
            f"/collections/{collection['id']}/evaluate",
            {"cases": cases, "limit": 3, "mode": mode},
        )
    hybrid, vector = reports["hybrid"], reports["vector"]
    assert hybrid["case_count"] == len(cases)
    assert hybrid["recall_at_k"] >= 0.95, hybrid
    assert hybrid["mrr"] >= 0.85, hybrid
    assert vector["recall_at_k"] >= 0.9, vector
    assert vector["mrr"] >= 0.78, vector
    assert hybrid["mrr"] >= vector["mrr"]
    missed = [r["query"] for r in hybrid["results"] if r["hit_rank"] is None]
    print(
        f"hybrid recall@3={hybrid['recall_at_k']} mrr={hybrid['mrr']} missed={missed}; "
        f"vector recall@3={vector['recall_at_k']} mrr={vector['mrr']}"
    )


async def test_changing_chunking_reprocesses_documents(
    member: Api, scripted_provider: dict[str, Any]
) -> None:
    collection = await make_collection(member, scripted_provider)
    document = await upload(member, collection["id"], "deployment-guide.md")
    before = await wait_ready(member, document["id"])
    await member.patch(
        f"/collections/{collection['id']}",
        {"chunking": {"strategy": "fixed", "chunk_size": 120, "chunk_overlap": 20}},
    )
    after = await wait_ready(member, document["id"])
    assert after["status"] == "ready"
    assert after["chunk_count"] > before["chunk_count"]


async def test_reprocess_and_delete_document(
    member: Api, scripted_provider: dict[str, Any]
) -> None:
    collection = await make_collection(member, scripted_provider)
    document = await upload(member, collection["id"], "expenses.csv")
    await wait_ready(member, document["id"])
    await member.post(f"/documents/{document['id']}/reprocess")
    assert (await wait_ready(member, document["id"]))["status"] == "ready"
    await member.delete(f"/documents/{document['id']}")
    assert (await member.get(f"/collections/{collection['id']}"))["chunk_count"] == 0


async def test_url_ingestion_blocks_private_addresses(
    member: Api, scripted_provider: dict[str, Any]
) -> None:
    collection = await make_collection(member, scripted_provider)
    for url in [
        "http://127.0.0.1:8000/healthz",
        "http://169.254.169.254/latest/meta-data",
        "file:///etc/passwd",
    ]:
        response = await member.post(
            f"/collections/{collection['id']}/documents/from-url", {"url": url}, expect=422
        )
        assert "Cannot fetch" in response["error"]["message"]


async def test_agent_searches_knowledge_and_records_sources(
    member: Api, scripted_provider: dict[str, Any]
) -> None:
    collection = await load_corpus(member, scripted_provider)
    agent = await make_agent(
        member,
        scripted_provider,
        tools=[{"name": "knowledge_search", "config": {"collection_ids": [collection["id"]]}}],
    )
    execution = await run(
        member, agent, '/tool knowledge_search {"query": "severity 1 response time"}'
    )
    done = await member.wait(execution["id"])
    assert done["status"] == "succeeded", done
    detail = await member.get(f"/executions/{execution['id']}")
    assert detail["citations"]["retrieved"] > 0
    assert detail["citations"]["unverified"] == []
    assert "citations" in [e["type"] for e in await member.events(execution["id"])]


async def test_knowledge_search_rejects_foreign_collections(
    admin: Api, member: Api, scripted_provider: dict[str, Any]
) -> None:
    other = await make_member(admin, "owner2@example.com")
    foreign = await make_collection(other, scripted_provider)
    agent = await make_agent(
        member,
        scripted_provider,
        tools=[{"name": "knowledge_search", "config": {"collection_ids": [foreign["id"]]}}],
    )
    done = await member.wait(
        (await run(member, agent, '/tool knowledge_search {"query": "anything"}'))["id"]
    )
    messages = await member.get(f"/conversations/{done['conversation_id']}/messages")
    result = next(m for m in messages if m["role"] == "tool")
    assert result["is_error"] is True
    assert "not found" in result["content"]


def _tool_message(results: list[dict[str, Any]]) -> Message:
    return Message(
        role="tool",
        tool_name="knowledge_search",
        is_error=False,
        content=json.dumps({"results": results}),
    )


def test_citations_are_checked_against_retrieved_refs() -> None:
    retrieved = _tool_message(
        [
            {
                "ref": "c:0123456789",
                "document": "Leave policy",
                "document_id": "d1",
                "chunk_id": "k1",
                "location": {"heading": "Annual leave"},
                "text": "24 days",
            },
        ]
    )
    report = check_citations(
        "You get 24 days [c:0123456789]. Also see [c:ffffffffff].", [retrieved]
    )
    assert report is not None
    assert [s["ref"] for s in report["sources"]] == ["c:0123456789"]
    assert report["unverified"] == ["c:ffffffffff"]
    assert check_citations("No sources here.", []) is None
    errored = Message(
        role="tool",
        tool_name="knowledge_search",
        is_error=True,
        content='{"results": [{"ref": "c:aaaaaaaaaa"}]}',
    )
    assert check_citations("[c:aaaaaaaaaa]", [errored]) == {
        "sources": [],
        "unverified": ["c:aaaaaaaaaa"],
        "retrieved": 0,
    }
