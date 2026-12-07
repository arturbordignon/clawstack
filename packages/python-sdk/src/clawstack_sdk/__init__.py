"""Python client for the CLAWSTACK REST API."""

from clawstack_sdk.client import Client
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

__version__ = "0.1.0"

__all__ = [
    "Agent",
    "Approval",
    "ClawstackAPIError",
    "Client",
    "Collection",
    "Conversation",
    "Execution",
    "ExecutionFailedError",
    "KnowledgeDocument",
    "Memory",
    "Message",
    "Provider",
    "Schedule",
    "SearchHit",
    "StreamEvent",
    "TraceEvent",
]
