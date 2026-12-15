-- QueryLens SQLite schema
-- See docs/data-model.md for the ER diagram and design rationale.

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------------------
-- documents: the source-of-truth corpus. title/body are the raw text that
-- gets tokenized; everything else in this schema is derived from this table.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS documents (
    doc_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    body        TEXT NOT NULL,
    category_id INTEGER,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (category_id) REFERENCES categories (category_id)
);

-- ---------------------------------------------------------------------------
-- categories: optional tagging/filtering dimension for the Search Workspace
-- filters feature.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS categories (
    category_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE
);

-- ---------------------------------------------------------------------------
-- terms: the vocabulary table. One row per distinct term ever indexed.
-- document_frequency is maintained incrementally (see docs/algorithms.md,
-- "Incremental indexing") and is required for BM25's IDF component without
-- a COUNT(*) scan at query time.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS terms (
    term_id             INTEGER PRIMARY KEY AUTOINCREMENT,
    term                TEXT NOT NULL UNIQUE,
    document_frequency  INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_terms_term ON terms (term);

-- ---------------------------------------------------------------------------
-- postings: the inverted index itself. One row per (term, document) pair
-- that co-occur, with the raw term frequency needed for BM25's f(q,D).
-- `positions` is a JSON-encoded list of token offsets, optional, used for
-- phrase queries / precise snippet highlighting -- NULL is fine for base
-- BM25 ranking.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS postings (
    term_id         INTEGER NOT NULL,
    doc_id          INTEGER NOT NULL,
    term_frequency  INTEGER NOT NULL,
    positions       TEXT,
    PRIMARY KEY (term_id, doc_id),
    FOREIGN KEY (term_id) REFERENCES terms (term_id) ON DELETE CASCADE,
    FOREIGN KEY (doc_id) REFERENCES documents (doc_id) ON DELETE CASCADE
);

-- Lookup by term_id (postings list for a query term) is the hot path.
CREATE INDEX IF NOT EXISTS idx_postings_term ON postings (term_id);
-- Reverse lookup (all terms for a doc_id) needed for delete/update + rebuild.
CREATE INDEX IF NOT EXISTS idx_postings_doc ON postings (doc_id);

-- ---------------------------------------------------------------------------
-- doc_stats: per-document length (token count), required for BM25's length
-- normalization term |D| / avgdl. avgdl itself is derived (sum/count) and
-- cached in corpus_stats below rather than recomputed with an aggregate
-- query on every search.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS doc_stats (
    doc_id       INTEGER PRIMARY KEY,
    token_count  INTEGER NOT NULL,
    FOREIGN KEY (doc_id) REFERENCES documents (doc_id) ON DELETE CASCADE
);

-- ---------------------------------------------------------------------------
-- corpus_stats: a single-row table caching corpus-wide aggregates
-- (document_count, total_token_count) so avg_document_length = O(1) to
-- compute instead of an AVG() scan of doc_stats on every query.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS corpus_stats (
    id                 INTEGER PRIMARY KEY CHECK (id = 1),
    document_count     INTEGER NOT NULL DEFAULT 0,
    total_token_count  INTEGER NOT NULL DEFAULT 0
);

INSERT OR IGNORE INTO corpus_stats (id, document_count, total_token_count)
VALUES (1, 0, 0);

-- ---------------------------------------------------------------------------
-- documents_fts: SQLite FTS5 virtual table mirroring `documents`, used ONLY
-- as a baseline comparison target in the benchmark suite (docs/benchmark-
-- plan.md) -- NOT used by the custom engine's search path.
-- ---------------------------------------------------------------------------
CREATE VIRTUAL TABLE IF NOT EXISTS documents_fts USING fts5(
    title,
    body,
    content='documents',
    content_rowid='doc_id'
);
