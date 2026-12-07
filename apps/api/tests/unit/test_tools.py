import ipaddress
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest

from clawstack.config.settings import Settings
from clawstack.tools.base import ToolContext, ToolError
from clawstack.tools.builtin import http_fetch
from clawstack.tools.builtin.calculator import evaluate
from clawstack.tools.builtin.files import resolve_in_workspace
from clawstack.tools.builtin.http_fetch import (
    HttpConfig,
    HttpFetch,
    domain_allowed,
    html_to_text,
    is_public_address,
)
from clawstack.tools.registry import default_registry

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("2 + 3 * 4", 14),
        ("(1 + 2) ** 3", 27),
        ("sqrt(16) + abs(-2)", 6.0),
        ("10 // 3", 3),
        ("max(1, 5, 3)", 5),
        ("-pi < 0", None),
    ],
)
def test_calculator(expression: str, expected: float | None) -> None:
    if expected is None:
        with pytest.raises(ToolError):
            evaluate(expression)
    else:
        assert evaluate(expression) == expected


@pytest.mark.parametrize(
    "expression",
    [
        "__import__('os').system('id')",
        "open('/etc/passwd')",
        "().__class__",
        "x",
        "'a' * 3",
        "9 ** 9999",
        "10 ** 300 * 10 ** 300",
        "1 / 0",
        "True + 1",
        "lambda: 1",
        "[1, 2]",
    ],
)
def test_calculator_rejects_unsafe_or_unbounded(expression: str) -> None:
    with pytest.raises(ToolError):
        evaluate(expression)


def test_workspace_paths_cannot_escape(tmp_path: Path) -> None:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (tmp_path / "secret.txt").write_text("secret")
    (workspace / "link.txt").symlink_to(tmp_path / "secret.txt")
    assert resolve_in_workspace(workspace, "notes/a.txt") == (workspace / "notes/a.txt").resolve()
    for bad in ["../secret.txt", "/etc/passwd", "a/../../secret.txt", "link.txt", "a\\b"]:
        with pytest.raises(ToolError):
            resolve_in_workspace(workspace, bad)


def test_domain_patterns() -> None:
    assert domain_allowed("example.com", ["example.com"])
    assert not domain_allowed("api.example.com", ["example.com"])
    assert domain_allowed("api.example.com", ["*.example.com"])
    assert domain_allowed("example.com", ["*.example.com"])
    assert not domain_allowed("evilexample.com", ["*.example.com"])
    assert domain_allowed("EXAMPLE.com.", ["example.com"])


@pytest.mark.parametrize(
    ("address", "public"),
    [
        ("8.8.8.8", True),
        ("127.0.0.1", False),
        ("10.1.2.3", False),
        ("169.254.169.254", False),
        ("192.168.0.1", False),
        ("::1", False),
        ("::ffff:127.0.0.1", False),
        ("fd00::1", False),
        ("100.64.0.1", False),
        ("2606:4700::1111", True),
    ],
)
def test_public_address_check(address: str, public: bool) -> None:
    assert is_public_address(ipaddress.ip_address(address)) is public


def test_http_config_requires_allowlist() -> None:
    with pytest.raises(ValueError):
        HttpConfig.model_validate({})
    with pytest.raises(ValueError):
        HttpConfig.model_validate({"allowed_domains": []})
    assert HttpConfig(allowed_domains=[" Example.COM. "]).allowed_domains == ["example.com"]


def test_html_to_text_drops_scripts() -> None:
    html = "<html><script>steal()</script><h1>Title</h1><p>Body <b>text</b></p></html>"
    assert html_to_text(html) == "Title\nBody\ntext"


def make_context(tmp_path: Path, **http: Any) -> ToolContext:
    settings = Settings(storage={"path": tmp_path}, tools={"http": http} if http else {})
    return ToolContext(
        execution_id=uuid.uuid4(),
        owner_id=uuid.uuid4(),
        agent_id=uuid.uuid4(),
        workspace=tmp_path / "ws",
        settings=settings,
        sessions=None,  # type: ignore[arg-type]
        providers=None,  # type: ignore[arg-type]
    )


def fake_dns(monkeypatch: pytest.MonkeyPatch, table: dict[str, str]) -> None:
    async def resolve(host: str, port: int) -> list[Any]:
        if host not in table:
            raise ToolError(f"Cannot resolve host {host}")
        return [ipaddress.ip_address(table[host])]

    monkeypatch.setattr(http_fetch, "resolve_host", resolve)


