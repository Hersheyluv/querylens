"""
Heap-based Top-K retrieval.

Maintains a bounded min-heap of size K over (score, doc_id) candidates so
the full candidate set never needs sorting: O(M log K) instead of
O(M log M). See docs/algorithms.md section 3 for the complexity argument
and the deterministic tie-breaking rule.
"""
from __future__ import annotations

import heapq
from dataclasses import dataclass, field
from typing import Iterable


@dataclass(order=True)
class _HeapEntry:
    """Internal heap entry.

    Sort key is ``(score, negated_doc_id)`` so that Python's min-heap pops
    the *lowest* score first (correct for a bounded top-K min-heap), with
    ties broken by preferring the *smaller* doc_id to stay at the top of
    the final descending results -- see docs/algorithms.md section 3,
    "Deterministic tie-breaking".
    """

    sort_key: tuple[float, int] = field(compare=True)
    doc_id: int = field(compare=False)
    score: float = field(compare=False)


class HeapTopK:
    """Bounded min-heap selecting the top K highest-scoring documents.

    Usage:
        topk = HeapTopK(k=10)
        for doc_id, score in scored_candidates:
            topk.offer(doc_id, score)
        ranked_results = topk.results()  # descending by score, tie-broken by doc_id asc
    """

    def __init__(self, k: int) -> None:
        if k <= 0:
            raise ValueError("k must be a positive integer")
        self._k = k
        self._heap: list[_HeapEntry] = []

    def offer(self, doc_id: int, score: float) -> None:
        """Consider one (doc_id, score) candidate for inclusion in the top K.

        Complexity: O(log k) per call (heap push/pop), O(1) if the heap is
        full and the candidate doesn't beat the current minimum.
        """
        entry = _HeapEntry(sort_key=(score, -doc_id), doc_id=doc_id, score=score)
        if len(self._heap) < self._k:
            heapq.heappush(self._heap, entry)
        elif entry.sort_key > self._heap[0].sort_key:
            heapq.heapreplace(self._heap, entry)

    def results(self) -> list[tuple[int, float]]:
        """Drain the heap into a descending-score list of (doc_id, score).

        Complexity: O(k log k) to pop and reverse the final k elements.
        """
        ordered = [heapq.heappop(self._heap) for _ in range(len(self._heap))]
        ordered.reverse()
        return [(entry.doc_id, entry.score) for entry in ordered]

    def __len__(self) -> int:
        return len(self._heap)


def top_k_from_candidates(candidates: Iterable[tuple[int, float]], k: int) -> list[tuple[int, float]]:
    """Convenience wrapper: build a HeapTopK, offer all candidates, return results.

    Used directly by the benchmark suite to compare against a brute-force
    ``sorted(candidates, reverse=True)[:k]`` baseline -- see
    docs/benchmark-plan.md.
    """
    topk = HeapTopK(k=k)
    for doc_id, score in candidates:
        topk.offer(doc_id, score)
    return topk.results()
