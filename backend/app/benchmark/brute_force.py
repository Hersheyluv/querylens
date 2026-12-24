"""
Brute-force baseline: "no indexing at all". Tokenizes every document on
the fly for every query and scores by raw term-overlap count, then sorts
the full candidate set -- the lower bound docs/benchmark-plan.md section 1
says the inverted index + BM25 + heap Top-K must beat.
"""
from __future__ import annotations

from collections import Counter

from app.search.indexing.tokenizer import tokenize


class BruteForceEngine:
    """Scans ``documents`` (an in-memory list, no index) for every query."""

    def __init__(self, documents: list[tuple[int, str]]) -> None:
        """``documents``: list of ``(doc_id, body)`` pairs."""
        self._documents = documents

    def search(self, query_text: str, k: int = 10) -> list[tuple[int, float]]:
        query_terms = set(tokenize(query_text))
        if not query_terms:
            return []
        scored: list[tuple[int, float]] = []
        for doc_id, body in self._documents:
            term_counts = Counter(tokenize(body))
            score = sum(term_counts[t] for t in query_terms)
            if score > 0:
                scored.append((doc_id, float(score)))
        scored.sort(key=lambda item: (-item[1], item[0]))
        return scored[:k]
