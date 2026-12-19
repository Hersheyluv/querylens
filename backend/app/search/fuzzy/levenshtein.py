"""
Levenshtein edit-distance fuzzy matching, with a threshold-limited (banded)
variant to keep per-query cost bounded, plus the policy for when fuzzy
matching is triggered at all.

See docs/algorithms.md section 5 for the DP recurrence, complexity
analysis, and the banding/length-filtering pruning strategy.
"""
from __future__ import annotations


def levenshtein_distance(a: str, b: str, max_distance: int | None = None) -> int:
    """Edit distance between ``a`` and ``b``.

    Args:
        a, b: strings to compare.
        max_distance: if given, the computation may return early with a
            value `> max_distance` (exact value not guaranteed) as soon as
            it's proven the true distance exceeds the threshold -- callers
            that only need a yes/no "within threshold" answer should treat
            any return value `> max_distance` as "too far", not rely on
            its exact magnitude. See docs/algorithms.md section 5,
            "banded DP" and "early exit".

    Complexity: O(len(a) * len(b)) unbounded, reduced to
    O((len(a) + len(b)) * max_distance) when ``max_distance`` is given
    (banded DP), with O(min(len(a), len(b))) space (rolling rows).
    """
    # Keep `b` as the shorter string so the rolling row is O(min(n, m)).
    if len(a) < len(b):
        a, b = b, a
    n, m = len(a), len(b)

    if max_distance is None:
        # Unbounded full DP, rolling two rows.
        previous = list(range(m + 1))
        for i in range(1, n + 1):
            current = [i] + [0] * m
            for j in range(1, m + 1):
                if a[i - 1] == b[j - 1]:
                    current[j] = previous[j - 1]
                else:
                    current[j] = 1 + min(previous[j], current[j - 1], previous[j - 1])
            previous = current
        return previous[m]

    # Banded DP: length difference alone can already exceed the threshold.
    if n - m > max_distance:
        return n - m

    sentinel = max_distance + 1
    previous = list(range(min(m, max_distance) + 1)) + [sentinel] * (m - max_distance)
    previous = previous[: m + 1]

    for i in range(1, n + 1):
        lo = max(1, i - max_distance)
        hi = min(m, i + max_distance)
        current = [sentinel] * (m + 1)
        if i <= max_distance:
            current[0] = i
        row_min = current[0] if i <= max_distance else sentinel
        for j in range(lo, hi + 1):
            if a[i - 1] == b[j - 1]:
                cost = previous[j - 1]
            else:
                delete = previous[j] if j <= len(previous) - 1 else sentinel
                insert = current[j - 1]
                substitute = previous[j - 1]
                cost = 1 + min(delete, insert, substitute)
            current[j] = cost
            if cost < row_min:
                row_min = cost
        if row_min > max_distance:
            # Early exit: this row's minimum already exceeds the threshold,
            # so the true distance can only be larger. No point continuing.
            return row_min
        previous = current

    return previous[m]


def is_within_distance(a: str, b: str, threshold: int) -> bool:
    """True if ``levenshtein_distance(a, b) <= threshold``.

    Applies the length-filtering pre-check from docs/algorithms.md section
    5 (``abs(len(a) - len(b)) <= threshold``) before running the banded DP,
    so clearly-too-different candidates are rejected in O(1).
    """
    if abs(len(a) - len(b)) > threshold:
        return False
    return levenshtein_distance(a, b, max_distance=threshold) <= threshold


def find_fuzzy_matches(query_term: str, vocabulary: list[str], max_distance: int = 2, limit: int = 5) -> list[str]:
    """Return up to ``limit`` vocabulary terms within ``max_distance`` of ``query_term``.

    This is the entry point the SearchEngine orchestration layer calls when
    a query term's exact/prefix match count is too low (the fuzzy
    "triggering policy" described in docs/algorithms.md section 5) --
    callers are responsible for first checking that triggering condition;
    this function itself always runs the fuzzy search given its inputs.

    Complexity: O(V' * (len(query_term) + avg candidate length) *
    max_distance), where V' is the vocabulary subset surviving the length
    pre-filter in ``is_within_distance`` -- not O(V * n * m) over the raw
    vocabulary.
    """
    scored: list[tuple[int, str]] = []
    for term in vocabulary:
        if abs(len(term) - len(query_term)) > max_distance:
            continue
        distance = levenshtein_distance(query_term, term, max_distance=max_distance)
        if distance <= max_distance:
            scored.append((distance, term))
    scored.sort(key=lambda item: (item[0], item[1]))
    return [term for _, term in scored[:limit]]


def should_trigger_fuzzy(exact_match_count: int, prefix_match_count: int, min_hits_threshold: int = 2) -> bool:
    """Decide whether fuzzy fallback should run for a query term.

    Per docs/algorithms.md section 5: fuzzy matching only triggers when
    both exact and prefix matches are below ``min_hits_threshold``, so the
    common case (correctly spelled, popular terms) stays on the fast
    trie/inverted-index path.
    """
    return (exact_match_count + prefix_match_count) < min_hits_threshold
