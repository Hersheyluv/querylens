"""Unit tests for app.search.fuzzy.levenshtein.

See docs/algorithms.md section 5 for the DP recurrence, the banded/
length-filtering pruning strategy, and the fuzzy-triggering policy.
"""
from __future__ import annotations

from app.search.fuzzy.levenshtein import (
    find_fuzzy_matches,
    is_within_distance,
    levenshtein_distance,
    should_trigger_fuzzy,
)


def test_identical_strings_have_zero_distance():
    assert levenshtein_distance("search", "search") == 0


def test_empty_strings():
    assert levenshtein_distance("", "") == 0
    assert levenshtein_distance("search", "") == len("search")
    assert levenshtein_distance("", "search") == len("search")


def test_completely_different_strings():
    # No characters in common -- classic worked example, distance 3.
    assert levenshtein_distance("cat", "dog") == 3


def test_single_edit_operations():
    assert levenshtein_distance("cat", "cats") == 1  # insertion
    assert levenshtein_distance("cats", "cat") == 1  # deletion
    assert levenshtein_distance("cat", "cot") == 1  # substitution


def test_classic_kitten_sitting_example():
    assert levenshtein_distance("kitten", "sitting") == 3


def test_banded_distance_matches_unbounded_within_threshold():
    assert levenshtein_distance("search", "serach", max_distance=2) == 2
    assert levenshtein_distance("search", "serach") == 2


def test_banded_distance_reports_over_threshold_when_strings_diverge():
    # "cat" vs "dog" has true distance 3; with a tight band the implementation
    # is only guaranteed to report something > max_distance, not the exact
    # value (see the max_distance docstring).
    result = levenshtein_distance("cat", "dog", max_distance=1)
    assert result > 1


def test_is_within_distance_true_cases():
    assert is_within_distance("search", "search", 0)
    assert is_within_distance("search", "serach", 2)
    assert is_within_distance("kitten", "sitting", 3)


def test_is_within_distance_false_cases():
    assert not is_within_distance("search", "serach", 1)
    assert not is_within_distance("cat", "dog", 2)
    assert not is_within_distance("", "abc", 2)


def test_is_within_distance_length_prefilter_shortcuts_without_dp():
    # abs(len diff) > threshold -- must be rejected without needing a correct
    # DP result (works even for wildly different strings).
    assert not is_within_distance("a", "abcdefg", 1)


def test_find_fuzzy_matches_returns_closest_terms_sorted():
    vocabulary = ["search", "serach", "research", "church", "sear"]
    matches = find_fuzzy_matches("search", vocabulary, max_distance=2, limit=5)
    assert matches[0] == "search"  # exact match, distance 0, sorts first
    assert "serach" in matches  # distance 1
    assert "church" not in matches  # distance > 2


def test_find_fuzzy_matches_respects_limit():
    vocabulary = ["sear", "sears", "seard", "seart", "sead"]
    matches = find_fuzzy_matches("sear", vocabulary, max_distance=2, limit=2)
    assert len(matches) == 2


def test_find_fuzzy_matches_empty_vocabulary():
    assert find_fuzzy_matches("search", [], max_distance=2) == []


def test_find_fuzzy_matches_no_candidates_within_threshold():
    assert find_fuzzy_matches("search", ["xyz", "unrelated"], max_distance=1) == []


def test_should_trigger_fuzzy_when_hits_are_low():
    assert should_trigger_fuzzy(exact_match_count=0, prefix_match_count=0)
    assert should_trigger_fuzzy(exact_match_count=1, prefix_match_count=0)


def test_should_trigger_fuzzy_skipped_when_hits_are_sufficient():
    assert not should_trigger_fuzzy(exact_match_count=1, prefix_match_count=1)
    assert not should_trigger_fuzzy(exact_match_count=5, prefix_match_count=0)


def test_should_trigger_fuzzy_custom_threshold():
    assert should_trigger_fuzzy(
        exact_match_count=2, prefix_match_count=1, min_hits_threshold=5
    )
    assert not should_trigger_fuzzy(
        exact_match_count=2, prefix_match_count=1, min_hits_threshold=2
    )
