"""
Inverted index: term -> postings list (doc_id, term_frequency, positions).

See docs/algorithms.md section 1 for complexity analysis and
docs/data-model.md for the backing SQLite schema (terms, postings,
doc_stats, corpus_stats tables).
"""
from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field

from app.search.indexing.tokenizer import tokenize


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
        - Support whole-document CRUD (``add_document`` / ``remove_document``),
          built on top of the per-posting primitives above -- this is what
          Phase 3's tests exercise directly; ``IncrementalIndexer`` (Phase 5)
          will wrap these with trie-sync side effects.
        - Support a full rebuild from the ``documents`` table
          (``rebuild_from_db``), the recovery path described in
          docs/algorithms.md section 6.

    This class intentionally does not know about BM25, Top-K, or Flask --
    it is a pure data-access/indexing structure, reused identically by the
    search path and by ``app/benchmark``.

    Every public mutating method commits (or rolls back, on exception) its
    own SQLite transaction via ``with self._db:``, so a failure partway
    through never leaves postings/vocabulary/doc_stats/corpus_stats
    partially updated.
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

    # ------------------------------------------------------------------
    # term_id cache helpers
    # ------------------------------------------------------------------

    def _lookup_term_id(self, term: str) -> int | None:
        """Resolve ``term`` to its ``term_id``, using the cache first."""
        cached = self._term_id_cache.get(term)
        if cached is not None:
            return cached
        row = self._db.execute("SELECT term_id FROM terms WHERE term = ?", (term,)).fetchone()
        if row is None:
            return None
        self._term_id_cache[term] = row[0]
        return row[0]

    def _get_or_create_term_id(self, term: str) -> int:
        """Resolve ``term`` to its ``term_id``, creating a vocabulary row
        (with ``document_frequency = 0``) if this is a never-seen term."""
        term_id = self._lookup_term_id(term)
        if term_id is not None:
            return term_id
        cur = self._db.execute(
            "INSERT INTO terms (term, document_frequency) VALUES (?, 0)", (term,)
        )
        term_id = cur.lastrowid
        self._term_id_cache[term] = term_id
        return term_id

    # ------------------------------------------------------------------
    # read path
    # ------------------------------------------------------------------

    def get_postings(self, term: str) -> PostingsList:
        """Return the postings list for ``term`` (empty if term unseen).

        Complexity: O(1) amortized to resolve term_id, O(df(term)) to read
        postings -- see docs/algorithms.md section 1.
        """
        term_id = self._lookup_term_id(term)
        if term_id is None:
            return PostingsList(term=term, document_frequency=0, postings=[])

        df_row = self._db.execute(
            "SELECT document_frequency FROM terms WHERE term_id = ?", (term_id,)
        ).fetchone()
        document_frequency = df_row[0] if df_row else 0

        rows = self._db.execute(
            "SELECT doc_id, term_frequency, positions FROM postings "
            "WHERE term_id = ? ORDER BY doc_id",
            (term_id,),
        ).fetchall()
        postings = [
            Posting(
                doc_id=doc_id,
                term_frequency=tf,
                positions=json.loads(positions) if positions is not None else None,
            )
            for doc_id, tf, positions in rows
        ]
        return PostingsList(term=term, document_frequency=document_frequency, postings=postings)

    def document_frequency(self, term: str) -> int:
        """Number of distinct documents containing ``term`` (for BM25 IDF)."""
        term_id = self._lookup_term_id(term)
        if term_id is None:
            return 0
        row = self._db.execute(
            "SELECT document_frequency FROM terms WHERE term_id = ?", (term_id,)
        ).fetchone()
        return row[0] if row else 0

    def term_frequency(self, term: str, doc_id: int) -> int:
        """Raw term frequency of ``term`` in document ``doc_id`` (0 if absent).

        Complexity: O(1) indexed lookup on the ``postings`` primary key
        ``(term_id, doc_id)`` -- the BM25 scorer's hot-path call.
        """
        term_id = self._lookup_term_id(term)
        if term_id is None:
            return 0
        row = self._db.execute(
            "SELECT term_frequency FROM postings WHERE term_id = ? AND doc_id = ?",
            (term_id, doc_id),
        ).fetchone()
        return row[0] if row else 0

    def document_length(self, doc_id: int) -> int:
        """Token count of document ``doc_id`` (0 if not indexed)."""
        row = self._db.execute(
            "SELECT token_count FROM doc_stats WHERE doc_id = ?", (doc_id,)
        ).fetchone()
        return row[0] if row else 0

    def total_document_count(self) -> int:
        """Corpus-wide document count ``N`` (for BM25 IDF)."""
        row = self._db.execute("SELECT document_count FROM corpus_stats WHERE id = 1").fetchone()
        return row[0] if row else 0

    def average_document_length(self) -> float:
        """Corpus-wide ``avgdl`` -- O(1) read of the cached aggregate."""
        row = self._db.execute(
            "SELECT document_count, total_token_count FROM corpus_stats WHERE id = 1"
        ).fetchone()
        if not row or row[0] == 0:
            return 0.0
        document_count, total_token_count = row
        return total_token_count / document_count

    # ------------------------------------------------------------------
    # per-posting mutation (used by IncrementalIndexer in Phase 5)
    # ------------------------------------------------------------------

    def add_posting(
        self, term: str, doc_id: int, term_frequency: int, positions: list[int] | None = None
    ) -> None:
        """Insert or update a single posting (used by IncrementalIndexer).

        If this is the term's first-ever posting, increments the term's
        ``document_frequency`` and signals the caller (IncrementalIndexer)
        to insert the term into the autocomplete trie. Complexity: O(1)
        amortized (single indexed insert).
        """
        with self._db:
            self._add_posting_tx(term, doc_id, term_frequency, positions)

    def _add_posting_tx(
        self, term: str, doc_id: int, term_frequency: int, positions: list[int] | None = None
    ) -> None:
        """Non-transaction-wrapped core of ``add_posting`` -- callable from
        inside a larger transaction (e.g. ``add_document``)."""
        term_id = self._get_or_create_term_id(term)
        existing = self._db.execute(
            "SELECT 1 FROM postings WHERE term_id = ? AND doc_id = ?", (term_id, doc_id)
        ).fetchone()
        encoded_positions = json.dumps(positions) if positions is not None else None
        if existing is None:
            self._db.execute(
                "INSERT INTO postings (term_id, doc_id, term_frequency, positions) "
                "VALUES (?, ?, ?, ?)",
                (term_id, doc_id, term_frequency, encoded_positions),
            )
            self._db.execute(
                "UPDATE terms SET document_frequency = document_frequency + 1 WHERE term_id = ?",
                (term_id,),
            )
        else:
            self._db.execute(
                "UPDATE postings SET term_frequency = ?, positions = ? "
                "WHERE term_id = ? AND doc_id = ?",
                (term_frequency, encoded_positions, term_id, doc_id),
            )

    def remove_posting(self, term: str, doc_id: int) -> None:
        """Remove a posting (used by IncrementalIndexer on document delete/update).

        Decrements the term's ``document_frequency``; if it reaches zero,
        the term is removed from the vocabulary entirely (caller then
        removes it from the trie too).
        """
        with self._db:
            self._remove_posting_tx(term, doc_id)

    def _remove_posting_tx(self, term: str, doc_id: int) -> None:
        """Non-transaction-wrapped core of ``remove_posting``."""
        term_id = self._lookup_term_id(term)
        if term_id is None:
            return
        self._remove_posting_tx_by_term_id(term_id, doc_id)

    def _remove_posting_tx_by_term_id(self, term_id: int, doc_id: int) -> None:
        cur = self._db.execute(
            "DELETE FROM postings WHERE term_id = ? AND doc_id = ?", (term_id, doc_id)
        )
        if cur.rowcount == 0:
            return
        self._db.execute(
            "UPDATE terms SET document_frequency = document_frequency - 1 WHERE term_id = ?",
            (term_id,),
        )
        row = self._db.execute(
            "SELECT document_frequency, term FROM terms WHERE term_id = ?", (term_id,)
        ).fetchone()
        if row is not None and row[0] <= 0:
            term = row[1]
            self._db.execute("DELETE FROM terms WHERE term_id = ?", (term_id,))
            self._term_id_cache.pop(term, None)

    # ------------------------------------------------------------------
    # whole-document CRUD
    # ------------------------------------------------------------------

    def add_document(self, doc_id: int, text: str) -> int:
        """Tokenize ``text`` and index it as ``doc_id``: one posting per
        distinct term, plus ``doc_stats``/``corpus_stats`` maintenance.

        Assumes ``doc_id`` is not already indexed (use ``remove_document``
        first to re-index an updated document, matching docs/algorithms.md
        section 6's "update = delete-old then insert-new" policy).

        Returns:
            The document's token count (``|D|``).

        Complexity: O(distinct terms in the document). Transactional: on
        any failure, no postings/vocabulary/doc_stats/corpus_stats row is
        left partially updated.
        """
        tokens = tokenize(text)
        term_counts = Counter(tokens)
        token_count = len(tokens)

        with self._db:
            for term, count in term_counts.items():
                self._add_posting_tx(term, doc_id, count)

            self._db.execute(
                "INSERT INTO doc_stats (doc_id, token_count) VALUES (?, ?)",
                (doc_id, token_count),
            )
            self._db.execute(
                "UPDATE corpus_stats SET document_count = document_count + 1, "
                "total_token_count = total_token_count + ? WHERE id = 1",
                (token_count,),
            )
        return token_count

    def remove_document(self, doc_id: int) -> None:
        """Remove every posting for ``doc_id``, its vocabulary contributions,
        and its ``doc_stats``/``corpus_stats`` footprint.

        No-op if ``doc_id`` is not currently indexed. Complexity: O(distinct
        terms in the document). Transactional, like ``add_document``.
        """
        with self._db:
            length_row = self._db.execute(
                "SELECT token_count FROM doc_stats WHERE doc_id = ?", (doc_id,)
            ).fetchone()
            if length_row is None:
                return
            token_count = length_row[0]

            term_id_rows = self._db.execute(
                "SELECT term_id FROM postings WHERE doc_id = ?", (doc_id,)
            ).fetchall()
            for (term_id,) in term_id_rows:
                self._remove_posting_tx_by_term_id(term_id, doc_id)

            self._db.execute("DELETE FROM doc_stats WHERE doc_id = ?", (doc_id,))
            self._db.execute(
                "UPDATE corpus_stats SET document_count = document_count - 1, "
                "total_token_count = total_token_count - ? WHERE id = 1",
                (token_count,),
            )

    def rebuild_from_db(self) -> int:
        """Full rebuild of postings/vocabulary from the ``documents`` table.

        Recovery path -- see docs/algorithms.md section 6: truncates
        ``postings``/``terms``/``doc_stats``/``corpus_stats`` (and the
        in-memory term_id cache), then re-indexes every row currently in
        ``documents`` from scratch via the same ``add_document`` path used
        on the create hot path. Returns the number of documents (re)indexed.

        Note: this only rebuilds the SQLite-backed structures; the
        in-memory ``AutocompleteTrie`` is not owned by this class and must
        be rebuilt separately by the caller (e.g. ``SearchEngine``) from
        the resulting ``terms`` table -- see ``vocabulary()``.

        Complexity: O(corpus size); intentionally not used on the
        per-document hot path.
        """
        with self._db:
            self._db.execute("DELETE FROM postings")
            self._db.execute("DELETE FROM terms")
            self._db.execute("DELETE FROM doc_stats")
            self._db.execute(
                "UPDATE corpus_stats SET document_count = 0, total_token_count = 0 WHERE id = 1"
            )
        self._term_id_cache.clear()

        rows = self._db.execute("SELECT doc_id, body FROM documents").fetchall()
        for doc_id, body in rows:
            self.add_document(doc_id, body)
        return len(rows)

    def vocabulary(self) -> list[tuple[str, int]]:
        """Every ``(term, document_frequency)`` pair currently in the
        vocabulary -- used to rebuild the in-memory ``AutocompleteTrie``
        (on process start or after ``rebuild_from_db``) and as the
        candidate pool for fuzzy matching.
        """
        rows = self._db.execute("SELECT term, document_frequency FROM terms").fetchall()
        return [(term, df) for term, df in rows]
