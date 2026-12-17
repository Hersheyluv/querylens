"""
Tokenization: raw document/query text -> normalized list of terms.

Per docs/requirements.md FR-1: lowercasing, punctuation stripping, and
simple stopword handling. No stemming is implemented -- docs/algorithms.md
does not specify a stemming scheme, and adding one would mean term matches
depend on an unspecified, unbenchmarked normalization step, so it is kept
out of scope for Phase 3 (a future phase could add it as an explicit,
benchmarked option per the benchmark-plan.md methodology).

Tokenization must be identical for documents at index time and for queries
at search time (see docs/architecture.md step 2a) -- both paths call
``tokenize`` below so they can never drift apart.
"""
from __future__ import annotations

import re

# A small, standard English stopword list -- common function words that
# carry little discriminative value for keyword search relevance. Kept
# intentionally short and simple per FR-1 ("simple stopword handling"),
# not a linguistically exhaustive list.
STOPWORDS: frozenset[str] = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "for", "from",
        "has", "he", "in", "is", "it", "its", "of", "on", "or", "that",
        "the", "to", "was", "were", "will", "with",
    }
)

# A "word" is a maximal run of alphanumeric characters; everything else
# (punctuation, whitespace, symbols) is a separator.
_WORD_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str, *, remove_stopwords: bool = True) -> list[str]:
    """Tokenize ``text`` into a list of normalized terms.

    Steps: lowercase -> split on runs of non-alphanumeric characters
    (which also strips punctuation) -> optionally drop stopwords.

    Args:
        text: raw document or query text.
        remove_stopwords: if True (default), terms in ``STOPWORDS`` are
            dropped. Query tokenization should use the same setting as
            document tokenization so vocabularies match.

    Returns:
        A list of terms in original order (not deduplicated -- callers
        that need per-term counts should count them from this list, e.g.
        via ``collections.Counter``).

    Complexity: O(len(text)).
    """
    if not text:
        return []
    words = _WORD_RE.findall(text.lower())
    if remove_stopwords:
        return [w for w in words if w not in STOPWORDS]
    return words
