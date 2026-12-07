"""Split normalized text into chunks with character offsets.

Offsets always index into the document text, so a chunk can be traced back to
its exact location (and page, for PDFs).
"""

import re
from dataclasses import dataclass

from clawstack.knowledge.models import ChunkingStrategy

_SEPARATORS = ["\n\n", "\n", ". ", " "]
_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$", re.MULTILINE)

Span = tuple[int, int]


@dataclass(frozen=True)
class TextChunk:
    text: str
    start: int
    end: int
    heading: str | None = None


def chunk_text(text: str, strategy: ChunkingStrategy, size: int, overlap: int) -> list[TextChunk]:
    if size < 50:
        raise ValueError("chunk size must be at least 50 characters")
    if not 0 <= overlap < size:
        raise ValueError("overlap must be at least 0 and smaller than the chunk size")
    match strategy:
        case ChunkingStrategy.FIXED:
            spans = _fixed(text, size, overlap)
            return _build(text, spans)
        case ChunkingStrategy.RECURSIVE:
            return _build(text, _recursive(text, 0, len(text), size, overlap))
        case ChunkingStrategy.MARKDOWN:
            return _markdown(text, size, overlap)


def _fixed(text: str, size: int, overlap: int) -> list[Span]:
    spans: list[Span] = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            # Prefer to break at whitespace in the last fifth of the window.
            cut = text.rfind(" ", start + size * 4 // 5, end)
            newline = text.rfind("\n", start + size * 4 // 5, end)
            cut = max(cut, newline)
            if cut > start:
                end = cut
        spans.append((start, end))
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return spans


def _recursive(text: str, start: int, end: int, size: int, overlap: int) -> list[Span]:
    pieces = _split(text, start, end, size, _SEPARATORS)
    return _merge(pieces, size, overlap)


def _split(text: str, start: int, end: int, size: int, separators: list[str]) -> list[Span]:
    if end - start <= size:
        return [(start, end)]
    if not separators:
        return [(i, min(i + size, end)) for i in range(start, end, size)]
    separator, rest = separators[0], separators[1:]
    pieces: list[Span] = []
    cursor = start
    while cursor < end:
        found = text.find(separator, cursor, end)
        stop = end if found == -1 else found + len(separator)
        pieces.append((cursor, stop))
        cursor = stop
    result: list[Span] = []
    for piece_start, piece_end in pieces:
        if piece_end - piece_start > size:
            result.extend(_split(text, piece_start, piece_end, size, rest))
        else:
            result.append((piece_start, piece_end))
    return result


def _merge(pieces: list[Span], size: int, overlap: int) -> list[Span]:
    """Join consecutive pieces up to ``size``; each new chunk starts with trailing
    pieces of the previous one totalling at most ``overlap`` characters."""
    chunks: list[Span] = []
    current: list[Span] = []
    for piece in pieces:
        length = piece[1] - piece[0]
        if current and piece[1] - current[0][0] > size:
            chunks.append((current[0][0], current[-1][1]))
            carried: list[Span] = []
            total = 0
            for previous in reversed(current):
                previous_length = previous[1] - previous[0]
                if total + previous_length > overlap or total + previous_length + length > size:
                    break
                carried.insert(0, previous)
                total += previous_length
            current = carried
        current.append(piece)
    if current:
        chunks.append((current[0][0], current[-1][1]))
    return chunks


def _markdown(text: str, size: int, overlap: int) -> list[TextChunk]:
    matches = list(_HEADING.finditer(text))
    sections: list[tuple[int, int, str | None]] = []
    stack: list[tuple[int, str]] = []
    first = matches[0].start() if matches else len(text)
    if first > 0:
        sections.append((0, first, None))
    for index, match in enumerate(matches):
        level = len(match.group(1))
        stack = [(lvl, title) for lvl, title in stack if lvl < level]
        stack.append((level, match.group(2).strip()))
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        sections.append((match.start(), end, " > ".join(title for _, title in stack)))
    chunks: list[TextChunk] = []
    for start, end, heading in sections:
        for chunk in _build(text, _recursive(text, start, end, size, overlap)):
            chunks.append(TextChunk(chunk.text, chunk.start, chunk.end, heading))
    return chunks


def _build(text: str, spans: list[Span]) -> list[TextChunk]:
    chunks = []
    for start, end in spans:
        while start < end and text[start].isspace():
            start += 1
        while end > start and text[end - 1].isspace():
            end -= 1
        if end > start:
            chunks.append(TextChunk(text[start:end], start, end))
    return chunks


def page_for_offset(page_offsets: list[list[int]], offset: int) -> int | None:
    """The PDF page containing ``offset``, from ``[[page, start], ...]``."""
    page = None
    for number, start in page_offsets:
        if start > offset:
            break
        page = number
    return page
