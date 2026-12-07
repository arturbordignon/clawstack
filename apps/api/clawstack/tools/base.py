"""Tool interface.

A tool declares typed input and output models (their JSON Schemas are sent to the
model and shown in the catalog), an optional per-agent configuration model, a risk
level and a timeout. Tools never see other users' data: the context they receive
is scoped to one execution.
"""

import enum
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from clawstack.config.settings import Settings
from clawstack.providers.factory import ProviderFactory


class ToolRisk(enum.StrEnum):
    READ = "read"
    """Reads data the agent already has access to."""
    WRITE = "write"
    """Changes stored data."""
    NETWORK = "network"
    """Contacts external systems."""


class ToolError(Exception):
    """An expected failure. The message is returned to the model as the tool result."""


class NoConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")


@dataclass(frozen=True)
class ToolContext:
    execution_id: uuid.UUID
    owner_id: uuid.UUID
    agent_id: uuid.UUID | None
    workspace: Path
    settings: Settings
    sessions: async_sessionmaker[AsyncSession]
    providers: ProviderFactory


class Tool[InputT: BaseModel, OutputT: BaseModel, ConfigT: BaseModel](ABC):
    name: ClassVar[str]
    description: ClassVar[str]
    input_model: type[InputT]
    output_model: type[OutputT]
    config_model: type[ConfigT]
    risk: ClassVar[ToolRisk] = ToolRisk.READ
    timeout_seconds: ClassVar[float] = 30.0

    @abstractmethod
    async def run(self, arguments: InputT, config: ConfigT, context: ToolContext) -> OutputT: ...

    def input_schema(self) -> dict[str, Any]:
        return _clean_schema(self.input_model.model_json_schema())

    def output_schema(self) -> dict[str, Any]:
        return _clean_schema(self.output_model.model_json_schema())

    def config_schema(self) -> dict[str, Any]:
        return _clean_schema(self.config_model.model_json_schema())


def _clean_schema(schema: dict[str, Any]) -> dict[str, Any]:
    schema = dict(schema)
    schema.pop("title", None)
    return schema


AnyTool = Tool[Any, Any, Any]
