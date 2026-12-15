# QueryLens — Data Model

Full SQL in [`backend/app/db/schema.sql`](../backend/app/db/schema.sql).

## Entity-relationship diagram

```mermaid
erDiagram
    DOCUMENTS ||--o{ POSTINGS : "appears in"
    DOCUMENTS ||--|| DOC_STATS : "has length stats"
    DOCUMENTS }o--|| CATEGORIES : "belongs to"
    TERMS ||--o{ POSTINGS : "occurs as"

    DOCUMENTS {
        int doc_id PK
        text title
        text body
        int category_id FK
        text created_at
        text updated_at
    }

    CATEGORIES {
        int category_id PK
        text name
    }

    TERMS {
        int term_id PK
        text term
        int document_frequency
    }

    POSTINGS {
        int term_id FK
        int doc_id FK
        int term_frequency
        text positions
    }

    DOC_STATS {
        int doc_id PK
        int token_count
    }

    CORPUS_STATS {
        int id PK
        int document_count
        int total_token_count
    }
```

`postings` has a composite primary key `(term_id, doc_id)` -- this is the inverted index: a
postings list for a term is simply `SELECT * FROM postings WHERE term_id = ?`, served by the
`idx_postings_term` index. `CORPUS_STATS` is a singleton row (not shown with a relationship arrow
since nothing references it by FK) caching aggregates needed for BM25's `avgdl`.

## Design notes

- **Why `document_frequency` is denormalized onto `terms` instead of computed via `COUNT(DISTINCT
  doc_id)` on `postings`:** BM25's IDF term is needed for every query term on every search
  request; recomputing it with a `COUNT` query per term per request would add avoidable query
  latency. It is instead maintained incrementally by the Incremental Indexer whenever a posting
  is added/removed (see docs/algorithms.md).
- **Why `corpus_stats` is a singleton row instead of `AVG(token_count)` over `doc_stats`:** same
  reasoning -- `avgdl` is read on every single scored document in every query; an O(1) read of a
  cached aggregate, updated incrementally on document create/update/delete, avoids an O(corpus
  size) aggregate scan per search request.
- **Why `positions` is a nullable JSON-encoded TEXT column rather than a separate table:** base
  BM25 ranking never needs token positions, only counts -- a separate `postings_positions` table
  joined on every query would add cost for a feature (phrase queries / precise highlighting)
  that is optional and used only when generating result snippets, not during scoring. Storing it
  inline (nullable) keeps the hot-path postings row narrow while still allowing position data to
  be populated incrementally alongside term_frequency.
- **`documents_fts` (FTS5 virtual table)** mirrors `documents` purely so the benchmark suite can
  run equivalent queries against SQLite's native FTS5 ranking (`bm25()` SQL function) as a
  baseline comparison -- the custom engine's search path never queries this table at serve time.
- **Cascading deletes:** `postings`, `doc_stats` both declare `ON DELETE CASCADE` against
  `documents.doc_id`, so a raw `DELETE FROM documents WHERE doc_id = ?` is consistent at the DB
  level even though the Incremental Indexer additionally does explicit, ordered
  vocabulary/trie maintenance in application code (the DB-level cascade is a safety net, not the
  primary update path, since vocabulary `document_frequency` decrements and trie removal cannot
  be expressed as a SQL cascade).
