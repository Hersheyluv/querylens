"""Shared pytest fixtures for search/indexing/ranking tests."""
from __future__ import annotations

import os
import sqlite3

import pytest

_SCHEMA_PATH = os.path.join(
    os.path.dirname(__file__), "..", "app", "db", "schema.sql"
)

# The fixed, hand-chosen corpus used across test_inverted_index.py and
# test_bm25.py. Deliberately small and documented so expected BM25 scores
# can be (and are, in test_bm25.py) hand-computed from the formula in
# docs/algorithms.md section 2.
#
# doc_id -> (title, body)
# D1: "query processing requires an index"      -> tokens: query, processing, requires, index            (len 4)
# D2: "query execution uses an inverted index"   -> tokens: query, execution, uses, inverted, index       (len 5)
# D3: "ranking functions score each query result"-> tokens: ranking, functions, score, each, query, result (len 6)
# D4: "query query query"                        -> tokens: query, query, query                          (len 3)
# D5: "a rare unicorn appears here"               -> tokens: rare, unicorn, appears, here                 (len 4)
#
# "query" occurs in D1-D4 (document_frequency=4, low IDF -- common term).
# "unicorn" occurs only in D5 (document_frequency=1, high IDF -- rare term).
# "index" occurs in D1 and D2 (document_frequency=2).
# Stopwords ("an", "a") are stripped by the tokenizer.
CORPUS: dict[int, tuple[str, str]] = {
    1: ("Query processing", "query processing requires an index"),
    2: ("Query execution", "query execution uses an inverted index"),
    3: ("Ranking functions", "ranking functions score each query result"),
    4: ("Repeated term doc", "query query query"),
    5: ("Unrelated doc", "a rare unicorn appears here"),
}


@pytest.fixture
def db_connection():
    """A fresh in-memory SQLite connection with the QueryLens schema applied."""
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    with open(_SCHEMA_PATH, "r", encoding="utf-8") as f:
        conn.executescript(f.read())
    yield conn
    conn.close()


def _insert_document_row(conn: sqlite3.Connection, doc_id: int, title: str, body: str) -> None:
    """Insert a row into `documents` with an explicit doc_id (postings/doc_stats
    carry a foreign key to it, so the index layer needs a parent row to exist)."""
    conn.execute(
        "INSERT INTO documents (doc_id, title, body) VALUES (?, ?, ?)",
        (doc_id, title, body),
    )


@pytest.fixture
def populated_index(db_connection):
    """An InvertedIndex pre-loaded with the fixed CORPUS above."""
    from app.search.indexing.inverted_index import InvertedIndex

    index = InvertedIndex(db_connection)
    for doc_id, (title, body) in CORPUS.items():
        _insert_document_row(db_connection, doc_id, title, body)
        index.add_document(doc_id, body)
    return index


@pytest.fixture
def insert_document_row(db_connection):
    """Factory fixture: insert a `documents` row with an explicit doc_id."""

    def _insert(doc_id: int, title: str, body: str) -> None:
        _insert_document_row(db_connection, doc_id, title, body)

    return _insert
