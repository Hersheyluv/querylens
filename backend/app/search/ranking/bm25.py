"""
BM25 ranking.

score(D, Q) = sum_{qi in Q} IDF(qi) * (f(qi,D) * (k1 + 1)) /
              (f(qi,D) + k1 * (1 - b + b * |D| / avgdl))

IDF(qi) = ln( (N - df(qi) + 0.5) / (df(qi) + 0.5) + 1 )

See docs/algorithms.md section 2 for the full derivation, parameter
rationale, and why BM25 is used over raw TF-IDF.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from app.search.indexing.inverted_index import InvertedIndex


@dataclass(frozen=True)
class BM25Params:
    """Tunable BM25 parameters. Defaults per docs/algorithms.md section 2."""

    k1: float = 1.5
    b: float = 0.75


class BM25Scorer:
    """Computes BM25 relevance scores against an ``InvertedIndex``.

    Deliberately stateless aside from the index reference and params, so it
    can be constructed cheaply and reused identically by the search path and
    by ``app/benchmark`` (which re-scores the same corpus under different
    k1/b settings to compare ranking quality -- see docs/benchmark-plan.md).
    """

    def __init__(self, index: InvertedIndex, params: BM25Params | None = None) -> None:
        self._index = index
        self._params = params or BM25Params()

    def idf(self, term: str, total_document_count: int) -> float:
        """Smoothed IDF for ``term``. Complexity: O(1) given df(term)."""
        df = self._index.document_frequency(term)
        return math.log((total_document_count - df + 0.5) / (df + 0.5) + 1)

    def score(
        self,
        query_terms: list[str],
        doc_id: int,
        doc_length: int,
        avg_document_length: float,
        total_document_count: int,
    ) -> float:
        """BM25 score of a single document for the given query terms.

        Args:
            query_terms: tokenized, already-normalized query terms.
            doc_id: candidate document id.
            doc_length: token count of this document (``|D|``).
            avg_document_length: corpus-wide ``avgdl``.
            total_document_count: corpus-wide ``N``.

        Returns:
            The BM25 score (higher = more relevant). 0.0 if the document
            contains none of the query terms.

        Complexity: O(|query_terms|) given O(1) postings-frequency lookups
        per term (see InvertedIndex).
        """
        raise NotImplementedError(
            "Implemented in Phase 3 -- see docs/algorithms.md section 2 for the exact formula."
        )

    def score_candidates(
        self,
        query_terms: list[str],
        candidate_doc_ids: list[int],
        avg_document_length: float,
        total_document_count: int,
    ) -> list[tuple[int, float]]:
        """Score multiple candidate documents; returns (doc_id, score) pairs.

        This is the method the SearchEngine orchestration layer and the
        Top-K heap (``app.search.topk.heap_topk``) consume directly.
        """
        raise NotImplementedError("Implemented in Phase 3.")
