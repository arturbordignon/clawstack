"""File tools confined to the agent's workspace directory
(``<storage.path>/workspaces/<owner>/<agent>``)."""

import asyncio
from pathlib import Path, PurePosixPath
from typing import Annotated

from pydantic import BaseModel, Field

from clawstack.tools.base import NoConfig, Tool, ToolContext, ToolError, ToolRisk

MAX_LIST_ENTRIES = 500
RelativePath = Annotated[str, Field(min_length=1, max_length=500)]


def resolve_in_workspace(workspace: Path, relative: str) -> Path:
    """Resolve ``relative`` inside ``workspace``; reject anything that escapes it,
    including through symlinks."""
    pure = PurePosixPath(relative)
    if pure.is_absolute() or "\\" in relative or "\x00" in relative:
        raise ToolError("Paths must be relative to the workspace")
    root = workspace.resolve()
    target = (root / pure).resolve()
    if target != root and not target.is_relative_to(root):
        raise ToolError("Path escapes the workspace")
    return target


class ReadInput(BaseModel):
    path: RelativePath


class ReadOutput(BaseModel):
    path: str
    content: str
    size_bytes: int


class FileRead(Tool[ReadInput, ReadOutput, NoConfig]):
    name = "file_read"
    description = "Read a UTF-8 text file from the agent's workspace."
    input_model = ReadInput
    output_model = ReadOutput
    config_model = NoConfig
    timeout_seconds = 10.0

    async def run(self, arguments: ReadInput, config: NoConfig, context: ToolContext) -> ReadOutput:
        path = resolve_in_workspace(context.workspace, arguments.path)
        if not path.is_file():
            raise ToolError(f"No such file: {arguments.path}")
        size = path.stat().st_size
        limit = context.settings.tools.workspace_max_file_bytes
        if size > limit:
            raise ToolError(f"File is larger than the {limit} byte limit")
        data = await asyncio.to_thread(path.read_bytes)
        try:
            content = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ToolError("File is not valid UTF-8 text") from exc
        return ReadOutput(path=arguments.path, content=content, size_bytes=size)


class WriteInput(BaseModel):
    path: RelativePath
    content: Annotated[str, Field(max_length=5_000_000)]
    append: bool = False


class WriteOutput(BaseModel):
    path: str
    size_bytes: int


class FileWrite(Tool[WriteInput, WriteOutput, NoConfig]):
    name = "file_write"
    description = "Create, overwrite or append to a UTF-8 text file in the agent's workspace."
    input_model = WriteInput
    output_model = WriteOutput
    config_model = NoConfig
    risk = ToolRisk.WRITE
    timeout_seconds = 10.0

    async def run(
        self, arguments: WriteInput, config: NoConfig, context: ToolContext
    ) -> WriteOutput:
        path = resolve_in_workspace(context.workspace, arguments.path)
        if path == context.workspace.resolve() or path.is_dir():
            raise ToolError("Path is a directory")
        encoded = arguments.content.encode("utf-8")
        existing = path.stat().st_size if arguments.append and path.is_file() else 0
        limit = context.settings.tools.workspace_max_file_bytes
        if existing + len(encoded) > limit:
            raise ToolError(f"File would exceed the {limit} byte limit")
        await asyncio.to_thread(_write, path, encoded, arguments.append)
        return WriteOutput(path=arguments.path, size_bytes=path.stat().st_size)


def _write(path: Path, data: bytes, append: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab" if append else "wb") as handle:
        handle.write(data)


class ListInput(BaseModel):
    path: Annotated[str, Field(max_length=500)] = "."


class ListEntry(BaseModel):
    path: str
    type: str
    size_bytes: int | None


class ListOutput(BaseModel):
    entries: list[ListEntry]
    truncated: bool


class FileList(Tool[ListInput, ListOutput, NoConfig]):
    name = "file_list"
    description = "List files and directories in the agent's workspace."
    input_model = ListInput
    output_model = ListOutput
    config_model = NoConfig
    timeout_seconds = 10.0

    async def run(self, arguments: ListInput, config: NoConfig, context: ToolContext) -> ListOutput:
        context.workspace.mkdir(parents=True, exist_ok=True)
        root = context.workspace.resolve()
        directory = resolve_in_workspace(context.workspace, arguments.path)
        if not directory.is_dir():
            raise ToolError(f"No such directory: {arguments.path}")
        entries: list[ListEntry] = []
        for child in sorted(directory.iterdir()):
            if len(entries) >= MAX_LIST_ENTRIES:
                return ListOutput(entries=entries, truncated=True)
            relative = (
                child.resolve().relative_to(root) if child.resolve().is_relative_to(root) else None
            )
            if relative is None:
                continue
            is_file = child.is_file()
            entries.append(
                ListEntry(
                    path=str(relative),
                    type="file" if is_file else "directory",
                    size_bytes=child.stat().st_size if is_file else None,
                )
            )
        return ListOutput(entries=entries, truncated=False)
