-- Document chunks for retrieval. Several indexes (different chunkers / embedders)
-- can live side by side, keyed by index_name, so they can be compared in evals.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS doc_indexes (
    index_name text PRIMARY KEY,
    embedder   text        NOT NULL,
    chunker    text        NOT NULL,
    n_chunks   int         NOT NULL,
    built_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS doc_chunks (
    index_name   text NOT NULL REFERENCES doc_indexes (index_name) ON DELETE CASCADE,
    chunk_id     text NOT NULL,
    doc_id       text NOT NULL,
    title        text NOT NULL,
    doc_type     text NOT NULL,
    device_model text,
    device_id    text,
    section      text NOT NULL,
    content      text NOT NULL,
    embed_text   text NOT NULL,
    -- No fixed dimension: embedders differ (256 or 384). Every row of one index has the
    -- same dimension, and searches always filter on index_name first.
    embedding    vector NOT NULL,
    tsv          tsvector GENERATED ALWAYS AS (to_tsvector('english', embed_text)) STORED,
    PRIMARY KEY (index_name, chunk_id)
);

-- A few hundred chunks: exact vector search is fast enough, so no HNSW index yet.
CREATE INDEX IF NOT EXISTS doc_chunks_tsv ON doc_chunks USING gin (tsv);
