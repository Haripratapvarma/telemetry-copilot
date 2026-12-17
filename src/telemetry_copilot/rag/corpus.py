"""Load the markdown document corpus.

Each document starts with a small front-matter block:

    ---
    doc_id: MAN-CP200
    title: CP-200 Centrifugal Pump - Operation and Maintenance Manual
    doc_type: manual
    device_model: CP-200      (optional)
    device_id: PUMP-03        (optional)
    ---
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

CORPUS_DIR = Path(__file__).resolve().parents[3] / "docs" / "corpus"
DOC_TYPES = ("manual", "runbook", "procedure", "incident_report", "reference", "review")
REQUIRED = ("doc_id", "title", "doc_type")


@dataclass(frozen=True)
class Document:
    doc_id: str
    title: str
    doc_type: str
    body: str
    device_model: str | None = None
    device_id: str | None = None
    path: str = ""


def parse_document(text: str, path: str = "") -> Document:
    text = text.replace("\r\n", "\n")  # Windows checkouts may use CRLF
    if not text.startswith("---\n"):
        raise ValueError(f"{path}: missing front matter")
    end = text.find("\n---\n", 4)
    if end == -1:
        raise ValueError(f"{path}: unterminated front matter")
    meta: dict[str, str] = {}
    for line in text[4:end].splitlines():
        if line.strip():
            key, _, value = line.partition(":")
            meta[key.strip()] = value.strip()
    missing = [k for k in REQUIRED if not meta.get(k)]
    if missing:
        raise ValueError(f"{path}: front matter missing {missing}")
    if meta["doc_type"] not in DOC_TYPES:
        raise ValueError(f"{path}: unknown doc_type {meta['doc_type']!r}")
    return Document(
        doc_id=meta["doc_id"],
        title=meta["title"],
        doc_type=meta["doc_type"],
        device_model=meta.get("device_model") or None,
        device_id=meta.get("device_id") or None,
        body=text[end + 5 :].strip(),
        path=path,
    )


def load_corpus(directory: Path = CORPUS_DIR) -> list[Document]:
    docs = [parse_document(p.read_text(encoding="utf-8"), p.name)
            for p in sorted(directory.glob("*.md"))]
    ids = [d.doc_id for d in docs]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate doc_id in corpus")
    return docs
