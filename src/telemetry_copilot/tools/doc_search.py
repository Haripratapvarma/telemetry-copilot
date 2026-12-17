"""search_docs: retrieve maintenance-document passages for the LLM agent.

Three modes:
  vector  - cosine distance between query and chunk embeddings (pgvector)
  keyword - PostgreSQL full-text search, any query word may match (OR), ranked by ts_rank_cd
  hybrid  - both lists fused with Reciprocal Rank Fusion: score = sum(1 / (60 + rank))

Same guardrails as the SQL tools: validated inputs, fixed SQL with bound parameters,
read-only connection.
"""

from __future__ import annotations

from typing import Any

from ..db import Database
from ..models import DocHit, SearchDocsInput
from ..rag.embeddings import get_embedder, to_pgvector

RRF_K = 60
CANDIDATES = 50

_FILTERS = """
    index_name = %(index_name)s
    AND (%(device_model)s::text IS NULL OR device_model IS NULL OR device_model = %(device_model)s)
    AND (%(doc_type)s::text IS NULL OR doc_type = %(doc_type)s)
"""

_VECTOR = f"""
vec AS (
    SELECT chunk_id, row_number() OVER (ORDER BY embedding <=> %(qvec)s::vector, chunk_id) AS r
    FROM doc_chunks WHERE {_FILTERS}
    ORDER BY embedding <=> %(qvec)s::vector, chunk_id LIMIT {CANDIDATES}
)"""  # noqa: S608 - built only from the constants above

# plainto_tsquery gives 'a' & 'b' & 'c'; questions rarely contain every word of the
# answer, so switch AND to OR and let ts_rank_cd reward chunks matching more words.
_KEYWORD = f"""
kw AS (
    SELECT chunk_id, row_number() OVER (ORDER BY ts_rank_cd(tsv, q) DESC, chunk_id) AS r
    FROM doc_chunks,
         (SELECT replace(plainto_tsquery('english', %(query)s)::text, '&', '|')::tsquery AS q) qq
    WHERE {_FILTERS} AND tsv @@ q
    ORDER BY ts_rank_cd(tsv, q) DESC, chunk_id LIMIT {CANDIDATES}
)"""  # noqa: S608 - built only from the constants above

_FUSE = """
SELECT c.chunk_id, c.doc_id, c.title, c.section, c.doc_type, c.device_model, c.device_id,
       c.content, f.score
FROM (SELECT chunk_id, sum(1.0 / ({rrf} + r))::float8 AS score
      FROM ({ranked}) u GROUP BY chunk_id) f
JOIN doc_chunks c ON c.index_name = %(index_name)s AND c.chunk_id = f.chunk_id
ORDER BY f.score DESC, c.chunk_id
LIMIT %(k)s
"""

_RANKED = {
    "vector": "SELECT * FROM vec",
    "keyword": "SELECT * FROM kw",
    "hybrid": "SELECT * FROM vec UNION ALL SELECT * FROM kw",
}


def _sql(mode: str) -> str:
    ctes = {"vector": [_VECTOR], "keyword": [_KEYWORD], "hybrid": [_VECTOR, _KEYWORD]}[mode]
    return "WITH " + ",".join(ctes) + _FUSE.format(rrf=RRF_K, ranked=_RANKED[mode])


class DocSearchTool:
    def __init__(self, db: Database | None = None) -> None:
        self.db = db or Database()
        self._embedder_for: dict[str, str] = {}

    def _embedder_name(self, conn, index_name: str) -> str:
        if index_name not in self._embedder_for:
            row = conn.execute("SELECT embedder FROM doc_indexes WHERE index_name = %s",
                               (index_name,)).fetchone()
            if row is None:
                raise LookupError(
                    f"document index {index_name!r} not found; build it with "
                    "python -m telemetry_copilot.rag.index"
                )
            self._embedder_for[index_name] = row["embedder"]
        return self._embedder_for[index_name]

    def search_docs(self, params: SearchDocsInput | dict[str, Any]) -> list[DocHit]:
        p = SearchDocsInput.model_validate(params)
        with self.db.readonly() as conn:
            args = p.model_dump()
            if p.mode != "keyword":
                # The query must be embedded with the same model the index was built with.
                embedder = get_embedder(self._embedder_name(conn, p.index_name))
                args["qvec"] = to_pgvector(embedder.embed_query(p.query))
            else:
                self._embedder_name(conn, p.index_name)  # existence check
            rows = conn.execute(_sql(p.mode), args).fetchall()
        return [DocHit(**r) for r in rows]