async def test_http_fetch_pins_address_and_follows_checked_redirects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_dns(monkeypatch, {"docs.example.com": "93.184.216.34", "evil.test": "93.184.216.35"})
    seen: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((str(request.url), request.headers["host"]))
        if request.url.path == "/start":
            return httpx.Response(302, headers={"location": "/page"})
        if request.url.path == "/away":
            return httpx.Response(302, headers={"location": "https://evil.test/x"})
        return httpx.Response(200, html="<p>Hello</p>")

    tool = HttpFetch(transport=httpx.MockTransport(handler))
    config = HttpConfig(allowed_domains=["docs.example.com"])
    context = make_context(tmp_path)

    result = await tool.run(tool.input_model(url="https://docs.example.com/start"), config, context)
    assert result.content == "Hello"
    assert result.url == "https://docs.example.com/page"
    assert seen[0] == ("https://93.184.216.34/start", "docs.example.com")

    with pytest.raises(ToolError, match="not in this agent's allowed_domains"):
        await tool.run(tool.input_model(url="https://docs.example.com/away"), config, context)


async def test_http_fetch_blocks_private_and_disallowed_targets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_dns(
        monkeypatch, {"internal.example.com": "10.0.0.5", "metadata.example.com": "169.254.169.254"}
    )
    tool = HttpFetch(transport=httpx.MockTransport(lambda r: httpx.Response(200, text="x")))
    config = HttpConfig(allowed_domains=["*.example.com"])
    context = make_context(tmp_path)
    for url in ["http://internal.example.com/", "http://metadata.example.com/latest"]:
        with pytest.raises(ToolError, match="non-public"):
            await tool.run(tool.input_model(url=url), config, context)
    for url in [
        "file:///etc/passwd",
        "ftp://a.example.com/",
        "http://user:pw@a.example.com/",
        "https://other.org/",
    ]:
        with pytest.raises(ToolError):
            await tool.run(tool.input_model(url=url), config, context)

    allowed = make_context(tmp_path, allow_private_networks=True)
    result = await tool.run(tool.input_model(url="http://internal.example.com/"), config, allowed)
    assert result.content == "x"


async def test_http_fetch_rejects_binary_and_truncates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_dns(monkeypatch, {"a.example.com": "93.184.216.34"})

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/bin":
            return httpx.Response(200, content=b"\x00", headers={"content-type": "image/png"})
        return httpx.Response(200, text="y" * 5000, headers={"content-type": "text/plain"})

    tool = HttpFetch(transport=httpx.MockTransport(handler))
    config = HttpConfig(allowed_domains=["a.example.com"])
    context = make_context(tmp_path, max_response_bytes=2048)
    with pytest.raises(ToolError, match="Unsupported content type"):
        await tool.run(tool.input_model(url="https://a.example.com/bin"), config, context)
    result = await tool.run(tool.input_model(url="https://a.example.com/t"), config, context)
    assert result.truncated is True
    assert len(result.content) == 2048


async def test_registry_validates_input_and_wraps_output(tmp_path: Path) -> None:
    registry = default_registry()
    context = make_context(tmp_path)
    assert await registry.execute("calculator", {"expression": "6*7"}, {}, context) == (
        '{"result": 42}'
    )
    with pytest.raises(ToolError, match="Invalid arguments"):
        await registry.execute("calculator", {}, {}, context)
    with pytest.raises(ToolError, match="not valid JSON"):
        await registry.execute("calculator", {"__invalid_arguments__": "{"}, {}, context)
    with pytest.raises(ToolError, match="Unknown tool"):
        await registry.execute("shell", {}, {}, context)


async def test_file_tools_round_trip(tmp_path: Path) -> None:
    registry = default_registry()
    context = make_context(tmp_path)
    await registry.execute("file_write", {"path": "notes/a.md", "content": "hi"}, {}, context)
    await registry.execute(
        "file_write", {"path": "notes/a.md", "content": " there", "append": True}, {}, context
    )
    read = await registry.execute("file_read", {"path": "notes/a.md"}, {}, context)
    assert '"content": "hi there"' in read
    listing = await registry.execute("file_list", {"path": "notes"}, {}, context)
    assert '"path": "notes/a.md"' in listing
    with pytest.raises(ToolError, match="escapes"):
        await registry.execute("file_read", {"path": "../../etc/passwd"}, {}, context)


async def test_clock_rejects_unknown_zone(tmp_path: Path) -> None:
    registry = default_registry()
    context = make_context(tmp_path)
    assert '"timezone": "Europe/Berlin"' in await registry.execute(
        "current_time", {"timezone": "Europe/Berlin"}, {}, context
    )
    with pytest.raises(ToolError, match="Unknown time zone"):
        await registry.execute("current_time", {"timezone": "Mars/Base"}, {}, context)
