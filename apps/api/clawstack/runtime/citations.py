"""Checks the citations in a final answer against what retrieval returned.

A citation counts as verified only if a ``knowledge_search`` result in the
conversation carried that ref. Anything else is reported as unverified rather
than shown as a source.
"""

import json
import re
from typing import Any

from clawstack.chat.models import Message

CITATION = re.compile(r"\[(c:[0-9a-f]{10})\]")
SEARCH_TOOL = "knowledge_search"


def retrieved_sources(messages: list[Message]) -> dict[str, dict[str, Any]]:
    sources: dict[str, dict[str, Any]] = {}
    for message in messages:
        if message.role != "tool" or message.tool_name != SEARCH_TOOL or message.is_error:
            continue
        try:
            results = json.loads(message.content).get("results", [])
        except (ValueError, AttributeError):
            continue
        for result in results:
            ref = result.get("ref")
            if isinstance(ref, str):
                sources[ref] = {
                    "ref": ref,
                    "document": result.get("document"),
                    "document_id": result.get("document_id"),
                    "chunk_id": result.get("chunk_id"),
                    "location": result.get("location") or {},
                    "text": str(result.get("text", ""))[:500],
                }
    return sources


def check_citations(output: str, messages: list[Message]) -> dict[str, Any] | None:
    """Return ``{"sources": [...], "unverified": [...]}``, or ``None`` when the run
    neither searched nor cited anything."""
    sources = retrieved_sources(messages)
    cited = list(dict.fromkeys(CITATION.findall(output)))
    if not cited and not sources:
        return None
    return {
        "sources": [sources[ref] for ref in cited if ref in sources],
        "unverified": [ref for ref in cited if ref not in sources],
        "retrieved": len(sources),
    }
