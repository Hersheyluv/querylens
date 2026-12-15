# QueryLens — Requirements & Scope

## 1. Purpose

QueryLens is a from-scratch information-retrieval and relevance-ranking engine. It exists to
demonstrate (and let its author reason concretely about) core search-engine internals:
tokenization, inverted indexing, probabilistic ranking (BM25), efficient Top-K selection,
autocomplete, fuzzy matching, and incremental index maintenance — with reproducible, measured
performance comparisons against a brute-force baseline and SQLite's FTS5 extension.

## 2. Goals

1. Index a corpus of text documents and persist the index durably in SQLite.
2. Serve ranked search results for free-text queries using a hand-written BM25 implementation,
   not a third-party ranking library.
3. Return the Top-K most relevant results efficiently (heap-based selection), without sorting
   the entire candidate set, for large candidate pools.
4. Offer prefix-based autocomplete suggestions via a trie built over indexed vocabulary.
5. Tolerate typos in queries via Levenshtein edit-distance fuzzy matching, triggered selectively
   (not on every query) to control latency.
6. Support incremental indexing: creating, updating, or deleting a single document must update
   the index in time proportional to that document's size, not the whole corpus.
7. Provide a Document Explorer UI for CRUD on the corpus, a Search Workspace UI for querying,
   a Search Analytics UI for index/latency stats, and a Benchmark Lab UI comparing engines.
8. Produce reproducible benchmark results: index construction time, incremental update time,
   query latency (median/p95), Top-K retrieval time, and ranking quality (Precision@K, NDCG@K).

## 3. Non-goals (explicitly out of scope)

- **No external or managed search service** (Elasticsearch, OpenSearch, Meilisearch, Algolia,
  Solr, etc.) — the retrieval/ranking core must be original Python code.
- No distributed indexing, sharding, or multi-node replication. Single-process, single-machine.
- No semantic/embedding-based (vector) search in Phases 1–8; may be considered as a Phase 10+
  extension, clearly separated from the classical IR core.
- No authentication, authorization, or multi-tenant document isolation.
- No support for non-text document formats (PDF/DOCX parsing) in the initial scope — plain text
  / JSON documents with a title and body field only.
- No real-time multi-client concurrent write consistency guarantees beyond SQLite's own
  transaction semantics (single-writer assumption is acceptable).

## 4. Functional requirements

### 4.1 Indexing
- FR-1: The system shall tokenize document text (lowercasing, punctuation stripping, simple
  stopword handling) into terms.
- FR-2: The system shall build and persist an inverted index mapping each term to a postings
  list of (document_id, term_frequency, \[positions]).
- FR-3: The system shall maintain a vocabulary table with per-term document frequency.
- FR-4: The system shall maintain per-document length and corpus-wide average document length,
  required for BM25 normalization.
- FR-5: The system shall support a full index rebuild (`POST /api/index/rebuild`) as a recovery
  path, independent of incremental updates.

### 4.2 Ranking
- FR-6: The system shall score query-document relevance using BM25, computed from the inverted
  index's stored statistics (no re-scanning raw documents at query time).
- FR-7: BM25 parameters (k1, b) shall be configurable, with documented defaults.

### 4.3 Top-K retrieval
- FR-8: The system shall return the top K scoring documents for a query using a bounded
  min-heap of size K rather than sorting the full candidate set.
- FR-9: Ties in score shall be broken deterministically (by document_id ascending) so results
  are reproducible across runs.

### 4.4 Autocomplete
- FR-10: The system shall offer prefix completions for partial query terms via a trie built
  over the vocabulary, returned ranked by frequency.
- FR-11: The trie shall be kept in sync with incremental index updates (new/removed terms).

### 4.5 Fuzzy / typo-tolerant search
- FR-12: When a query term has few or no exact/prefix matches in the vocabulary, the system
  shall fall back to Levenshtein edit-distance matching against candidate vocabulary terms,
  bounded by an edit-distance threshold, to find likely intended terms.
- FR-13: Fuzzy matching shall not run unconditionally on every query term (see
  docs/algorithms.md for the triggering policy) in order to bound latency.

### 4.6 Incremental updates
- FR-14: Creating a document shall update postings, vocabulary/doc-frequency, document-length
  stats, and the autocomplete trie without touching unrelated documents' postings.
- FR-15: Updating a document shall be equivalent to a delete of the old content followed by an
  insert of the new content, scoped to that document only.
- FR-16: Deleting a document shall remove its postings entries and decrement affected
  document-frequency / length-aggregate statistics.

### 4.7 API & frontend
- FR-17: The system shall expose the endpoints documented in docs/api-design.md, including
  search, suggest, document CRUD, index rebuild, stats, and health.
- FR-18: The frontend Search Workspace shall debounce user input, cancel stale in-flight
  requests (via RxJS `switchMap`), and render ranked, highlighted results with filters.
- FR-19: The frontend Document Explorer shall support create/read/update/delete of documents
  and reflect incremental index updates.
- FR-20: The frontend Benchmark Lab shall visualize custom-engine vs brute-force vs SQLite FTS5
  comparisons as charts.

## 5. Non-functional requirements

- NFR-1 (Latency): For a corpus of up to 50,000 documents, median query latency (tokenize +
  retrieve + rank + Top-K) should be under 50ms, p95 under 150ms, on commodity hardware,
  excluding network/frontend overhead. These are target budgets to validate in Phase 8, not
  guarantees.
- NFR-2 (Incremental update cost): A single document insert/update/delete should complete in
  time roughly proportional to that document's token count, not the corpus size — verified
  empirically in the benchmark suite.
- NFR-3 (Reproducibility): All benchmarks must be re-runnable from a documented script against
  a versioned/generated sample corpus, with results written to a structured output (CSV/JSON)
  so numbers are not hand-waved.
- NFR-4 (Testability): All algorithm modules (indexing, ranking, topk, trie, fuzzy) must be
  unit-testable in isolation, without a running Flask server or HTTP layer.
- NFR-5 (Code organization): Algorithm logic must not live inside Flask route handlers; routes
  only perform request validation, call into the search-engine orchestration layer, and format
  responses.
- NFR-6 (Durability): All index and document state must be persisted to SQLite such that a
  process restart does not lose data (modulo an explicit rebuild path for the in-memory index
  structures that are not natively relational, e.g., the trie).

## 6. Success criteria for Phase 1–2

- Repository scaffolding exists and is committed.
- All documents listed above exist with concrete, technically defensible content (not
  placeholders).
- Backend skeleton boots and serves `/api/health`.
- Database schema is defined as runnable SQL.
- Algorithm module skeletons have concrete, internally consistent class/function signatures
  with docstrings and complexity notes, ready for Phase 3+ implementation.
