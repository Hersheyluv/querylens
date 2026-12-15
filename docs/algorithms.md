# QueryLens — Algorithm Design

For each core algorithm: the problem it solves, the data structures used, time/space
complexity, and why it fits QueryLens.

---

## 1. Inverted index

**Problem:** given a query term, quickly find every document containing it, with enough
statistics (term frequency, document frequency, document length) to rank matches, without
scanning every document at query time.

**Data structures:**
- **Vocabulary table**: `term -> term_id`, plus `document_frequency` (number of distinct
  documents containing the term). Backed by SQLite `terms` table, with an in-memory `dict[str,
  int]` cache for hot-path lookups.
- **Postings list**: for each `term_id`, a list of `(doc_id, term_frequency, positions:
  list[int] | None)` tuples. Positions are optional (used for phrase queries / snippet
  highlighting, not required for base BM25 ranking). Backed by SQLite `postings` table indexed
  on `(term_id)`, sorted by `doc_id` to allow merge-style intersection.
- **Document-length table** (`doc_stats`): `doc_id -> token_count`, plus a single aggregate row
  (or computed value) for `avg_document_length` across the corpus -- both required for BM25's
  length-normalization term.

**Complexity:**
- Postings lookup for a single term: O(1) amortized to find the postings list head (hash lookup
  on `term_id`), then O(df(t)) to read its `df(t)`-length postings list, where `df(t)` is that
  term's document frequency.
- Insert a new `(term, doc_id, tf)` posting: O(log df(t)) if postings are kept sorted by `doc_id`
  in a structure supporting sorted insert (SQLite index), or O(1) amortized append + periodic
  re-sort if append-only with deferred ordering.
- Space: O(sum over terms of df(t)) = O(total number of distinct (term, document) pairs), i.e.
  proportional to corpus size, not quadratic.

**Why appropriate:** search workloads are read-heavy and term-keyed; an inverted index turns "do
any of these N documents contain term X" into a direct lookup instead of an O(N) scan, which is
the foundational data structure every real search engine (and SQLite FTS5 itself) uses.

---

## 2. BM25 ranking

**Problem:** given a set of candidate documents (from the inverted index), assign each a
relevance score for the query that accounts for term rarity, term saturation, and document
length, better than raw term-frequency counting.

**Formula** (Okapi BM25), for query `Q = {q1, ..., qn}` and document `D`:

```
score(D, Q) = sum_{i=1..n} IDF(qi) * ( f(qi, D) * (k1 + 1) ) / ( f(qi, D) + k1 * (1 - b + b * |D| / avgdl) )
```

where:
- `f(qi, D)` = raw term frequency of `qi` in `D` (from the postings list).
- `|D|` = length (token count) of `D`; `avgdl` = average document length across the corpus
  (both from `doc_stats`).
- `k1` (typically 1.2-2.0, default **1.5** in QueryLens) controls term-frequency saturation: how
  quickly additional occurrences of a term stop adding much extra score.
- `b` (0-1, default **0.75**) controls how strongly document length is normalized: `b=1` fully
  normalizes by length, `b=0` disables length normalization entirely.
- `IDF(qi)` (inverse document frequency), using the standard BM25 smoothed form:

```
IDF(qi) = ln( (N - df(qi) + 0.5) / (df(qi) + 0.5) + 1 )
```

where `N` is total document count and `df(qi)` is the number of documents containing `qi` (read
directly from the vocabulary table -- no scan needed).

**Why BM25 over raw TF-IDF here:**
- **Saturation:** raw TF-IDF scores grow linearly (or log-linearly) without bound as a term
  repeats; BM25's denominator `f + k1*(...)` saturates, so a document repeating a term 50 times
  doesn't dominate one that uses it 5 times relevantly -- this matches real relevance judgments
  better.
- **Length normalization:** TF-IDF alone favors long documents (more chances to contain query
  terms). BM25's `|D|/avgdl` term penalizes documents longer than average proportionally to `b`,
  which matters for a corpus with mixed document lengths.
- **Tunable, interpretable parameters** (`k1`, `b`) make it easy to demonstrate understanding in
  an interview setting and to empirically tune against the labelled relevance set (see
  docs/benchmark-plan.md).

**Complexity:** O(|Q| * avg postings length touched) to score all candidates -- i.e. linear in
the number of (query term, candidate document) pairs, not in corpus size.

---

## 3. Heap-based Top-K retrieval

**Problem:** out of M scored candidate documents, return only the top K by score, without
sorting all M.

