"""
Phase 5 tests: IncrementalIndexer create/update/delete consistency, and
InvertedIndex.rebuild_from_db() producing the same state as a from-scratch
build for the same final document set.
"""
from __future__ import annotations

from app.search.indexing.incremental_indexer import IncrementalIndexer
from app.search.indexing.inverted_index import InvertedIndex
from app.search.trie.autocomplete_trie import AutocompleteTrie


def _snapshot(index: InvertedIndex, trie: AutocompleteTrie, terms: set[str]):
    """Capture everything observable about the index + trie for comparison."""
    postings = {
        term: sorted(
            (p.doc_id, p.term_frequency) for p in index.get_postings(term).postings
        )
        for term in terms
    }
    document_frequencies = {term: index.document_frequency(term) for term in terms}
    suggestions = {term[:2]: trie.suggest(term[:2], limit=50) for term in terms if term}
    return {
        "postings": postings,
        "document_frequencies": document_frequencies,
        "document_count": index.total_document_count(),
        "average_document_length": index.average_document_length(),
        "suggestions": suggestions,
    }


def test_incremental_sequence_matches_from_scratch_rebuild(db_connection, insert_document_row):
    index = InvertedIndex(db_connection)
    trie = AutocompleteTrie()
    indexer = IncrementalIndexer(index, trie)

    # Create three documents.
    insert_document_row(1, "Doc one", "query processing requires an index")
    indexer.on_document_created(1, "query processing requires an index")

    insert_document_row(2, "Doc two", "query execution uses an inverted index")
    indexer.on_document_created(2, "query execution uses an inverted index")

    insert_document_row(3, "Doc three", "a rare unicorn appears here")
    indexer.on_document_created(3, "a rare unicorn appears here")

    # Update doc 2.
    db_connection.execute(
        "UPDATE documents SET body = ? WHERE doc_id = ?",
        ("ranking functions score each query result", 2),
    )
    indexer.on_document_updated(
        2, "query execution uses an inverted index", "ranking functions score each query result"
    )

    # Delete doc 3. De-index *before* removing the `documents` row: the
    # schema's ON DELETE CASCADE would otherwise wipe doc_stats/postings
    # out from under `remove_document` first, before document_frequency
    # can be decremented.
    indexer.on_document_deleted(3, "a rare unicorn appears here")
    db_connection.execute("DELETE FROM documents WHERE doc_id = ?", (3,))

    final_terms = {
        "query", "processing", "requires", "index", "execution", "uses", "inverted",
        "ranking", "functions", "score", "each", "result", "rare", "unicorn", "appears", "here",
    }
    incremental_snapshot = _snapshot(index, trie, final_terms)

    # "unicorn"/"rare"/"appears"/"here" belonged only to the deleted doc 3 --
    # must be fully gone from both the index and the trie.
    for gone_term in ("unicorn", "rare", "appears", "here"):
        assert incremental_snapshot["document_frequencies"][gone_term] == 0
        assert not trie.contains(gone_term)

    # Terms that survive (doc 1 and updated doc 2) must still be findable.
    assert trie.contains("query")
    assert trie.contains("ranking")

    # Build an independent "from scratch" index/trie for the same final
    # document set (doc 1 unchanged, doc 2's *new* body, no doc 3) and
    # compare every observable property.
    scratch_conn = __import__("sqlite3").connect(":memory:")
    scratch_conn.execute("PRAGMA foreign_keys = ON")
    import os

    schema_path = os.path.join(os.path.dirname(__file__), "..", "app", "db", "schema.sql")
    with open(schema_path, encoding="utf-8") as f:
        scratch_conn.executescript(f.read())

    scratch_conn.execute(
        "INSERT INTO documents (doc_id, title, body) VALUES (1, ?, ?)",
        ("Doc one", "query processing requires an index"),
    )
    scratch_conn.execute(
        "INSERT INTO documents (doc_id, title, body) VALUES (2, ?, ?)",
        ("Doc two", "ranking functions score each query result"),
    )
    scratch_index = InvertedIndex(scratch_conn)
    scratch_index.add_document(1, "query processing requires an index")
    scratch_index.add_document(2, "ranking functions score each query result")
    scratch_trie = AutocompleteTrie()
    for term, df in scratch_index.vocabulary():
        scratch_trie.insert(term, df)

    scratch_snapshot = _snapshot(scratch_index, scratch_trie, final_terms)

    assert incremental_snapshot == scratch_snapshot
    scratch_conn.close()


def test_rebuild_from_db_matches_incremental_state_after_sequence(
    db_connection, insert_document_row
):
    index = InvertedIndex(db_connection)
    trie = AutocompleteTrie()
    indexer = IncrementalIndexer(index, trie)

    insert_document_row(1, "Doc one", "alpha beta gamma")
    indexer.on_document_created(1, "alpha beta gamma")

    insert_document_row(2, "Doc two", "beta delta")
    indexer.on_document_created(2, "beta delta")

    db_connection.execute(
        "UPDATE documents SET body = ? WHERE doc_id = ?", ("beta epsilon", 2)
    )
    indexer.on_document_updated(2, "beta delta", "beta epsilon")

    terms = {"alpha", "beta", "gamma", "delta", "epsilon"}
    before = {t: sorted(
        (p.doc_id, p.term_frequency) for p in index.get_postings(t).postings
    ) for t in terms}
    before_df = {t: index.document_frequency(t) for t in terms}
    before_count = index.total_document_count()
    before_avgdl = index.average_document_length()

    # Full rebuild from the `documents` table (same connection -- the
    # documents table already reflects the sequence above) must reproduce
    # identical postings/vocabulary/corpus stats, plus the trie rebuilt
    # from the resulting vocabulary.
    documents_indexed = index.rebuild_from_db()
    rebuilt_trie = indexer.rebuild_trie_from_vocabulary()

    assert documents_indexed == 2
    after = {t: sorted(
        (p.doc_id, p.term_frequency) for p in index.get_postings(t).postings
    ) for t in terms}
    after_df = {t: index.document_frequency(t) for t in terms}

    assert after == before
    assert after_df == before_df
    assert index.total_document_count() == before_count
    assert index.average_document_length() == before_avgdl
    assert rebuilt_trie.suggest("be", limit=10) == ["beta"]
    assert not rebuilt_trie.contains("delta")
    assert rebuilt_trie.contains("epsilon")
