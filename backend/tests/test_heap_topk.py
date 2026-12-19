"""Unit tests for app.search.topk.heap_topk.HeapTopK.

See docs/algorithms.md section 3 for the bounded min-heap algorithm and the
deterministic tie-breaking rule (equal scores -> smaller doc_id ranks higher).
"""
from __future__ import annotations

from app.search.topk.heap_topk import HeapTopK, top_k_from_candidates


def test_fewer_candidates_than_k_returns_all_sorted_descending():
    topk = HeapTopK(k=5)
    for doc_id, score in [(1, 3.0), (2, 9.0), (3, 1.0)]:
        topk.offer(doc_id, score)
    assert topk.results() == [(2, 9.0), (1, 3.0), (3, 1.0)]


def test_more_candidates_than_k_keeps_only_the_highest_scores():
    topk = HeapTopK(k=2)
    for doc_id, score in [(1, 1.0), (2, 5.0), (3, 9.0), (4, 2.0), (5, 7.0)]:
        topk.offer(doc_id, score)
    assert topk.results() == [(3, 9.0), (5, 7.0)]


def test_tie_break_smaller_doc_id_ranks_higher():
    topk = HeapTopK(k=3)
    for doc_id, score in [(10, 5.0), (2, 5.0), (7, 5.0)]:
        topk.offer(doc_id, score)
    # All scores tie at 5.0 -- smaller doc_id sorts first (NFR-3 determinism).
    assert topk.results() == [(2, 5.0), (7, 5.0), (10, 5.0)]


def test_tie_break_when_evicting_from_a_full_heap():
    topk = HeapTopK(k=2)
    topk.offer(5, 4.0)
    topk.offer(9, 4.0)
    # A later tie at the same score as the current minimum must not evict it
    # (score must strictly beat the current minimum to be admitted).
    topk.offer(100, 4.0)
    assert topk.results() == [(5, 4.0), (9, 4.0)]


def test_strictly_higher_score_evicts_the_current_minimum():
    topk = HeapTopK(k=2)
    topk.offer(1, 1.0)
    topk.offer(2, 2.0)
    topk.offer(3, 10.0)
    assert topk.results() == [(3, 10.0), (2, 2.0)]


def test_len_reflects_heap_occupancy():
    topk = HeapTopK(k=3)
    assert len(topk) == 0
    topk.offer(1, 1.0)
    topk.offer(2, 2.0)
    assert len(topk) == 2
    topk.offer(3, 3.0)
    topk.offer(4, 4.0)
    assert len(topk) == 3


def test_k_must_be_positive():
    import pytest

    with pytest.raises(ValueError):
        HeapTopK(k=0)
    with pytest.raises(ValueError):
        HeapTopK(k=-1)


def test_top_k_from_candidates_convenience_wrapper():
    candidates = [(1, 2.0), (2, 8.0), (3, 5.0), (4, 8.0)]
    # Ties at 8.0 between doc 2 and doc 4 -> doc 2 (smaller id) ranks first.
    assert top_k_from_candidates(candidates, k=3) == [(2, 8.0), (4, 8.0), (3, 5.0)]


def test_empty_candidates_returns_empty_results():
    assert top_k_from_candidates([], k=5) == []
