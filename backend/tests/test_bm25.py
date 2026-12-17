"""Unit tests for app.search.ranking.bm25.BM25Scorer.

Expected scores are hand-computed directly from the BM25 formula in
docs/algorithms.md section 2 (k1=1.5, b=0.75), independently of
BM25Scorer's implementation, against the fixed CORPUS in conftest.py:

    D1: query processing requires an index       (len 4)
    D2: query execution uses an inverted index    (len 5)
    D3: ranking functions score each query result (len 6)
    D4: query query query                         (len 3)
    D5: a rare unicorn appears here                (len 4)

    N = 5, avgdl = (4+5+6+3+4)/5 = 4.4
    df(query) = 4   -> IDF(query)   = ln((5-4+0.5)/(4+0.5) + 1) = ln(1 + 1/3) = 0.28768207245178085
    df(unicorn) = 1 -> IDF(unicorn) = ln((5-1+0.5)/(1+0.5) + 1) = ln(4)       = 1.3862943611198906

    BM25(term, doc) = IDF(term) * f*(k1+1) / (f + k1*(1 - b + b*|D|/avgdl))

Worked examples (arithmetic shown; see the per-test comments for each case):

    D1, "query", f=1, |D|=4:
        denom = 1 + 1.5*(0.25 + 0.75*(4/4.4)) = 1 + 1.5*0.9318181818 = 2.397727273
        score = 0.28768207245178085 * (1*2.5 / 2.397727273) = 0.299952871750672

    D4, "query", f=3, |D|=3:
        denom = 3 + 1.5*(0.25 + 0.75*(3/4.4)) = 3 + 1.5*0.7613636364 = 4.142045455
        score = 0.28768207245178085 * (3*2.5 / 4.142045455) = 0.5209058102007554

    D5, "unicorn", f=1, |D|=4:
        denom = 1 + 1.5*(0.25 + 0.75*(4/4.4)) = 2.397727273   (same denom shape as D1, different IDF)
        score = 1.3862943611198906 * (1*2.5 / 2.397727273) = 1.4454254002197913

    D3, "query", f=1, |D|=6:
        denom = 1 + 1.5*(0.25 + 0.75*(6/4.4)) = 1 + 1.5*1.272727273 = 2.909090909
        score = 0.28768207245178085 * (1*2.5 / 2.909090909) = 0.24722678101324916
"""
from __future__ import annotations

import math

from app.search.ranking.bm25 import BM25Params, BM25Scorer

N = 5
AVGDL = 22 / 5  # 4.4
K1 = 1.5
B = 0.75

TOLERANCE = 1e-9


def _expected_idf(df: int) -> float:
    return math.log((N - df + 0.5) / (df + 0.5) + 1)


def _expected_bm25(f: int, doc_length: int, df: int) -> float:
    idf = _expected_idf(df)
    numerator = f * (K1 + 1)
    denom = f + K1 * (1 - B + B * doc_length / AVGDL)
    return idf * numerator / denom


def test_bm25_single_term_common_word_doc1(populated_index):
    scorer = BM25Scorer(populated_index)
    score = scorer.score(["query"], doc_id=1, doc_length=4, avg_document_length=AVGDL, total_document_count=N)
    expected = _expected_bm25(f=1, doc_length=4, df=4)
    assert expected == pytest_approx(0.299952871750672)
    assert score == pytest_approx(expected)


def test_bm25_term_frequency_saturation_doc4(populated_index):
    """D4 repeats "query" 3 times in a short (len 3) document -- BM25 should
    score it well above D1 (tf=1) but not 3x as much, due to saturation."""
    scorer = BM25Scorer(populated_index)
    score_d1 = scorer.score(["query"], doc_id=1, doc_length=4, avg_document_length=AVGDL, total_document_count=N)
    score_d4 = scorer.score(["query"], doc_id=4, doc_length=3, avg_document_length=AVGDL, total_document_count=N)

    expected_d4 = _expected_bm25(f=3, doc_length=3, df=4)
    assert expected_d4 == pytest_approx(0.5209058102007554)
    assert score_d4 == pytest_approx(expected_d4)

    # Saturation: score roughly doubled (not tripled) for 3x the term frequency.
    assert score_d4 > score_d1
    assert score_d4 < 3 * score_d1


