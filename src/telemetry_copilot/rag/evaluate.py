"""Retrieval evaluation against hand-labelled questions (evals/retrieval_queries.json).

Each question lists one or more acceptable answers as (doc_id, answer phrase). A retrieved
chunk is relevant when it comes from that document AND contains the phrase. Checking the
phrase, not just the document, matters: a chunk from the right manual but the wrong section
does not help the LLM answer. Because relevance is judged on text, the same labels work for
any chunking strategy.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from ..models import DocHit

QUERIES_PATH = Path(__file__).resolve().parents[3] / "evals" / "retrieval_queries.json"


def normalize(text: str) -> str:
    """Lowercase, drop markdown emphasis, collapse whitespace."""
    return re.sub(r"\s+", " ", re.sub(r"[*`]", "", text)).strip().lower()


@dataclass(frozen=True)
class Query:
    qid: str
    query: str
    device_model: str | None
    gold: tuple[tuple[str, str], ...]


def load_queries(path: Path = QUERIES_PATH) -> list[Query]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return [Query(q["id"], q["query"], q.get("device_model"),
                  tuple((d, normalize(p)) for d, p in q["gold"])) for q in raw]


def is_relevant(hit: DocHit, query: Query) -> bool:
    text = normalize(hit.content)
    return any(hit.doc_id == doc and phrase in text for doc, phrase in query.gold)


def first_relevant_rank(hits: list[DocHit], query: Query) -> int | None:
    for rank, hit in enumerate(hits, start=1):
        if is_relevant(hit, query):
            return rank
    return None


@dataclass
class RetrievalScore:
    n: int
    hit_at_1: float
    hit_at_5: float
    mrr: float
    misses_at_5: list[str]


def score(ranks: dict[str, int | None]) -> RetrievalScore:
    n = len(ranks)
    found = [r for r in ranks.values() if r is not None]
    return RetrievalScore(
        n=n,
        hit_at_1=sum(r == 1 for r in found) / n,
        hit_at_5=sum(r <= 5 for r in found) / n,
        mrr=sum(1 / r for r in found) / n,
        misses_at_5=sorted(q for q, r in ranks.items() if r is None or r > 5),
    )
