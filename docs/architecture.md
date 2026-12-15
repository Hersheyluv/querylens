# QueryLens — Architecture

## 1. Layered architecture

QueryLens is organized into four strict layers. Each layer only calls downward, never upward,
and the Flask layer never contains algorithm logic.

```mermaid
flowchart TB
    subgraph Client["Frontend (Angular + RxJS)"]
        UI1["Search Workspace"]
        UI2["Document Explorer"]
        UI3["Search Analytics"]
        UI4["Benchmark Lab"]
    end

    subgraph API["API Layer (Flask routes - app/api)"]
        R1["/api/search"]
        R2["/api/suggest"]
        R3["/api/documents (CRUD)"]
        R4["/api/index/rebuild"]
        R5["/api/stats"]
        R6["/api/health"]
    end

    subgraph Engine["Search Engine Orchestration (app/search/engine.py)"]
        ORCH["SearchEngine facade:\ntokenize -> lookup -> score -> topk -> fuzzy fallback"]
    end

    subgraph Algo["Algorithm Modules (app/search/*)"]
        A1["Inverted Index\n(indexing/)"]
        A2["BM25 Ranking\n(ranking/)"]
        A3["Heap Top-K\n(topk/)"]
        A4["Autocomplete Trie\n(trie/)"]
        A5["Levenshtein Fuzzy\n(fuzzy/)"]
        A6["Incremental Indexer\n(indexing/incremental.py)"]
    end

    subgraph Storage["Persistence (SQLite - app/db)"]
        DB1[("documents")]
        DB2[("terms / vocabulary")]
        DB3[("postings")]
        DB4[("doc_stats")]
        DB5[("FTS5 shadow table\n(baseline for benchmarking)")]
    end

    UI1 -->|HTTP GET /api/search, /api/suggest| R1
    UI1 --> R2
    UI2 -->|HTTP CRUD| R3
    UI3 --> R5
    UI4 --> R4

    R1 --> ORCH
    R2 --> ORCH
    R3 --> ORCH
    R4 --> ORCH
    R5 --> ORCH

    ORCH --> A1
    ORCH --> A2
    ORCH --> A3
    ORCH --> A4
    ORCH --> A5
    ORCH --> A6

    A1 --> DB1
    A1 --> DB2
    A1 --> DB3
    A2 --> DB4
    A6 --> DB1
    A6 --> DB2
    A6 --> DB3
    A6 --> DB4
    ORCH -.benchmark comparison.-> DB5
```

## 2. Why algorithms are isolated from Flask route handlers

Route handlers in `backend/app/api/routes.py` only parse/validate HTTP input and format
responses; every piece of actual retrieval/ranking logic lives under `backend/app/search/`.
This separation is deliberate, for three concrete reasons:

1. **Testability.** Unit tests for BM25 math, heap Top-K correctness, trie prefix traversal, and
   Levenshtein distance must not require spinning up a Flask test client or an HTTP round trip.
   `backend/tests/` can import `app.search.ranking.bm25.BM25Scorer` directly and assert exact
   numeric outputs. Coupling algorithm code to `request`/`jsonify` objects would make this
   impossible without heavy mocking.
2. **Reuse in benchmarking.** `backend/app/benchmark/` needs to call the exact same inverted
   index, BM25 scorer, and Top-K heap used in production, in a tight loop, across thousands of
   synthetic queries, with no HTTP/WSGI overhead polluting the latency measurements. If the
   logic lived inside route handlers, benchmarking would have to either go through
   `test_client()` (adding Flask dispatch overhead to every measurement) or duplicate the logic
   (introducing drift between what's measured and what's actually served).
3. **Single responsibility / swappability.** The API layer is a thin adapter. If QueryLens were
   ever exposed over gRPC or a CLI instead of Flask, only `app/api/` would change. The
   `SearchEngine` orchestration facade (`app/search/engine.py`, introduced in Phase 6) is the one
   seam both the API layer and the benchmark suite call through.

## 3. End-to-end data flow for a search request

1. **Angular Search Workspace** debounces keystrokes (RxJS `debounceTime` + `distinctUntilChanged`)
   and issues `GET /api/search?q=...&k=10` ; `switchMap` cancels any still-pending previous
   request when a new one is issued.
2. **Flask route (`/api/search`)** validates `q` is non-empty and `k` is a positive int, then
   calls `SearchEngine.search(query_text, k, fuzzy_enabled)`.
3. **SearchEngine orchestration**:
   a. Tokenizes the query the same way documents were tokenized at index time.
   b. For each query term, looks up its postings list in the **Inverted Index**.
   c. If a term has very few postings (or none), and fuzzy is enabled, triggers **Levenshtein
      fuzzy matching** against the vocabulary to find close alternative terms, and merges their
      postings in (see docs/algorithms.md for the exact trigger condition).
   d. Scores every candidate document that appears in at least one postings list using **BM25**,
      pulling term frequency from the postings list and document length / avg length from
      `doc_stats`.
   e. Pushes (score, doc_id) pairs through a **bounded min-heap of size K** to get the Top-K
      without sorting the full candidate set.
   f. Fetches title/body snippets for the winning doc_ids from SQLite `documents`, generates
      highlighted snippets.
4. **Flask route** serializes the ranked list, scores, and timing metadata into JSON.
5. **Angular** renders ranked, highlighted results with filters, keyed by doc_id so stale
   responses (cancelled by `switchMap`) never render.

Autocomplete (`/api/suggest`) is a parallel, independent path: it goes straight from the route to
the **Autocomplete Trie** (a prefix lookup), bypassing BM25/Top-K entirely, since it suggests
*terms*, not ranked *documents*.

Document CRUD (`/api/documents`) writes go: route -> `app/db` (SQLite write) -> **Incremental
Indexer**, which updates postings/vocabulary/doc_stats/trie for just the affected document,
without touching the rest of the index (see docs/algorithms.md, "Incremental indexing").
