"""Turn uploaded bytes into normalized text.

Supported: plain text, Markdown, HTML, CSV, JSON, PDF and DOCX. Everything here
treats input as hostile: sizes are capped, DOCX archives are checked for
decompression bombs, and XML with document type declarations is refused.
"""

import csv
import io
import json
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any
from xml.etree import ElementTree

from clawstack.tools.builtin.http_fetch import html_to_text

MAX_DOCX_XML_BYTES = 50_000_000
MAX_CSV_ROWS = 200_000
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class ExtractionError(Exception):
    """The document cannot be read. The message is shown to the user."""


@dataclass
class Extracted:
    text: str
    title: str = ""
    properties: dict[str, Any] = field(default_factory=dict)


FORMATS: dict[str, str] = {
    ".txt": "text",
    ".text": "text",
    ".log": "text",
    ".md": "markdown",
    ".markdown": "markdown",
    ".html": "html",
    ".htm": "html",
    ".csv": "csv",
    ".json": "json",
    ".pdf": "pdf",
    ".docx": "docx",
}
_BY_CONTENT_TYPE = {
    "text/plain": "text",
    "text/markdown": "markdown",
    "text/html": "html",
    "application/xhtml+xml": "html",
    "text/csv": "csv",
    "application/json": "json",
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
}


def detect_format(filename: str, content_type: str | None) -> str:
    suffix = PurePosixPath(filename.lower()).suffix
    if suffix in FORMATS:
        return FORMATS[suffix]
    base_type = (content_type or "").split(";")[0].strip().lower()
    if base_type in _BY_CONTENT_TYPE:
        return _BY_CONTENT_TYPE[base_type]
    supported = ", ".join(sorted({s.lstrip(".") for s in FORMATS}))
    raise ExtractionError(f"Unsupported file type {suffix or base_type!r}. Supported: {supported}")


def extract(data: bytes, fmt: str, filename: str) -> Extracted:
    match fmt:
        case "text":
            result = Extracted(_decode(data))
        case "markdown":
            text = _decode(data)
            result = Extracted(text, title=_markdown_title(text))
        case "html":
            raw = _decode(data)
            result = Extracted(html_to_text(raw), title=_html_title(raw))
        case "csv":
            result = Extracted(_csv_text(_decode(data)))
        case "json":
            result = Extracted(_json_text(_decode(data)))
        case "pdf":
            result = _pdf(data)
        case "docx":
            result = _docx(data)
        case _:
            raise ExtractionError(f"Unknown format {fmt}")
    result.text = normalize(result.text)
    if not result.text.strip():
        raise ExtractionError("The document contains no extractable text")
    result.title = (result.title or PurePosixPath(filename).stem)[:300]
    return result


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL.sub("", text)
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _decode(data: bytes) -> str:
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        if b"\x00" in data[:4096]:
            raise ExtractionError("The file looks binary, not text") from None
        return data.decode("latin-1")


def _markdown_title(text: str) -> str:
    match = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
    return match.group(1).strip() if match else ""


def _html_title(html: str) -> str:
    match = re.search(r"<title[^>]*>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
    return html_to_text(match.group(1)).strip() if match else ""


def _csv_text(text: str) -> str:
    try:
        dialect = csv.Sniffer().sniff(text[:4096])
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    header = next(reader, None)
    if not header:
        return ""
    lines = []
    for index, row in enumerate(reader):
        if index >= MAX_CSV_ROWS:
            raise ExtractionError(f"CSV has more than {MAX_CSV_ROWS} rows")
        pairs = [
            f"{name.strip()}: {value.strip()}"
            for name, value in zip(header, row, strict=False)
            if value.strip()
        ]
        if pairs:
            lines.append("; ".join(pairs))
    # Blank lines between rows let chunkers keep rows intact.
    return "\n\n".join(lines)


def _json_text(text: str) -> str:
    try:
        value = json.loads(text)
    except ValueError as exc:
        raise ExtractionError(f"Invalid JSON: {exc}") from exc
    return json.dumps(value, indent=2, ensure_ascii=False)


def _pdf(data: bytes) -> Extracted:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ExtractionError("The PDF is encrypted")
        parts: list[str] = []
        pages: list[list[int]] = []
        offset = 0
        for number, page in enumerate(reader.pages, start=1):
            text = normalize(page.extract_text() or "")
            if not text:
                continue
            if parts:
                offset += 2
            pages.append([number, offset])
            parts.append(text)
            offset += len(text)
        title = ""
        if reader.metadata and reader.metadata.title:
            title = str(reader.metadata.title)
    except PdfReadError as exc:
        raise ExtractionError(f"Cannot read PDF: {exc}") from exc
    # Offsets match the text exactly because each page is already normalized.
    return Extracted(
        "\n\n".join(parts),
        title=title,
        properties={"page_count": len(reader.pages), "page_offsets": pages},
    )


def _docx(data: bytes) -> Extracted:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ExtractionError("Not a valid DOCX file") from exc
    with archive:
        try:
            info = archive.getinfo("word/document.xml")
        except KeyError as exc:
            raise ExtractionError("DOCX has no word/document.xml") from exc
        if info.file_size > MAX_DOCX_XML_BYTES:
            raise ExtractionError("DOCX content is too large")
        xml = archive.read(info)
    if b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
        raise ExtractionError("DOCX contains a document type declaration, which is not allowed")
    try:
        root = ElementTree.fromstring(xml)  # noqa: S314 (DTDs rejected above)
    except ElementTree.ParseError as exc:
        raise ExtractionError(f"Cannot parse DOCX: {exc}") from exc
    lines: list[str] = []
    title = ""
    for paragraph in root.iter(f"{_W}p"):
        text = "".join(node.text or "" for node in paragraph.iter(f"{_W}t")).strip()
        if not text:
            continue
        style = paragraph.find(f"{_W}pPr/{_W}pStyle")
        level = _heading_level(style.get(f"{_W}val", "") if style is not None else "")
        if level:
            title = title or text
            lines.append(f"{'#' * level} {text}")
        else:
            lines.append(text)
    return Extracted("\n\n".join(lines), title=title)


def _heading_level(style: str) -> int:
    if style.lower() == "title":
        return 1
    match = re.fullmatch(r"(?i)heading\s?([1-6])", style)
    return int(match.group(1)) if match else 0
