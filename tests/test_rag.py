"""Document retrieval: corpus, chunking, embeddings, labels, and the search_docs tool.

Unit tests need nothing. DB tests build a small index with the "hashing" embedder, so they
need no model download and run in CI.
"""

from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from telemetry_copilot.models import DocHit, SearchDocsInput
from telemetry_copilot.rag.chunking import (
    chunk_by_heading,
    chunk_corpus,
    chunk_fixed,
    linearize_tables,
)
from telemetry_copilot.rag.corpus import DOC_TYPES, Document, load_corpus, parse_document
from telemetry_copilot.rag.embeddings import HashingEmbedder, get_embedder
from telemetry_copilot.rag.evaluate import (
    QUERIES_PATH,
    first_relevant_rank,
    is_relevant,
    load_queries,
    normalize,
    score,
)
from telemetry_copilot.rag.index import build_index
from telemetry_copilot.tools.doc_search import DocSearchTool

HOLDOUT_PATH = QUERIES_PATH.with_name("retrieval_queries_holdout.json")
CORPUS = load_corpus()

DOC = Document(
    doc_id="T-1", title="Test Manual", doc_type="manual", device_model="CP-200",
    body=(
        "# Test Manual\n\n"
        "## 1. Overview\n\nA pump.\n\n"
        "## 4. Troubleshooting\n\n### 4.1 High temperature\n\nCheck the fan.\n\n"
        "### 4.2 Low pressure\n\nCheck the seal.\n\n"
        "## 5. Spares\n\n| Part | Lead time |\n|---|---|\n| Seal kit | 3 days |\n"
    ),
)


# ------------------------------------------------------------------ corpus
def test_corpus_loads_with_unique_ids_and_valid_types():
    assert len(CORPUS) == 25
    assert len({d.doc_id for d in CORPUS}) == len(CORPUS)
    assert {d.doc_type for d in CORPUS} <= set(DOC_TYPES)
    assert all(d.body for d in CORPUS)


def test_parse_document_handles_windows_line_endings():
    text = "---\r\ndoc_id: X-1\r\ntitle: T\r\ndoc_type: runbook\r\n---\r\n\r\n# T\r\nbody\r\n"
    doc = parse_document(text)
    assert doc.doc_id == "X-1" and doc.device_model is None and "\r" not in doc.body


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("# no front matter", "missing front matter"),
        ("---\ndoc_id: X\ntitle: T\n", "unterminated"),
        ("---\ndoc_id: X\ndoc_type: manual\n---\nbody", "missing \\['title'\\]"),
        ("---\ndoc_id: X\ntitle: T\ndoc_type: blog\n---\nbody", "unknown doc_type"),
    ],
)
def test_parse_document_rejects_bad_front_matter(text, error):
    with pytest.raises(ValueError, match=error):
        parse_document(text)


# ---------------------------------------------------------------- chunking
def test_heading_chunks_carry_section_path_and_title():
    chunks = chunk_by_heading(DOC)
    sections = [c.section for c in chunks]
    assert sections == ["1. Overview", "4. Troubleshooting > 4.1 High temperature",
                        "4. Troubleshooting > 4.2 Low pressure", "5. Spares"]
    assert all(c.embed_text.startswith("Test Manual\n") for c in chunks)
    assert chunks[1].content == "Check the fan."
    assert [c.chunk_id for c in chunks] == ["T-1#0", "T-1#1", "T-1#2", "T-1#3"]


def test_heading_chunks_add_linearized_table_rows_to_search_text_only():
    spares = chunk_by_heading(DOC)[-1]
    assert "Seal kit. Lead time: 3 days." in spares.embed_text
    assert "Lead time: 3 days" not in spares.content  # the LLM sees the original table


def test_long_sections_split_on_paragraphs():
    body = "# T\n\n## Big\n\n" + "\n\n".join(f"Paragraph {i} " + "x" * 300 for i in range(6))
    doc = Document("T-2", "T", "manual", body)
    chunks = chunk_by_heading(doc, max_chars=700)
    assert len(chunks) == 3
    assert all(len(c.content) <= 700 for c in chunks)
    assert all(c.section == "Big" for c in chunks)


