"""
Deterministic synthetic corpus generator for the benchmark suite.

See docs/benchmark-plan.md section 2/6: generation is seeded so the same
corpus size always produces byte-identical output, making benchmark runs
reproducible. Documents are built from a small fixed vocabulary of
"topics" so there is real term overlap/skew (some terms common, some
rare) rather than uniform random noise, giving BM25/IDF something
meaningful to differentiate on.
"""
from __future__ import annotations

import random

_TOPIC_SENTENCES: list[list[str]] = [
    ["query", "processing", "requires", "tokenization", "and", "an", "inverted", "index"],
    ["ranking", "functions", "such", "as", "bm25", "score", "documents", "for", "a", "search", "query"],
    ["the", "heap", "based", "top", "k", "algorithm", "avoids", "sorting", "every", "candidate"],
    ["autocomplete", "tries", "support", "fast", "prefix", "lookup", "for", "suggestions"],
    ["levenshtein", "edit", "distance", "finds", "fuzzy", "matches", "for", "misspelled", "terms"],
    ["incremental", "indexing", "keeps", "the", "index", "consistent", "after", "each", "update"],
    ["gardening", "in", "the", "morning", "helps", "roses", "and", "tomatoes", "grow", "well"],
    ["baking", "sourdough", "bread", "requires", "patience", "and", "a", "good", "starter"],
    ["the", "weather", "forecast", "predicts", "rain", "across", "the", "region", "this", "week"],
    ["mountain", "hiking", "trails", "offer", "scenic", "views", "of", "the", "valley", "below"],
]

_CATEGORIES = ["engineering", "lifestyle", "weather", "outdoors"]


def generate_corpus(size: int, seed: int = 42) -> list[tuple[str, str, str]]:
    """Generate ``size`` synthetic ``(title, body, category)`` documents.

    Complexity: O(size). Deterministic for a fixed ``(size, seed)`` pair.
    """
    rng = random.Random(seed)
    documents: list[tuple[str, str, str]] = []
    for i in range(size):
        num_sentences = rng.randint(2, 4)
        sentences = rng.sample(_TOPIC_SENTENCES, k=num_sentences)
        words: list[str] = []
        for sentence in sentences:
            words.extend(sentence)
        rng.shuffle(words)
        body = " ".join(words)
        title = f"Document {i + 1}: {' '.join(words[:4]).title()}"
        category = _CATEGORIES[i % len(_CATEGORIES)]
        documents.append((title, body, category))
    return documents
