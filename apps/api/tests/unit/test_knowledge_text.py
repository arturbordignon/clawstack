import io
import json
import zipfile

import pytest

from clawstack.knowledge.chunking import chunk_text, page_for_offset
from clawstack.knowledge.extract import ExtractionError, detect_format, extract, normalize
from clawstack.knowledge.models import ChunkingStrategy


def make_pdf(pages: list[str]) -> bytes:
    """A minimal valid PDF with one line of Helvetica text per page."""
    objects: list[bytes] = []
    kids = " ".join(f"{3 + 2 * i} 0 R" for i in range(len(pages)))
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    font_ref = 3 + 2 * len(pages)
    for i, text in enumerate(pages):
        content = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {4 + 2 * i} 0 R "
            f"/Resources << /Font << /F1 {font_ref} 0 R >> >> >>".encode()
        )
        objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % number + body + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for offset in offsets:
        out.write(b"%010d 00000 n \n" % offset)
    out.write(
        b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    )
    return out.getvalue()


def make_docx(paragraphs: list[tuple[str | None, str]], extra: bytes = b"") -> bytes:
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    body = ""
    for style, text in paragraphs:
        props = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
        body += f"<w:p>{props}<w:r><w:t>{text}</w:t></w:r></w:p>"
    xml = extra + f"<w:document {ns}><w:body>{body}</w:body></w:document>".encode()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", xml)
    return buffer.getvalue()


def test_detect_format() -> None:
    assert detect_format("Notes.MD", None) == "markdown"
    assert detect_format("upload", "application/pdf") == "pdf"
    with pytest.raises(ExtractionError, match="Unsupported"):
        detect_format("tool.exe", "application/octet-stream")


def test_normalize_text() -> None:
    assert normalize("a\r\nb  \n\n\n\nc\x00") == "a\nb\n\nc"


def test_text_markdown_html_csv_json() -> None:
    assert extract(b"\xef\xbb\xbfhello", "text", "a.txt").text == "hello"
    md = extract(b"# Handbook\n\nIntro", "markdown", "h.md")
    assert md.title == "Handbook"
    html = extract(b"<title>Page</title><script>x()</script><p>Body</p>", "html", "p.html")
    assert (html.title, html.text) == ("Page", "Page\nBody")
    rows = extract(b"name,team\nAda,core\nBo,web\n", "csv", "t.csv").text
    assert rows == "name: Ada; team: core\n\nname: Bo; team: web"
    assert json.loads(extract(b'{"a": [1, 2]}', "json", "d.json").text) == {"a": [1, 2]}
    with pytest.raises(ExtractionError, match="Invalid JSON"):
        extract(b"{", "json", "d.json")
    with pytest.raises(ExtractionError, match="no extractable text"):
        extract(b"   \n", "text", "e.txt")
    assert extract(b"plain", "text", "My notes.txt").title == "My notes"


def test_pdf_pages_and_offsets() -> None:
    result = extract(make_pdf(["Vacation policy", "Deployment steps"]), "pdf", "h.pdf")
    assert result.text == "Vacation policy\n\nDeployment steps"
    offsets = result.properties["page_offsets"]
    assert offsets == [[1, 0], [2, 17]]
    assert page_for_offset(offsets, result.text.index("Deployment")) == 2
    assert page_for_offset(offsets, 3) == 1
    with pytest.raises(ExtractionError, match="Cannot read PDF"):
        extract(b"%PDF-1.4 garbage", "pdf", "bad.pdf")


def test_docx_headings_become_markdown() -> None:
    data = make_docx([("Title", "Handbook"), ("Heading2", "Leave"), (None, "Twenty days.")])
    result = extract(data, "docx", "h.docx")
    assert result.text == "# Handbook\n\n## Leave\n\nTwenty days."
    assert result.title == "Handbook"


def test_docx_rejects_entities_and_bad_archives() -> None:
    bomb = b'<?xml version="1.0"?><!DOCTYPE d [<!ENTITY a "aaaa">]>'
    with pytest.raises(ExtractionError, match="document type declaration"):
        extract(make_docx([(None, "x")], extra=bomb), "docx", "x.docx")
    with pytest.raises(ExtractionError, match="Not a valid DOCX"):
        extract(b"not a zip", "docx", "x.docx")


SAMPLE = (
    "# Handbook\n\nWelcome to the team. "
    + "This paragraph explains the basics of working here. " * 6
    + "\n\n## Leave\n\nEveryone gets twenty days of paid leave per year. "
    + "Unused days carry over once. " * 5
    + "\n\n### Sick leave\n\nSick leave is separate and unlimited within reason."
    + "\n\n## Deployments\n\nDeploy on weekdays before 3 pm. "
    + "Every deploy needs a reviewed pull request. " * 8
)


@pytest.mark.parametrize("strategy", list(ChunkingStrategy))
@pytest.mark.parametrize(("size", "overlap"), [(200, 0), (300, 60), (120, 40)])
def test_chunk_invariants(strategy: ChunkingStrategy, size: int, overlap: int) -> None:
    chunks = chunk_text(SAMPLE, strategy, size, overlap)
    assert chunks
    covered: set[int] = set()
    for chunk in chunks:
        assert SAMPLE[chunk.start : chunk.end] == chunk.text
        assert len(chunk.text) <= size
        assert chunk.text == chunk.text.strip()
        covered.update(range(chunk.start, chunk.end))
    missing = [i for i, ch in enumerate(SAMPLE) if not ch.isspace() and i not in covered]
    assert missing == []


def test_recursive_overlap_repeats_text() -> None:
    chunks = chunk_text(SAMPLE, ChunkingStrategy.RECURSIVE, 200, 80)
    assert any(chunks[i].end > chunks[i + 1].start for i in range(len(chunks) - 1))
    no_overlap = chunk_text(SAMPLE, ChunkingStrategy.RECURSIVE, 200, 0)
    assert all(no_overlap[i].end <= no_overlap[i + 1].start for i in range(len(no_overlap) - 1))


def test_markdown_records_heading_paths() -> None:
    chunks = chunk_text(SAMPLE, ChunkingStrategy.MARKDOWN, 400, 0)
    headings = [c.heading for c in chunks]
    assert "Handbook > Leave > Sick leave" in headings
    assert "Handbook > Deployments" in headings
    sick = next(c for c in chunks if c.heading == "Handbook > Leave > Sick leave")
    assert "unlimited" in sick.text


def test_chunking_rejects_bad_parameters() -> None:
    with pytest.raises(ValueError, match="at least 50"):
        chunk_text("x", ChunkingStrategy.FIXED, 10, 0)
    with pytest.raises(ValueError, match="overlap"):
        chunk_text("x", ChunkingStrategy.FIXED, 100, 100)