def test_bm25_rare_term_scores_higher_than_common_term(populated_index):
    """"unicorn" (df=1, rare) vs "query" (df=4, common) at the same tf and
    doc_length -- the rare term must score strictly higher due to IDF."""
    scorer = BM25Scorer(populated_index)
    score_unicorn = scorer.score(["unicorn"], doc_id=5, doc_length=4, avg_document_length=AVGDL, total_document_count=N)
    score_query = scorer.score(["query"], doc_id=1, doc_length=4, avg_document_length=AVGDL, total_document_count=N)

    expected_unicorn = _expected_bm25(f=1, doc_length=4, df=1)
    assert expected_unicorn == pytest_approx(1.4454254002197913)
    assert score_unicorn == pytest_approx(expected_unicorn)
    assert score_unicorn > score_query


def test_bm25_length_normalization_penalizes_longer_document(populated_index):
    """Same term, same raw tf=1, but D3 (len 6, above avgdl) vs D1 (len 4,
    below avgdl): the longer document should score lower."""
    scorer = BM25Scorer(populated_index)
    score_d1 = scorer.score(["query"], doc_id=1, doc_length=4, avg_document_length=AVGDL, total_document_count=N)
    score_d3 = scorer.score(["query"], doc_id=3, doc_length=6, avg_document_length=AVGDL, total_document_count=N)

    expected_d3 = _expected_bm25(f=1, doc_length=6, df=4)
    assert expected_d3 == pytest_approx(0.24722678101324916)
    assert score_d3 == pytest_approx(expected_d3)
    assert score_d3 < score_d1


def test_bm25_document_with_no_query_terms_scores_zero(populated_index):
    scorer = BM25Scorer(populated_index)
    # D5 contains none of these query terms.
    score = scorer.score(
        ["processing", "execution"], doc_id=5, doc_length=4, avg_document_length=AVGDL, total_document_count=N
    )
    assert score == 0.0


def test_bm25_query_term_not_in_vocabulary_contributes_zero(populated_index):
    scorer = BM25Scorer(populated_index)
    score_with_junk = scorer.score(
        ["query", "zzznotaword"], doc_id=1, doc_length=4, avg_document_length=AVGDL, total_document_count=N
    )
    score_without_junk = scorer.score(
        ["query"], doc_id=1, doc_length=4, avg_document_length=AVGDL, total_document_count=N
    )
    assert score_with_junk == pytest_approx(score_without_junk)


def test_bm25_empty_query_scores_zero(populated_index):
    scorer = BM25Scorer(populated_index)
    score = scorer.score([], doc_id=1, doc_length=4, avg_document_length=AVGDL, total_document_count=N)
    assert score == 0.0


def test_bm25_empty_corpus_scores_zero(db_connection):
    from app.search.indexing.inverted_index import InvertedIndex

    empty_index = InvertedIndex(db_connection)
    scorer = BM25Scorer(empty_index)
    # avg_document_length is 0 in a truly empty corpus; must not raise
    # ZeroDivisionError.
    score = scorer.score(["query"], doc_id=1, doc_length=0, avg_document_length=0.0, total_document_count=0)
    assert score == 0.0


def test_score_candidates_ranks_rare_term_doc_first(populated_index):
    scorer = BM25Scorer(populated_index)
    results = scorer.score_candidates(
        ["unicorn"], candidate_doc_ids=[1, 2, 3, 4, 5], avg_document_length=AVGDL, total_document_count=N
    )
    results_by_doc = dict(results)
    assert results_by_doc[5] == pytest_approx(_expected_bm25(f=1, doc_length=4, df=1))
    for doc_id in (1, 2, 3, 4):
        assert results_by_doc[doc_id] == 0.0


def test_idf_matches_hand_computed_values(populated_index):
    scorer = BM25Scorer(populated_index)
    assert scorer.idf("query", total_document_count=N) == pytest_approx(0.28768207245178085)
    assert scorer.idf("unicorn", total_document_count=N) == pytest_approx(1.3862943611198906)


def test_custom_k1_b_params_change_score(populated_index):
    default_scorer = BM25Scorer(populated_index)
    custom_scorer = BM25Scorer(populated_index, BM25Params(k1=1.2, b=0.0))

    default_score = default_scorer.score(["query"], doc_id=3, doc_length=6, avg_document_length=AVGDL, total_document_count=N)
    # b=0 disables length normalization entirely, so a longer-than-average
    # document (D3) should score relatively higher than with b=0.75.
    custom_score = custom_scorer.score(["query"], doc_id=3, doc_length=6, avg_document_length=AVGDL, total_document_count=N)
    assert custom_score != pytest_approx(default_score)


def pytest_approx(value):
    import pytest

    return pytest.approx(value, abs=TOLERANCE)
