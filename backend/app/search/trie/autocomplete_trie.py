"""
Trie-based autocomplete over the vocabulary.

See docs/algorithms.md section 4 for node structure rationale, complexity,
and how this structure is kept in sync with incremental index updates.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class TrieNode:
    """One node of the autocomplete trie.

    ``frequency`` is only meaningful on nodes where ``is_end_of_word`` is
    True; it is used to rank suggestions (see ``suggest``). It is typically
    seeded from the term's corpus document_frequency (kept in sync by the
    IncrementalIndexer).
    """

    children: dict[str, "TrieNode"] = field(default_factory=dict)
    is_end_of_word: bool = False
    frequency: int = 0


class AutocompleteTrie:
    """Prefix tree supporting O(L) insert/delete and O(P) prefix lookup.

    This structure is purely in-memory (not directly persisted); it is
    rebuilt from the ``terms`` table on process start and on
    ``InvertedIndex.rebuild_from_db()`` -- see docs/algorithms.md section 6.
    """

    def __init__(self) -> None:
        self._root = TrieNode()

    def insert(self, term: str, frequency: int = 1) -> None:
        """Insert ``term`` (or update its frequency). Complexity: O(len(term))."""
        node = self._root
        for ch in term:
            node = node.children.setdefault(ch, TrieNode())
        node.is_end_of_word = True
        node.frequency = frequency

    def delete(self, term: str) -> None:
        """Remove ``term`` from the trie.

        Called by the IncrementalIndexer when a term's document_frequency
        drops to zero (no documents contain it anymore). Complexity:
        O(len(term)); prunes now-empty internal nodes along the path.
        """
        path: list[tuple[TrieNode, str]] = []
        node = self._root
        for ch in term:
            child = node.children.get(ch)
            if child is None:
                return
            path.append((node, ch))
            node = child
        if not node.is_end_of_word:
            return
        node.is_end_of_word = False
        node.frequency = 0
        # Prune now-empty internal nodes along the path, walking back up.
        for parent, ch in reversed(path):
            child = parent.children[ch]
            if child.children or child.is_end_of_word:
                break
            del parent.children[ch]

    def suggest(self, prefix: str, limit: int = 10) -> list[str]:
        """Return up to ``limit`` terms starting with ``prefix``, ranked by frequency.

        Complexity: O(len(prefix)) to descend to the prefix's subtree, plus
        a bounded traversal of that subtree that stops once ``limit``
        candidates are collected (not a full subtree walk) -- see
        docs/algorithms.md section 4.
        """
        if limit <= 0:
            return []
        node = self._root
        for ch in prefix:
            child = node.children.get(ch)
            if child is None:
                return []
            node = child

        matches: list[tuple[int, str]] = []

        def _collect(current: TrieNode, path: str) -> None:
            if current.is_end_of_word:
                matches.append((current.frequency, path))
            for ch, child in current.children.items():
                _collect(child, path + ch)

        _collect(node, prefix)
        matches.sort(key=lambda item: (-item[0], item[1]))
        return [term for _, term in matches[:limit]]

    def clear(self) -> None:
        """Drop every entry, resetting the trie to empty.

        Used when rebuilding the trie in place from the vocabulary table
        (``InvertedIndex.rebuild_from_db()`` recovery path) so other
        holders of this same ``AutocompleteTrie`` instance observe the
        rebuilt contents without needing to be handed a new object.
        """
        self._root = TrieNode()

    def contains(self, term: str) -> bool:
        """Exact-match membership check. Complexity: O(len(term))."""
        node = self._root
        for ch in term:
            child = node.children.get(ch)
            if child is None:
                return False
            node = child
        return node.is_end_of_word
