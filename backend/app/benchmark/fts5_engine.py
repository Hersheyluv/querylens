"""
SQLite FTS5 comparison engine, per docs/benchmark-plan.md section 1 item 3:
a credible, widely-used reference implementation using the built-in
``bm25()`` ranking function against the ``documents_fts`` virtual table
(docs/data-model.md). Not used by the custom engine's search path.
"""
from __future__ import annotations

import sqlite3


class FTS5Engine:
    def __init__(self, db_connection: sqlite3.Connection) -> None:
        self._db = db_connection

    def rebuild(self) -> None:
        """(Re)populate ``documents_fts`` from the current ``documents`` table.

        Uses FTS5's special ``'rebuild'`` command rather than a manual
        ``DELETE`` + ``INSERT ... SELECT``: ``documents`` has columns
        beyond ``title``/``body`` (``category_id``, timestamps), and a
        plain ``DELETE FROM documents_fts`` against a non-empty external
        content table in that shape corrupts the shadow tables under this
        SQLite build (observed as ``database disk image is malformed``).
        ``'rebuild'`` is FTS5's documented, safe way to resynchronize an
        external-content index from scratch.
        """
        with self._db:
            self._db.execute("INSERT INTO documents_fts(documents_fts) VALUES ('rebuild')")

    def search(self, query_text: str, k: int = 10) -> list[tuple[int, float]]:
        # FTS5 query syntax chokes on bare numbers/punctuation in some
        # terms; quote each token so arbitrary query text is treated as
        # literal phrase-free OR-matching across terms.
        terms = [t for t in query_text.split() if t.strip()]
        if not terms:
            return []
        match_expr = " OR ".join(f'"{t}"' for t in terms)
        rows = self._db.execute(
            "SELECT rowid, bm25(documents_fts) FROM documents_fts "
            "WHERE documents_fts MATCH ? ORDER BY bm25(documents_fts) LIMIT ?",
            (match_expr, k),
        ).fetchall()
        # SQLite's bm25() returns *lower is better*; negate so "higher is
        # better" holds for both engines in the comparison output.
        return [(doc_id, -score) for doc_id, score in rows]