def test_fixed_chunks_respect_size_and_overlap():
    doc = Document("T-3", "T", "manual", " ".join(f"word{i}" for i in range(400)))
    chunks = chunk_fixed(doc, size=200, overlap=40)
    assert all(len(c.content) <= 200 for c in chunks)
    first, second = chunks[0].content, chunks[1].content
    assert first.split()[-1] in second  # overlap carries the boundary word over
    assert "word399" in chunks[-1].content


def test_fixed_chunker_rejects_bad_overlap():
    with pytest.raises(ValueError):
        chunk_fixed(DOC, size=100, overlap=100)


def test_chunk_corpus_rejects_unknown_chunker():
    with pytest.raises(ValueError, match="unknown chunker"):
        chunk_corpus(CORPUS, "sentences")


def test_linearize_tables_ignores_non_table_text():
    assert linearize_tables("No tables here.\n- a list | with a pipe") == []


def test_whole_corpus_chunks_are_reasonable():
    chunks = chunk_corpus(CORPUS, "heading")
    assert 80 <= len(chunks) <= 200
    assert len({c.chunk_id for c in chunks}) == len(chunks)
    assert max(len(c.content) for c in chunks) <= 1500


# -------------------------------------------------------------- embeddings
def test_hashing_embedder_is_normalized_and_deterministic():
    e = HashingEmbedder()
    a = e.embed_query("cooling fan failure")
    assert a.shape == (384,)
    assert np.isclose(np.linalg.norm(a), 1.0)
    assert np.array_equal(a, e.embed_query("cooling fan failure"))


def test_hashing_embedder_ranks_overlapping_text_higher():
    e = HashingEmbedder()
    q = e.embed_query("mechanical seal leak")
    near, far = e.embed_documents(["the mechanical seal is leaking", "conveyor belt jam"])
    assert q @ near > q @ far


def test_unknown_embedder_is_rejected():
    with pytest.raises(ValueError, match="unknown embedder"):
        get_embedder("gpt-embeddings")


# -------------------------------------------------------------- eval labels
@pytest.mark.parametrize("path", [QUERIES_PATH, HOLDOUT_PATH])
def test_every_label_points_at_text_that_exists(path):
    """A typo in a label would silently count as a miss, so check every one."""
    docs = {d.doc_id: normalize(d.body) for d in CORPUS}
    queries = load_queries(path)
    assert len({q.qid for q in queries}) == len(queries)
    for q in queries:
        for doc_id, phrase in q.gold:
            assert phrase in docs[doc_id], (q.qid, doc_id, phrase)


def test_dev_and_holdout_questions_do_not_overlap():
    dev = {normalize(q.query) for q in load_queries(QUERIES_PATH)}
    holdout = {normalize(q.query) for q in load_queries(HOLDOUT_PATH)}
    assert len(dev) == 42 and len(holdout) == 20 and not dev & holdout


def _hit(doc_id, content):
    return DocHit(chunk_id="x", doc_id=doc_id, title="", section="", doc_type="manual",
                  device_model=None, device_id=None, content=content, score=1.0)


def test_relevance_needs_right_document_and_phrase():
    q = load_queries()[0]  # MAN-CP200, "4.4-4.8 bar"
    assert is_relevant(_hit("MAN-CP200", "Discharge pressure | **4.4-4.8 bar**"), q)
    assert not is_relevant(_hit("MAN-AC500", "4.4-4.8 bar"), q)
    assert not is_relevant(_hit("MAN-CP200", "Overview of the pump"), q)
    assert first_relevant_rank([_hit("MAN-AC500", ""), _hit("MAN-CP200", "4.4-4.8 bar")], q) == 2


def test_score_math():
    s = score({"a": 1, "b": 3, "c": None, "d": 7})
    assert s.hit_at_1 == 0.25 and s.hit_at_5 == 0.5
    assert s.mrr == pytest.approx((1 + 1 / 3 + 1 / 7) / 4)
    assert s.misses_at_5 == ["c", "d"]