**Data structure:** a fixed-capacity **min-heap** of size K (Python's `heapq`), storing
`(score, doc_id)` tuples, with a stable deterministic tie-break.

**Algorithm:**
1. For each candidate `(doc_id, score)`:
   - If heap has fewer than K elements, push.
   - Else if `score > heap[0].score` (the current minimum of the top-K set), pop the minimum and
     push the new candidate.
2. After processing all M candidates, pop everything and reverse to get descending order.

**Complexity:** O(M log K) time, O(K) space -- versus O(M log M) time and O(M) space for sorting
every candidate. Since K is a small constant (10-50) and M (candidate count) can be large for
common terms, `log K << log M`, and the heap never holds more than K elements, which matters
when M is tens of thousands.

**Deterministic tie-breaking:** BM25 scores can tie exactly (e.g., two documents with identical
term-frequency/length stats). To keep results reproducible across runs (NFR-3), the heap compares
on `(score, -doc_id)` -- so for equal scores, the document with the *smaller* `doc_id` sorts to
the top of the final descending output (push/pop logic implemented with explicit tuple
comparison rather than relying on insertion order, which Python's `heapq` does not guarantee for
ties).

---

## 4. Trie-based autocomplete

**Problem:** given a partial query term (prefix), return matching vocabulary terms quickly,
ranked by some notion of popularity (e.g., corpus frequency).

**Data structure:** a standard trie (prefix tree): each node has a `dict[str, TrieNode]` mapping
the next character to a child node, a boolean `is_end_of_word`, and (for ranking suggestions) a
`frequency` counter stored at terminal nodes, aggregated from the vocabulary's document
frequency or collection frequency.

**Complexity:**
- Insertion of a term of length L: O(L) -- one hash-map lookup/insert per character.
- Prefix traversal to find the subtree matching a prefix of length P: O(P).
- Collecting up to `limit` suggestions from that subtree: O(number of nodes visited in subtree),
  bounded by a small-first DFS/BFS with early termination once `limit` results are collected
  (not a full subtree traversal when the subtree is large) -- in practice O(limit * avg suffix
  length) rather than O(size of subtree).
- Space: O(total characters across all inserted terms), with shared prefixes deduplicated
  (e.g., "search" and "searching" share the "search" path), which is more space-efficient than
  storing every term as a separate string for prefix queries.

**Why a trie over, say, a sorted list + binary search:** a trie gives O(P) prefix descent
regardless of vocabulary size, while a sorted-list approach needs O(log V) to find the prefix
boundary (fine) but then still needs to walk/scan a range (comparable), and, critically, a trie
is trivial to update incrementally (O(L) insert/delete) whereas a sorted list needs O(V) shifts
on insert in the worst case -- which matters directly for FR-11 (trie kept in sync with
incremental updates).

**Keeping the trie in sync with incremental updates:** when the Incremental Indexer adds a
previously-unseen term to the vocabulary (document frequency goes 0 -> 1), it also calls
`AutocompleteTrie.insert(term)`. When a term's last occurrence is removed (document frequency
drops to 0), it calls `AutocompleteTrie.delete(term)`. The trie is an in-memory structure (not
persisted relationally); on process restart it is rebuilt from the vocabulary table in O(total
vocabulary characters) -- see "Incremental indexing" below for the full recovery story.

---

## 5. Levenshtein edit-distance fuzzy matching

**Problem:** tolerate typos in query terms (e.g., "serach" -> "search") by finding vocabulary
terms within a small edit distance of the query term.

**DP recurrence:** for strings `a` (length `n`) and `b` (length `m`), define `D[i][j]` = edit
distance between `a[0..i)` and `b[0..j)`:

```
D[0][j] = j
D[i][0] = i
D[i][j] = D[i-1][j-1]                                   if a[i-1] == b[j-1]
D[i][j] = 1 + min(D[i-1][j], D[i][j-1], D[i-1][j-1])     otherwise
                 (delete)   (insert)    (substitute)
```

The answer is `D[n][m]`.

**Complexity:** O(n*m) time and, naively, O(n*m) space for the full table; QueryLens's
implementation uses the standard **rolling-two-rows** optimization, reducing space to O(min(n,
m)) since each cell only depends on the row above and the current row.

