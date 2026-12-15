"""
Inverted index: term -> postings list (doc_id, term_frequency, positions).

See docs/algorithms.md section 1 for complexity analysis and
docs/data-model.md for the backing SQLite schema (terms, postings,
doc_stats, corpus_stats tables).
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Posting:
    """One (term, document) co-occurrence entry in a postings list."""

    doc_id: int
    term_frequency: int
    positions: list[int] | None = None


@dataclass
class PostingsList:
    """All postings for a single term, plus that term's document frequency."""

    term: str
    document_frequency: int = 0
    postings: list[Posting] = field(default_factory=list)


class InvertedIndex:
    """In-memory-cached, SQLite-backed inverted index.

    Responsibilities:
        - Map a term to its postings list (``get_postings``).
        - Support incremental mutation by the ``IncrementalIndexer``
          (``add_posting`` / ``remove_posting``), used instead of calling
          raw SQL directly from indexing logic.
        - Support a full rebuild from the ``documents`` table
          (``rebuild_from_db``), the recovery path described in
          docs/algorithms.md section 6.

    This class intentionally does not know about BM25, Top-K, or Flask --
    it is a pure data-access/indexing structure, reused identically by the
    search path and by ``app/benchmark``.
    """

    def __init__(self, db_connection) -> None:
        """
        Args:
            db_connection: a sqlite3.Connection (or compatible) used for
                persistence. Stored, not opened here, so tests can inject
                an in-memory ``sqlite3.connect(':memory:')`` connection.
        """
        self._db = db_connection
        # Hot-path cache: term -> term_id, avoids a round trip for terms
        # already seen this process lifetime. Populated lazily / on rebuild.
        self._term_id_cache: dict[str, int] = {}

    def get_postings(self, term: str) -> PostingsList:
        """Return the postings list for ``term`` (empty if term unseen).

        Complexity: O(1) amortized to resolve term_id, O(df(term)) to read
        postings -- see docs/algorithms.md section 1.
        """
        # TODO(Phase 3): look up term_id (cache or `terms` table), then
        # SELECT doc_id, term_frequency, positions FROM postings WHERE
        # term_id = ? ORDER BY doc_id.
        raise NotImplementedError("Implemented in Phase 3 -- see docs/algorithms.md section 1.")

    def add_posting(self, term: str, doc_id: int, term_frequency: int, positions: list[int] | None = None) -> None:
        """Insert or update a single posting (used by IncrementalIndexer).

        If this is the term's first-ever posting, increments the term's
        ``document_frequency`` and signals the caller (IncrementalIndexer)
        to insert the term into the autocomplete trie. Complexity: O(1)
        amortized (single indexed insert).
        """
        raise NotImplementedError("Implemented in Phase 5 -- see docs/algorithms.md section 6.")

    def remove_posting(self, term: str, doc_id: int) -> None:
        """Remove a posting (used by IncrementalIndexer on document delete/update).

        Decrements the term's ``document_frequency``; if it reaches zero,
        the term is removed from the vocabulary entirely (caller then
        removes it from the trie too).
        """
        raise NotImplementedError("Implemented in Phase 5 -- see docs/algorithms.md section 6.")

    def document_frequency(self, term: str) -> int:
        """Number of distinct documents containing ``term`` (for BM25 IDF)."""
        raise NotImplementedError("Implemented in Phase 3.")

    def rebuild_from_db(self) -> int:
        """Full rebuild of postings/vocabulary from the ``documents`` table.

        Recovery path -- see docs/algorithms.md section 6. Returns the
        number of documents (re)indexed. Complexity: O(corpus size);
        intentionally not used on the per-document hot path.
        """
        raise NotImplementedError("Implemented in Phase 5.")