# ------------------------------------------------------------ input checks
@pytest.mark.parametrize(
    "params",
    [
        {"query": "hi"},
        {"query": "x" * 501},
        {"query": "seal leak", "k": 0},
        {"query": "seal leak", "k": 11},
        {"query": "seal leak", "device_model": "XP-9000"},
        {"query": "seal leak", "doc_type": "email"},
        {"query": "seal leak", "index_name": "docs; DROP TABLE doc_chunks"},
        {"query": "seal leak", "mode": "magic"},
    ],
)
def test_search_input_validation(params):
    with pytest.raises(ValidationError):
        SearchDocsInput.model_validate(params)


# ---------------------------------------------------------------- DB tests
@pytest.fixture(scope="session")
def doc_tool(db):
    build_index(db, "test-docs", embedder="hashing", chunker="heading", verbose=False)
    return DocSearchTool(db)


@pytest.mark.db
@pytest.mark.parametrize("mode", ["keyword", "vector", "hybrid"])
def test_search_modes_return_ranked_results(doc_tool, mode):
    hits = doc_tool.search_docs(dict(query="mechanical seal replacement procedure",
                                     index_name="test-docs", mode=mode, k=5))
    assert 1 <= len(hits) <= 5
    assert [h.score for h in hits] == sorted((h.score for h in hits), reverse=True)
    assert "PROC-SEAL" in [h.doc_id for h in hits[:3]]


@pytest.mark.db
def test_device_model_filter_keeps_model_and_general_docs(doc_tool):
    hits = doc_tool.search_docs(dict(query="high temperature troubleshooting",
                                     index_name="test-docs", k=10, device_model="CP-200"))
    assert hits and all(h.device_model in ("CP-200", None) for h in hits)
    assert any(h.device_model is None for h in hits)  # runbooks still included


@pytest.mark.db
def test_doc_type_filter(doc_tool):
    hits = doc_tool.search_docs(dict(query="pump overheating", index_name="test-docs",
                                     k=10, doc_type="incident_report"))
    assert hits and {h.doc_type for h in hits} == {"incident_report"}


@pytest.mark.db
@pytest.mark.parametrize("mode", ["keyword", "hybrid"])
def test_unknown_index_gives_a_helpful_error(doc_tool, mode):
    with pytest.raises(LookupError, match="build it with"):
        doc_tool.search_docs(dict(query="seal leak", index_name="nope", mode=mode))


@pytest.mark.db
@pytest.mark.parametrize("query", ["the and of what", "AT&T R&D | !(x) <-> y",
                                   "'; DROP TABLE doc_chunks; --", "über-pump naïve café"])
def test_odd_queries_are_handled_safely(doc_tool, query):
    hits = doc_tool.search_docs(dict(query=query, index_name="test-docs", mode="keyword"))
    assert isinstance(hits, list)


@pytest.mark.db
def test_rebuilding_an_index_replaces_it(db, doc_tool):
    n = build_index(db, "test-docs", embedder="hashing", chunker="heading", verbose=False)
    with db.writable() as conn:
        count = conn.execute("SELECT count(*) FROM doc_chunks WHERE index_name = 'test-docs'"
                             ).fetchone()[0]
    assert count == n


@pytest.mark.db
def test_retrieval_quality_floor(doc_tool):
    """Regression guard: hybrid search with the offline embedder must stay at >= 85% hit@5
    on the dev questions (measured 88-90%). Catches chunking or SQL changes that hurt recall."""
    queries = load_queries()
    ranks = {q.qid: first_relevant_rank(
        doc_tool.search_docs(dict(query=q.query, index_name="test-docs", mode="hybrid",
                                  k=10, device_model=q.device_model)), q) for q in queries}
    assert score(ranks).hit_at_5 >= 0.85


def test_corpus_dir_exists():
    assert (Path(__file__).resolve().parents[1] / "docs" / "corpus").is_dir()
