"""
Phase 8 sanity tests for the benchmark suite: the three comparison engines
(custom, brute-force, SQLite FTS5) must agree on the obviously-correct top
result for an unambiguous query, and the corpus generator must be
deterministic (docs/benchmark-plan.md section 2/6, reproducibility).
"""
from __future__ import annotations

import sqlite3

from app.benchmark.brute_force import BruteForceEngine
from app.benchmark.fts5_engine import FTS5Engine
from app.benchmark.generate_corpus import generate_corpus
from app.search.engine import SearchEngine
from app.search.indexing.inverted_index import InvertedIndex
from app.search.ranking.bm25 import BM25Scorer
from app.search.trie.autocomplete_trie import AutocompleteTrie


def test_generate_corpus_is_deterministic():
    assert generate_corpus(50, seed=7) == generate_corpus(50, seed=7)
    assert generate_corpus(50, seed=7) != generate_corpus(50, seed=8)


def test_all_three_engines_agree_on_an_unambiguous_query(db_connection):
    conn = db_connection
    conn.execute(
        "INSERT INTO documents (title, body) VALUES (?, ?)",
        ("Gardening", "watering roses in the morning helps the garden thrive"),
    )
    conn.execute(
        "INSERT INTO documents (title, body) VALUES (?, ?)",
        ("Unrelated", "completely different content about spacecraft engineering"),
    )
    conn.commit()

    index = InvertedIndex(conn)
    index.rebuild_from_db()
    trie = AutocompleteTrie()
    for term, df in index.vocabulary():
        trie.insert(term, df)
    engine = SearchEngine(conn, index, trie, BM25Scorer(index))

    documents = conn.execute("SELECT doc_id, body FROM documents").fetchall()
    brute = BruteForceEngine(documents)

    fts5 = FTS5Engine(conn)
    fts5.rebuild()

    custom_top = engine.search("gardening roses", k=5)["results"][0]["doc_id"]
    brute_top = brute.search("gardening roses", k=5)[0][0]
    fts5_top = fts5.search("gardening roses", k=5)[0][0]

    assert custom_top == brute_top == fts5_top == 1


def test_brute_force_matches_custom_engine_candidate_recall(db_connection):
    """Both engines must find the same *set* of matching documents for a
    plain multi-term query (ranking order may differ, recall must not)."""
    conn = db_connection
    bodies = [
        "alpha beta gamma",
        "beta gamma delta",
        "completely unrelated text",
        "alpha only here",
    ]
    for i, body in enumerate(bodies):
        conn.execute("INSERT INTO documents (title, body) VALUES (?, ?)", (f"Doc {i}", body))
    conn.commit()

    index = InvertedIndex(conn)
    index.rebuild_from_db()
    trie = AutocompleteTrie()
    for term, df in index.vocabulary():
        trie.insert(term, df)
    engine = SearchEngine(conn, index, trie, BM25Scorer(index))

    documents = conn.execute("SELECT doc_id, body FROM documents").fetchall()
    brute = BruteForceEngine(documents)

    custom_ids = {r["doc_id"] for r in engine.search("alpha beta", k=10)["results"]}
    brute_ids = {doc_id for doc_id, _score in brute.search("alpha beta", k=10)}

    assert custom_ids == brute_ids == {1, 2, 4}
