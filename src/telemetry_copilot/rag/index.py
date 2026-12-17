"""Build a document index in PostgreSQL (pgvector + full-text).

Usage:
    python -m telemetry_copilot.rag.index                          # default: hashing, heading
    python -m telemetry_copilot.rag.index --embedder bge-small     # neural (needs .[rag])
"""

from __future__ import annotations

import argparse
import time

from ..db import Database, run_sql_file
from .chunking import chunk_corpus
from .corpus import Document, load_corpus
from .embeddings import EMBEDDERS, get_embedder, to_pgvector

DEFAULT_INDEX = "docs"
DEFAULT_EMBEDDER = "hashing"  # works everywhere; switch after measuring on your machine


def build_index(db: Database, index_name: str = DEFAULT_INDEX,
                embedder: str = DEFAULT_EMBEDDER, chunker: str = "heading",
                verbose: bool = True, extra_docs: list[Document] | None = None) -> int:
    """Build (or rebuild) one named index. extra_docs is for tests and the injection eval."""
    t0 = time.perf_counter()
    chunks = chunk_corpus(load_corpus() + list(extra_docs or []), chunker)
    vectors = get_embedder(embedder).embed_documents([c.embed_text for c in chunks])
    with db.writable() as conn:
        run_sql_file(conn, "rag_schema.sql")
        conn.execute("DELETE FROM doc_indexes WHERE index_name = %s", (index_name,))
        conn.execute(
            "INSERT INTO doc_indexes (index_name, embedder, chunker, n_chunks) "
            "VALUES (%s, %s, %s, %s)", (index_name, embedder, chunker, len(chunks)))
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO doc_chunks (index_name, chunk_id, doc_id, title, doc_type, "
                "device_model, device_id, section, content, embed_text, embedding) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::vector)",
                [(index_name, c.chunk_id, c.doc_id, c.title, c.doc_type, c.device_model,
                  c.device_id, c.section, c.content, c.embed_text, to_pgvector(v))
                 for c, v in zip(chunks, vectors, strict=True)],
            )
        conn.execute(
            "DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'copilot_ro') THEN "
            "GRANT SELECT ON doc_indexes, doc_chunks TO copilot_ro; END IF; END $$;"
        )
        conn.commit()
    if verbose:
        print(f"index {index_name!r}: {len(chunks)} chunks ({chunker} chunker, {embedder} "
              f"embedder) in {time.perf_counter() - t0:.1f}s")
    return len(chunks)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name", default=DEFAULT_INDEX)
    ap.add_argument("--embedder", default=DEFAULT_EMBEDDER, choices=EMBEDDERS)
    ap.add_argument("--chunker", default="heading", choices=["heading", "fixed"])
    args = ap.parse_args()
    build_index(Database(), args.name, args.embedder, args.chunker)


if __name__ == "__main__":
    main()
