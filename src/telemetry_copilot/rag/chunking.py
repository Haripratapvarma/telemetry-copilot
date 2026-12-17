"""Two chunking strategies, compared in scripts/eval_retrieval.py.

fixed:   sliding windows of N characters over the raw text. Simple, structure-blind.
heading: one chunk per markdown section, prefixed with the document title and the
         section path, so each chunk says what it is about. Long sections are split
         on paragraph boundaries. Table rows are also rewritten as sentences for search.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .corpus import Document


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    doc_id: str
    title: str
    doc_type: str
    device_model: str | None
    device_id: str | None
    section: str
    content: str        # the text shown to the LLM
    embed_text: str     # the text that is embedded and keyword-indexed


def _chunk(doc: Document, n: int, section: str, content: str, embed_text: str) -> Chunk:
    return Chunk(f"{doc.doc_id}#{n}", doc.doc_id, doc.title, doc.doc_type, doc.device_model,
                 doc.device_id, section, content, embed_text)


def chunk_fixed(doc: Document, size: int = 400, overlap: int = 80) -> list[Chunk]:
    if not 0 <= overlap < size:
        raise ValueError("overlap must be in [0, size)")
    text = re.sub(r"\s+", " ", doc.body).strip()
    chunks: list[Chunk] = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):  # end on a word boundary
            space = text.rfind(" ", start + size // 2, end)
            end = space if space != -1 else end
        piece = text[start:end].strip()
        chunks.append(_chunk(doc, len(chunks), "", piece, piece))
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return chunks


_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")


def chunk_by_heading(doc: Document, max_chars: int = 1200) -> list[Chunk]:
    sections: list[tuple[str, str]] = []
    path: list[tuple[int, str]] = []
    lines: list[str] = []
    current = ""

    def flush() -> None:
        body = "\n".join(lines).strip()
        if body:
            sections.append((current, body))

    for line in doc.body.splitlines():
        m = _HEADING.match(line)
        if m:
            flush()
            lines = []
            level, name = len(m.group(1)), m.group(2).strip()
            if level == 1:  # document title; already known
                path = []
                current = ""
                continue
            path = [(lv, nm) for lv, nm in path if lv < level] + [(level, name)]
            current = " > ".join(nm for _, nm in path)
        else:
            lines.append(line)
    flush()

    chunks: list[Chunk] = []
    for section, body in sections:
        for part in _split_long(body, max_chars):
            header = f"{doc.title}\n{section}" if section else doc.title
            embed = f"{header}\n{part}"
            rows = linearize_tables(part)
            if rows:
                embed += "\n" + "\n".join(rows)
            chunks.append(_chunk(doc, len(chunks), section, part, embed))
    return chunks


def linearize_tables(text: str) -> list[str]:
    """Turn markdown table rows into self-describing sentences for search.

    A row like "| Conveyor belt, 800 mm | CM-100 | 0 | 10 days |" says nothing about lead
    time on its own; the meaning lives in the header row. Rewriting it as
    "Conveyor belt, 800 mm. Used on: CM-100. ... Lead time if out of stock: 10 days."
    puts the column names next to the values, so keyword and vector search can match
    questions like "how long to get a new conveyor belt". Only the search text changes;
    the LLM still sees the original table.
    """
    out: list[str] = []
    header: list[str] | None = None
    for line in text.splitlines():
        line = line.strip()
        if not (line.startswith("|") and line.endswith("|")):
            header = None
            continue
        cells = [c.strip().strip("*") for c in line.strip("|").split("|")]
        if all(re.fullmatch(r":?-{3,}:?", c) for c in cells):
            continue  # separator row
        if header is None:
            header = cells
            continue
        parts = [cells[0]] + [f"{h}: {v}" for h, v in zip(header[1:], cells[1:], strict=False)
                              if h and v]
        out.append(". ".join(parts) + ".")
    return out


def _split_long(body: str, max_chars: int) -> list[str]:
    if len(body) <= max_chars:
        return [body]
    parts: list[str] = []
    buf = ""
    for para in body.split("\n\n"):
        if buf and len(buf) + len(para) + 2 > max_chars:
            parts.append(buf)
            buf = para
        else:
            buf = f"{buf}\n\n{para}" if buf else para
    if buf:
        parts.append(buf)
    return parts


CHUNKERS = {"fixed": chunk_fixed, "heading": chunk_by_heading}


def chunk_corpus(docs: list[Document], chunker: str) -> list[Chunk]:
    if chunker not in CHUNKERS:
        raise ValueError(f"unknown chunker {chunker!r}; choose from {list(CHUNKERS)}")
    return [c for d in docs for c in CHUNKERS[chunker](d)]
