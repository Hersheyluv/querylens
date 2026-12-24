"""
``SearchEngine``: the orchestration facade tying together tokenizer ->
inverted index -> fuzzy fallback -> BM25 -> heap Top-K -> snippet
highlighting, per docs/architecture.md and the Phase 6 roadmap entry.

Route handlers (``app/api/routes.py``) call only this class (plus the
plain document-repository helpers in ``app/db``); they contain no
algorithm logic themselves.
"""
from __future__ import annotations

import html
import re
import sqlite3
import time
from dataclasses import dataclass

from app.search.fuzzy.levenshtein import find_fuzzy_matches, should_trigger_fuzzy
from app.search.indexing.inverted_index import InvertedIndex
from app.search.indexing.tokenizer import tokenize
from app.search.ranking.bm25 import BM25Scorer
from app.search.topk.heap_topk import HeapTopK
from app.search.trie.autocomplete_trie import AutocompleteTrie

_SNIPPET_WINDOW = 160


@dataclass
class SearchResult:
    doc_id: int
    score: float
    title: str
    snippet: str
    category: str | None


class SearchEngine:
    """Stateful orchestration facade over a shared ``InvertedIndex`` +
    ``AutocompleteTrie`` + ``BM25Scorer`` for one SQLite connection.

    Deliberately framework-agnostic (no Flask imports) so it is reusable
    from the benchmark suite (``app/benchmark``) without going through
    HTTP, matching the "thin routes" architectural rule.
    """

    def __init__(
        self,
        db_connection: sqlite3.Connection,
        index: InvertedIndex,
        trie: AutocompleteTrie,
        bm25: BM25Scorer,
        fuzzy_max_edit_distance: int = 2,
    ) -> None:
        self._db = db_connection
        self._index = index
        self._trie = trie
        self._bm25 = bm25
        self._fuzzy_max_edit_distance = fuzzy_max_edit_distance

    # ------------------------------------------------------------------
    # search
    # ------------------------------------------------------------------

    def search(
        self,
        query_text: str,
        k: int = 10,
        fuzzy: bool = True,
        category: str | None = None,
    ) -> dict:
        """Run a full search: tokenize -> candidate gathering (with fuzzy
        fallback per term when exact/prefix hits are scarce) -> BM25 score
        -> heap Top-K -> snippet highlighting.

        Returns a dict matching the ``GET /api/search`` response contract
        in docs/api-design.md.
        """
        start = time.perf_counter()
        query_terms = tokenize(query_text)

        effective_terms: list[str] = []
        fuzzy_applied = False
        for term in sorted(set(query_terms)):
            exact_hits = self._index.document_frequency(term)
            prefix_hits = len(self._trie.suggest(term, limit=50)) if term else 0
            if exact_hits > 0:
                effective_terms.append(term)
                continue
            if fuzzy and should_trigger_fuzzy(
                exact_match_count=1 if exact_hits else 0, prefix_match_count=prefix_hits
            ):
                vocabulary = [t for t, _df in self._index.vocabulary()]
                matches = find_fuzzy_matches(
                    term, vocabulary, max_distance=self._fuzzy_max_edit_distance, limit=3
                )
                if matches:
                    fuzzy_applied = True
                    effective_terms.extend(matches)

        candidate_doc_ids: set[int] = set()
        for term in effective_terms:
            for posting in self._index.get_postings(term).postings:
                candidate_doc_ids.add(posting.doc_id)

        if category:
            candidate_doc_ids = {
                doc_id for doc_id in candidate_doc_ids if self._document_category(doc_id) == category
            }

        total_document_count = self._index.total_document_count()
        avg_document_length = self._index.average_document_length()

        scored = self._bm25.score_candidates(
            effective_terms, list(candidate_doc_ids), avg_document_length, total_document_count
        )
        topk = HeapTopK(k=max(k, 1))
        for doc_id, score in scored:
            topk.offer(doc_id, score)

        results = [
            self._build_result(doc_id, score, query_terms)
            for doc_id, score in topk.results()
        ]
        took_ms = (time.perf_counter() - start) * 1000

        return {
            "query": query_text,
            "results": [r.__dict__ for r in results],
            "took_ms": took_ms,
            "total_candidates": len(candidate_doc_ids),
            "fuzzy_applied": fuzzy_applied,
        }

    def _document_category(self, doc_id: int) -> str | None:
        row = self._db.execute(
            "SELECT categories.name FROM documents "
            "LEFT JOIN categories ON documents.category_id = categories.category_id "
            "WHERE documents.doc_id = ?",
            (doc_id,),
        ).fetchone()
        return row[0] if row else None

    def _build_result(self, doc_id: int, score: float, query_terms: list[str]) -> SearchResult:
        row = self._db.execute(
            "SELECT documents.title, documents.body, categories.name "
            "FROM documents LEFT JOIN categories "
            "ON documents.category_id = categories.category_id "
            "WHERE documents.doc_id = ?",
            (doc_id,),
        ).fetchone()
        title, body, category = (row or ("", "", None))
        return SearchResult(
            doc_id=doc_id,
            score=score,
            title=title,
            snippet=_highlight_snippet(body, query_terms),
            category=category,
        )

    # ------------------------------------------------------------------
    # suggest
    # ------------------------------------------------------------------

    def suggest(self, prefix: str, limit: int = 10) -> list[str]:
        """Autocomplete suggestions for ``prefix`` (trie prefix lookup)."""
        return self._trie.suggest(prefix.lower(), limit=limit)

    # ------------------------------------------------------------------
    # stats
    # ------------------------------------------------------------------

    def stats(self) -> dict:
        vocabulary_size = self._db.execute("SELECT COUNT(*) FROM terms").fetchone()[0]
        page_count, page_size = self._db.execute("PRAGMA page_count").fetchone()[0], \
            self._db.execute("PRAGMA page_size").fetchone()[0]
        return {
            "document_count": self._index.total_document_count(),
            "vocabulary_size": vocabulary_size,
            "avg_document_length": self._index.average_document_length(),
            "index_size_bytes": page_count * page_size,
        }

    # ------------------------------------------------------------------
    # index rebuild
    # ------------------------------------------------------------------

    def rebuild_index(self) -> dict:
        start = time.perf_counter()
        documents_indexed = self._index.rebuild_from_db()
        # Rebuilt in place (not swapped for a new AutocompleteTrie) so any
        # other holder of this same trie instance (e.g. IncrementalIndexer)
        # observes the rebuilt contents too.
        self._trie.clear()
        for term, document_frequency in self._index.vocabulary():
            self._trie.insert(term, document_frequency)
        took_ms = (time.perf_counter() - start) * 1000
        return {"documents_indexed": documents_indexed, "took_ms": took_ms}

    @property
    def trie(self) -> AutocompleteTrie:
        return self._trie


def _highlight_snippet(body: str, query_terms: list[str]) -> str:
    """Basic snippet highlighting: wraps whole-word, case-insensitive
    matches of ``query_terms`` in ``<mark>`` tags, windowed around the
    first match (or the start of the body if there is no match)."""
    if not body:
        return ""
    terms = sorted({t for t in query_terms if t}, key=len, reverse=True)
    if not terms:
        return body[:_SNIPPET_WINDOW]

    pattern = re.compile(r"\b(" + "|".join(re.escape(t) for t in terms) + r")\b", re.IGNORECASE)
    match = pattern.search(body)
    if match:
        center = match.start()
        start = max(0, center - _SNIPPET_WINDOW // 2)
    else:
        start = 0
    window = body[start : start + _SNIPPET_WINDOW]
    # Escape the document's own (untrusted, user-supplied) text *before*
    # inserting literal <mark> tags, so the only HTML in the result is the
    # highlighting markup this function adds -- never markup smuggled in
    # via a document's title/body (stored-XSS prevention).
    escaped_window = html.escape(window)
    return pattern.sub(lambda m: f"<mark>{html.escape(m.group(0))}</mark>", escaped_window)
