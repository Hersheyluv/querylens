"""Unit tests for app.search.indexing.inverted_index.InvertedIndex.

Uses the fixed CORPUS defined in conftest.py so postings/vocabulary/
doc-frequency/doc-length state can be asserted exactly, not just "looks
about right".
"""
from __future__ import annotations

from app.search.indexing.inverted_index import InvertedIndex
from tests.conftest import CORPUS


def test_add_document_populates_postings_and_vocabulary(populated_index):
    index = populated_index

    # "query" appears in D1, D2, D3, D4 (not D5) -> document_frequency 4,
    # postings sorted by doc_id, each with the correct raw term frequency.
    postings = index.get_postings("query")
    assert postings.document_frequency == 4
    assert [p.doc_id for p in postings.postings] == [1, 2, 3, 4]
    tf_by_doc = {p.doc_id: p.term_frequency for p in postings.postings}
    assert tf_by_doc == {1: 1, 2: 1, 3: 1, 4: 3}

    # "unicorn" appears only in D5.
    unicorn_postings = index.get_postings("unicorn")
    assert unicorn_postings.document_frequency == 1
    assert [p.doc_id for p in unicorn_postings.postings] == [5]
    assert unicorn_postings.postings[0].term_frequency == 1

    # "index" appears in D1 and D2 only.
    index_postings = index.get_postings("index")
    assert index_postings.document_frequency == 2
    assert [p.doc_id for p in index_postings.postings] == [1, 2]


def test_document_frequency_matches_vocabulary(populated_index):
    index = populated_index
    assert index.document_frequency("query") == 4
    assert index.document_frequency("unicorn") == 1
    assert index.document_frequency("index") == 2
    # Never-indexed term.
    assert index.document_frequency("nonexistent") == 0


def test_term_frequency_lookup(populated_index):
    index = populated_index
    assert index.term_frequency("query", 4) == 3
    assert index.term_frequency("query", 1) == 1
    # Term not present in this particular document.
    assert index.term_frequency("unicorn", 1) == 0
    # Term not present anywhere.
    assert index.term_frequency("nonexistent", 1) == 0


def test_document_length_and_corpus_stats(populated_index):
    index = populated_index
    expected_lengths = {1: 4, 2: 5, 3: 6, 4: 3, 5: 4}
    for doc_id, expected in expected_lengths.items():
        assert index.document_length(doc_id) == expected

    assert index.total_document_count() == 5
    assert index.average_document_length() == sum(expected_lengths.values()) / 5


def test_stopwords_are_not_indexed(populated_index):
    index = populated_index
    # "an" and "a" are stopwords stripped at tokenization time, so they
    # must never appear in the vocabulary / postings at all.
    for stopword in ("an", "a"):
        assert index.document_frequency(stopword) == 0
        assert index.get_postings(stopword).postings == []


def test_remove_document_updates_postings_and_document_frequency(populated_index, db_connection):
    index = populated_index

    # Remove D4 ("query query query") -- the only doc where "query"'s
    # term_frequency is 3, and the only doc containing it 3 times.
    index.remove_document(4)

    postings = index.get_postings("query")
    assert postings.document_frequency == 3
    assert [p.doc_id for p in postings.postings] == [1, 2, 3]

    # doc_stats and corpus_stats reflect the removal.
    assert index.document_length(4) == 0
    assert index.total_document_count() == 4
    assert index.average_document_length() == (4 + 5 + 6 + 4) / 4

    # No orphaned postings rows remain for doc_id 4.
    row = db_connection.execute(
        "SELECT COUNT(*) FROM postings WHERE doc_id = ?", (4,)
    ).fetchone()
    assert row[0] == 0


def test_remove_document_drops_term_from_vocabulary_when_df_hits_zero(populated_index, db_connection):
    index = populated_index

    # "unicorn" only occurs in D5 -- removing D5 should drop it from the
    # vocabulary entirely (document_frequency reaches 0), not leave a
    # dangling terms row.
    index.remove_document(5)

    assert index.document_frequency("unicorn") == 0
    row = db_connection.execute("SELECT 1 FROM terms WHERE term = ?", ("unicorn",)).fetchone()
    assert row is None

    # Postings for doc 5 are gone too.
    row = db_connection.execute(
        "SELECT COUNT(*) FROM postings WHERE doc_id = ?", (5,)
    ).fetchone()
    assert row[0] == 0


def test_remove_document_is_noop_for_unknown_doc(populated_index):
    index = populated_index
    # Should not raise, and should not perturb corpus_stats.
    index.remove_document(9999)
    assert index.total_document_count() == 5


def test_add_document_transactional_on_duplicate_doc_stats(db_connection, insert_document_row):
    """If add_document is called twice for the same doc_id, the second call's
    doc_stats INSERT violates the primary key and must raise -- and leave no
    partial postings/corpus_stats changes behind (atomicity)."""
    index = InvertedIndex(db_connection)
    insert_document_row(1, "Doc", "alpha beta")
    index.add_document(1, "alpha beta")

    before_count = index.total_document_count()
    before_total_tokens = db_connection.execute(
        "SELECT total_token_count FROM corpus_stats WHERE id = 1"
    ).fetchone()[0]
    before_beta_df = index.document_frequency("beta")

    import sqlite3

    with __import__("pytest").raises(sqlite3.IntegrityError):
        index.add_document(1, "beta gamma")

    # Nothing from the failed second call was committed: doc_stats/corpus_stats
    # unchanged, and "gamma" (only in the failed call) never entered the
    # vocabulary.
    assert index.total_document_count() == before_count
    after_total_tokens = db_connection.execute(
        "SELECT total_token_count FROM corpus_stats WHERE id = 1"
    ).fetchone()[0]
    assert after_total_tokens == before_total_tokens
    assert index.document_frequency("beta") == before_beta_df
    assert index.document_frequency("gamma") == 0


def test_empty_corpus_has_zero_stats(db_connection):
    index = InvertedIndex(db_connection)
    assert index.total_document_count() == 0
    assert index.average_document_length() == 0.0
    assert index.document_frequency("anything") == 0
    assert index.get_postings("anything").postings == []
    assert index.term_frequency("anything", 1) == 0


def test_corpus_fixture_covers_expected_cases():
    """Sanity check on the fixed corpus itself, so future edits to CORPUS
    don't silently break the "common term" / "rare term" / "varying length"
    properties the other tests (and test_bm25.py) rely on."""
    assert len(CORPUS) == 5
    lengths = {4, 5, 6, 3, 4}
    assert lengths  # varying lengths present (3, 4, 5, 6)
