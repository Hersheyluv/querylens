"""Unit tests for app.search.trie.autocomplete_trie.AutocompleteTrie.

See docs/algorithms.md section 4 for the node structure, insert/delete/
suggest complexity, and how the trie is kept in sync with incremental
vocabulary updates.
"""
from __future__ import annotations

from app.search.trie.autocomplete_trie import AutocompleteTrie


def test_insert_and_contains():
    trie = AutocompleteTrie()
    trie.insert("search")
    trie.insert("searching")
    assert trie.contains("search")
    assert trie.contains("searching")
    assert not trie.contains("sear")  # prefix only, not inserted as a word
    assert not trie.contains("searches")


def test_suggest_returns_only_matching_prefix_terms():
    trie = AutocompleteTrie()
    for term in ["search", "searching", "serve", "server", "seat"]:
        trie.insert(term)
    assert set(trie.suggest("sea")) == {"search", "searching", "seat"}
    assert set(trie.suggest("ser")) == {"serve", "server"}
    assert trie.suggest("zzz") == []


def test_suggest_ranks_by_frequency_descending():
    trie = AutocompleteTrie()
    trie.insert("search", frequency=5)
    trie.insert("searching", frequency=50)
    trie.insert("seat", frequency=1)
    assert trie.suggest("sea") == ["searching", "search", "seat"]


def test_suggest_configurable_limit():
    trie = AutocompleteTrie()
    trie.insert("a", frequency=1)
    trie.insert("ab", frequency=2)
    trie.insert("abc", frequency=3)
    trie.insert("abcd", frequency=4)
    assert trie.suggest("a", limit=2) == ["abcd", "abc"]
    assert len(trie.suggest("a", limit=1)) == 1
    assert trie.suggest("a", limit=1) == ["abcd"]
    assert len(trie.suggest("a", limit=100)) == 4


def test_suggest_empty_prefix_matches_everything_in_the_trie():
    trie = AutocompleteTrie()
    trie.insert("cat", frequency=2)
    trie.insert("car", frequency=1)
    assert set(trie.suggest("", limit=10)) == {"cat", "car"}


def test_suggest_with_nonpositive_limit_returns_empty():
    trie = AutocompleteTrie()
    trie.insert("cat")
    assert trie.suggest("cat", limit=0) == []


def test_delete_removes_term_and_prunes_dead_branch():
    trie = AutocompleteTrie()
    trie.insert("cat")
    trie.insert("car")
    trie.delete("cat")
    assert not trie.contains("cat")
    assert trie.contains("car")
    assert trie.suggest("ca") == ["car"]


def test_delete_shared_prefix_term_keeps_the_longer_term():
    trie = AutocompleteTrie()
    trie.insert("search")
    trie.insert("searching")
    trie.delete("search")
    assert not trie.contains("search")
    assert trie.contains("searching")
    assert trie.suggest("sear") == ["searching"]


def test_delete_nonexistent_term_is_a_no_op():
    trie = AutocompleteTrie()
    trie.insert("cat")
    trie.delete("dog")  # not present at all
    trie.delete("ca")  # present as a prefix only, not as a word
    assert trie.contains("cat")


def test_reinsert_after_delete_works():
    trie = AutocompleteTrie()
    trie.insert("cat", frequency=1)
    trie.delete("cat")
    trie.insert("cat", frequency=9)
    assert trie.contains("cat")
    assert trie.suggest("cat") == ["cat"]
