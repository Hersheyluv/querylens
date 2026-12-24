# QueryLens — Roadmap

Phase-by-phase plan. Phases 1-2 are complete (this commit); Phases 3+ are future work.

- [x] **Phase 1 — Requirements, scope, and repository setup.** Scope document, non-goals,
  functional/non-functional requirements, folder structure, backend app factory with
  `/api/health`, Dockerfile, root README, `.gitignore`.
- [x] **Phase 2 — Architecture, algorithm design, and data modeling.** Layered architecture
  (Mermaid diagram), algorithm design docs (inverted index, BM25, heap Top-K, trie, Levenshtein
  fuzzy matching, incremental indexing) with complexity analysis, SQLite schema + ER diagram,
  concrete Python skeletons (signatures + docstrings + TODOs) for every algorithm module, API
  design doc, benchmark plan, this roadmap.
- [ ] **Phase 3 — Core indexing + ranking implementation.** Implement tokenization,
  `InvertedIndex` (full CRUD against SQLite, term_id caching), `BM25Scorer`. Unit tests with a
  small fixed in-memory corpus asserting exact expected scores/rankings.
- [ ] **Phase 4 — Top-K, autocomplete, fuzzy matching.** Implement `HeapTopK` (with tie-break
  tests), `AutocompleteTrie` (insert/delete/suggest), banded `levenshtein_distance` +
  `find_fuzzy_matches` + the fuzzy-triggering policy. Unit tests including adversarial cases
  (empty prefix, no matches, ties).
- [x] **Phase 5 — Incremental indexing.** Implement `IncrementalIndexer`
  (on_document_created/updated/deleted), wire to trie sync, implement
  `InvertedIndex.rebuild_from_db()`. Tests verifying index state after a sequence of
  create/update/delete operations matches a from-scratch rebuild (consistency test).
- [x] **Phase 6 — Flask API wiring.** Introduce the `SearchEngine` orchestration facade
  (`app/search/engine.py`) tying tokenizer -> inverted index -> fuzzy fallback -> BM25 -> heap
  Top-K -> snippet highlighting together; wire all routes in `app/api/routes.py` to real logic
  instead of stubs. Integration tests via Flask `test_client()`.
- [x] **Phase 7 — Angular frontend build-out (functional; Analytics/Benchmark
  screens remain Phase 2 skeletons).** Implement Search Workspace (debounced/cancelled
  RxJS search, autocomplete dropdown, highlighted ranked results, filters), Document Explorer
  (CRUD forms/tables), Search Analytics (stats dashboard). HTTP service layer
  (`SearchApiService`, `DocumentsApiService`) wrapping the backend API.
- [ ] **Phase 8 — Benchmarking suite.** Implement `app/benchmark/` per docs/benchmark-plan.md:
  corpus generator, brute-force + FTS5 comparison engines, latency/throughput harness,
  Precision@K/NDCG@K evaluation against a hand-labelled relevance set, results written to
  CSV/JSON. Benchmark Lab frontend renders charts from results.
- [ ] **Phase 9 — Docs, polish, deployment.** Record a demo (GIF/video) for the README, Docker
  Compose wiring frontend+backend for one-command local run, finalize documentation with actual
  measured benchmark numbers (replacing the methodology-only Phase 2 version of
  docs/benchmark-plan.md with real results), basic CI (lint + pytest) via GitHub Actions.
- [ ] **Phase 10+ (stretch, optional)** — phrase queries using stored token positions, simple
  query-result caching, optional semantic/embedding search as an explicitly separate, clearly
  labelled alternative ranking mode (kept distinct from the classical IR core per the Phase 1
  non-goals).
