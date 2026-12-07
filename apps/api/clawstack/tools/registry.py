import asyncio
import json
from typing import Any

from pydantic import BaseModel, ValidationError

from clawstack.knowledge.tools import KnowledgeSearch
from clawstack.memory.tools import MemorySave, MemorySearch
from clawstack.providers.base import ToolSpec
from clawstack.tools.base import AnyTool, ToolContext, ToolError
from clawstack.tools.builtin.calculator import Calculator
from clawstack.tools.builtin.clock import Clock
from clawstack.tools.builtin.files import FileList, FileRead, FileWrite
from clawstack.tools.builtin.http_fetch import HttpFetch

MAX_RESULT_CHARS = 50_000


class ToolRegistry:
    def __init__(self, tools: list[AnyTool]) -> None:
        self._tools = {tool.name: tool for tool in tools}

    def __contains__(self, name: str) -> bool:
        return name in self._tools

    def all(self) -> list[AnyTool]:
        return sorted(self._tools.values(), key=lambda t: t.name)

    def get(self, name: str) -> AnyTool:
        try:
            return self._tools[name]
        except KeyError:
            raise ToolError(f"Unknown tool {name!r}") from None

    def validate_config(self, name: str, config: dict[str, Any]) -> dict[str, Any]:
        """Validate an agent's configuration for one tool; raise ``ValueError`` if invalid."""
        tool = self.get(name)
        try:
            validated: BaseModel = tool.config_model.model_validate(config)
        except ValidationError as exc:
            raise ValueError(f"invalid configuration for tool {name!r}: {exc}") from exc
        return validated.model_dump(mode="json")

    def spec(self, name: str) -> ToolSpec:
        tool = self.get(name)
        return ToolSpec(
            name=tool.name, description=tool.description, parameters=tool.input_schema()
        )

    async def execute(
        self, name: str, arguments: dict[str, Any], config: dict[str, Any], context: ToolContext
    ) -> str:
        """Run a tool and return its JSON-encoded output. Raises ``ToolError`` on
        invalid input, timeout or an expected tool failure."""
        tool = self.get(name)
        if "__invalid_arguments__" in arguments:
            raise ToolError("Tool arguments were not valid JSON")
        try:
            parsed = tool.input_model.model_validate(arguments)
        except ValidationError as exc:
            raise ToolError(f"Invalid arguments: {_summarize(exc)}") from exc
        tool_config = tool.config_model.model_validate(config)
        try:
            async with asyncio.timeout(tool.timeout_seconds):
                output: BaseModel = await tool.run(parsed, tool_config, context)
        except TimeoutError as exc:
            raise ToolError(f"Tool timed out after {tool.timeout_seconds:g}s") from exc
        result = json.dumps(output.model_dump(mode="json"), ensure_ascii=False)
        if len(result) > MAX_RESULT_CHARS:
            result = result[:MAX_RESULT_CHARS] + "... [truncated]"
        return result


def _summarize(exc: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(str(p) for p in e['loc']) or 'input'}: {e['msg']}"
        for e in exc.errors(include_url=False, include_input=False)
    )


def default_registry() -> ToolRegistry:
    return ToolRegistry(
        [
            Calculator(),
            Clock(),
            FileRead(),
            FileWrite(),
            FileList(),
            HttpFetch(),
            KnowledgeSearch(),
            MemorySearch(),
            MemorySave(),
        ]
    )
