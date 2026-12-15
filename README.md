# QueryLens

QueryLens is a custom information-retrieval and relevance-ranking engine built **from scratch**
in Python — no Elasticsearch, OpenSearch, or Meilisearch. It indexes a document corpus and
serves ranked, typo-tolerant, autocomplete-assisted search results through a Flask API and an
Angular + RxJS frontend, backed by SQLite for persistence.

## Problem statement

Most portfolio "search" projects wrap Elasticsearch or a vector DB and call it done — they
demonstrate integration skill, not understanding of how search actually works. QueryLens instead
implements the core IR algorithms by hand: inverted indexing, BM25 ranking, heap-based Top-K
selection, trie-based autocomplete, and Levenshtein-distance fuzzy matching — and benchmarks them
against both a naive brute-force scan and SQLite's built-in FTS5 extension, to produce real,
defensible performance numbers rather than a vague "it works" claim.

## Goals

- Implement a working search engine (indexing + ranking + retrieval) with no external search
  service dependency.
- Support incremental index updates (no full rebuild needed per document change).
- Provide autocomplete (trie) and fuzzy/typo-tolerant matching (Levenshtein).
- Provide reproducible, quantitative benchmarks (custom engine vs brute-force vs SQLite FTS5)
  and ranking-quality evaluation (Precision@K, NDCG@K).
- Ship a usable Angular frontend: search workspace, document explorer (CRUD), analytics, and a
  benchmark lab with charts.

## Non-goals

- No external/managed search engines (Elasticsearch, OpenSearch, Meilisearch, Algolia, etc).
- No distributed/sharded indexing — this is a single-node, in-process engine.
- No ML-based semantic/embedding search in the initial phases (may be a future extension).
- No user auth / multi-tenant document access control in the initial phases.

## Tech stack

- **Backend:** Python 3, Flask, SQLite
- **Frontend:** Angular, TypeScript, RxJS
- **Storage:** SQLite (persistent store + FTS5 baseline for comparison)

## Architecture

See [docs/architecture.md](docs/architecture.md) for the full layered Mermaid diagram and
end-to-end request data flow. In short:

```
Angular UI --> Flask API layer --> Search Engine orchestration --> Algorithm modules --> SQLite
```

Algorithm implementations (inverted index, BM25, Top-K heap, trie, fuzzy matching, incremental
indexing) live in `backend/app/search/*` and are deliberately isolated from Flask route handlers
in `backend/app/api/*` — for testability (unit-test algorithms without HTTP) and reuse (the same
code path is used by the benchmarking suite). See [docs/architecture.md](docs/architecture.md)
for the full rationale, [docs/algorithms.md](docs/algorithms.md) for per-algorithm complexity
analysis, and [docs/data-model.md](docs/data-model.md) for the SQLite schema.

## Documentation index

- [docs/requirements.md](docs/requirements.md) — scope, functional & non-functional requirements
- [docs/architecture.md](docs/architecture.md) — layered architecture, data flow
- [docs/algorithms.md](docs/algorithms.md) — algorithm design, data structures, complexity
- [docs/data-model.md](docs/data-model.md) — SQLite schema, ER diagram
- [docs/api-design.md](docs/api-design.md) — endpoint contracts
- [docs/benchmark-plan.md](docs/benchmark-plan.md) — benchmark methodology
- [docs/roadmap.md](docs/roadmap.md) — phase-by-phase plan

## Repository layout

```
backend/
  app/
    api/              # Flask route handlers (thin; no algorithm logic)
    search/
      indexing/        # inverted index
      ranking/         # BM25
      topk/            # heap-based Top-K retrieval
      trie/            # autocomplete trie
      fuzzy/           # Levenshtein fuzzy matching
    db/               # SQLite schema + data access
    benchmark/        # benchmarking utilities
  tests/
  requirements.txt
  Dockerfile
frontend/
  src/app/
    search/           # Search Workspace
    documents/        # Document Explorer
    analytics/        # Search Analytics
    benchmark/        # Benchmark Lab
data/                 # sample corpus (generated in later phases)
docs/                 # design & planning docs
```

## Quickstart (current phase)

Phase 1–2 deliver scope, architecture, schema, and backend skeletons (interfaces + docstrings,
TODOs for algorithm bodies). The app factory already boots with a health endpoint:

```bash
cd backend
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
export FLASK_APP=app:create_app
flask run
# curl http://127.0.0.1:5000/api/health
```

Frontend Angular workspace is scaffolded under `frontend/` (skeleton only; `npm install` once
Node tooling is added in a later phase).

## Project status

Phase 1 (requirements/scope/scaffolding) and Phase 2 (architecture/algorithm design/data
modeling) complete. See [docs/roadmap.md](docs/roadmap.md) for what's next (Phase 3+: actual
algorithm implementations, API wiring, frontend build-out, benchmarking suite).