**Threshold-limited (banded) variant to avoid O(n*m) on every query:** computing full edit
distance against *every* vocabulary term for *every* query term would be O(V * n * m) where V is
vocabulary size -- far too slow. QueryLens bounds this two ways:
1. **Length filtering first:** only vocabulary terms whose length differs from the query term's
   length by at most `max_edit_distance` can possibly be within that edit distance (since each
   edit changes length by at most 1), so candidates are pre-filtered to `|len(term) - len(query)|
   <= threshold` using the trie/vocabulary length index -- this alone eliminates most of the
   vocabulary for a small threshold.
2. **Banded DP:** for each remaining candidate, instead of filling the full n x m table, only the
   diagonal band of width `2*threshold + 1` around the main diagonal is computed (cells outside
   the band are guaranteed to exceed the threshold and are treated as infinity/pruned), reducing
   per-candidate cost from O(n*m) to O((n + m) * threshold) -- a significant saving when
   `threshold` (typically 1-2) is much smaller than the string lengths.
3. **Early exit:** if a row's minimum value already exceeds the threshold, computation for that
   candidate aborts immediately rather than filling the remaining rows.

**When fuzzy matching is triggered (not on every query):** fuzzy matching is only invoked for a
query term when **exact match and prefix match in the trie both return zero or very few (below a
small configurable threshold, e.g., < 2) vocabulary hits**. If a query term exactly matches a
vocabulary term, or strong prefix matches exist, fuzzy matching is skipped entirely for that term
-- this keeps the common case (correctly spelled, popular terms) at trie/inverted-index speed,
and only pays the more expensive edit-distance cost for the minority of terms that look like
possible typos. This triggering policy is itself a benchmarked parameter (see
docs/benchmark-plan.md).

---

## 6. Incremental indexing

**Problem:** adding, editing, or deleting one document should update the index in time
proportional to that document's size, not the whole corpus -- a full rebuild for every edit
would be O(corpus size) per edit, unacceptable for an interactive Document Explorer (FR-14 to
FR-16, NFR-2).

**On document create** (`IncrementalIndexer.on_document_created`):
1. Tokenize the new document's text -> list of terms with per-term counts (term frequencies).
2. For each distinct term: look up or create its `term_id` in the vocabulary; insert a new
   posting `(term_id, doc_id, tf)`; increment that term's `document_frequency` by 1 (only on
   first occurrence in this document, i.e., once per distinct term, not per occurrence).
   If this is the term's *first* appearance in the vocabulary (document_frequency goes 0 -> 1),
   also insert it into the autocomplete trie.
3. Insert a `doc_stats` row `(doc_id, token_count)`; update the running corpus-level aggregate
   used to compute `avg_document_length` (sum of lengths and document count, so the average is
   O(1) to recompute: `avg = total_length / doc_count`).

**On document update:** implemented as delete-old then insert-new, scoped to that document's old
and new token sets (FR-15) -- this keeps the implementation simple and correct (reusing the
create/delete paths) at the cost of doing slightly more work than a pure diff would for
small edits; given document edits are not the hot path (unlike search), this trade-off is
acceptable.

**On document delete** (`IncrementalIndexer.on_document_delete`):
1. Look up the document's stored term set (from its postings entries, found via a `doc_id ->
   term_ids` reverse lookup maintained alongside postings, or re-tokenizing the stored original
   text).
2. For each term: remove the `(term_id, doc_id)` posting; decrement `document_frequency`; if it
   hits 0, remove the term from the vocabulary and from the autocomplete trie.
3. Remove the `doc_stats` row for `doc_id`; update the running total-length/doc-count aggregate.

**Complexity:** all three operations are O(distinct terms in the affected document), independent
of total corpus size -- satisfying NFR-2.

**Full-rebuild recovery path:** the in-memory trie (and any in-memory caches) are not
persisted directly; if the process restarts, or if an incremental update is suspected to have
drifted from the SQLite source of truth (e.g., after a crash mid-update, or manual DB edits),
`POST /api/index/rebuild` triggers `InvertedIndex.rebuild_from_db()`:
1. Truncate in-memory structures (vocabulary cache, trie).
2. Stream every row from `documents`, re-tokenize, and re-run the same create-path logic as
   `on_document_created` for each, in a single pass, writing postings/vocabulary/doc_stats fresh
   (replacing, not appending, to existing SQLite tables).
3. Rebuild the trie from the resulting vocabulary table.

This is intentionally O(corpus size) -- it's a recovery/consistency tool, not a hot path, used
rarely (after bulk imports, suspected drift, or schema migrations), and its cost is exactly what
the incremental path exists to avoid paying on every single-document edit.
