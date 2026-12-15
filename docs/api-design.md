# QueryLens — API Design

Base path: `/api`. All responses are JSON. All error responses have the shape
`{"error": "<message>"}`.

## Pagination & validation strategy

- List endpoints (`GET /api/documents`) use simple offset pagination via `page` (1-indexed) and
  `page_size` query params, both optional with documented defaults, capped at a max `page_size`
  (100) to bound response size and query cost.
- All query/body parameters are validated in the route handler before the orchestration layer is
  called; invalid input returns `400` with a descriptive message and never reaches algorithm
  code. Numeric params (`k`, `page`, `page_size`, `limit`) are parsed with explicit type
  coercion and bounds-checked (`k >= 1`, etc.).
- Not-found resources (`GET/PUT/DELETE /api/documents/{id}` for a missing `id`) return `404`.
- Unexpected server-side failures return `500` with a generic message (no stack traces leaked).

---

## `GET /api/search`

Search the corpus for a free-text query; the primary endpoint for the Search Workspace.

**Query params**

| Name  | Type | Required | Default | Notes |
|-------|------|----------|---------|-------|
| `q`   | string | yes | - | Query text. `400` if blank. |
| `k`   | int | no | 10 | Top-K results to return. Must be 1-100. |
| `fuzzy` | bool | no | true | Whether fuzzy fallback may trigger (docs/algorithms.md section 5). |
| `category` | string | no | - | Optional filter by category name. |

**Response `200`**
```json
{
  "query": "serach engien",
  "results": [
    {
      "doc_id": 42,
      "score": 7.312,
      "title": "Building a Search Engine",
      "snippet": "...core components of a <mark>search</mark> <mark>engine</mark> include...",
      "category": "engineering"
    }
  ],
  "took_ms": 3.42,
  "total_candidates": 128,
  "fuzzy_applied": true
}
```

**Response `400`**: `{"error": "query parameter 'q' is required"}`

---

## `GET /api/suggest`

Autocomplete suggestions for a partial query term.

**Query params**

| Name | Type | Required | Default |
|------|------|----------|---------|
| `prefix` | string | yes | - |
| `limit` | int | no | 10 |

**Response `200`**
```json
{"prefix": "sea", "suggestions": ["search", "seasonal", "seal"]}
```

**Response `400`**: missing `prefix`.

---

## `GET /api/documents`

List documents, paginated.

**Query params:** `page` (default 1), `page_size` (default 20, max 100), `category` (optional
filter).

**Response `200`**
```json
{
  "documents": [
    {"doc_id": 1, "title": "...", "category": "engineering", "created_at": "2026-01-01T00:00:00Z"}
  ],
  "page": 1,
  "page_size": 20,
  "total": 134
}
```

## `POST /api/documents`

Create a document; triggers incremental indexing.

**Request body**
```json
{"title": "Building a Search Engine", "body": "Full document text...", "category": "engineering"}
```

**Response `201`**: `{"doc_id": 42}`
**Response `400`**: missing `title` or `body`.

## `PUT /api/documents/{id}`

Update a document's content; triggers incremental re-indexing (delete-old + insert-new, per
docs/algorithms.md section 6).

**Request body:** same shape as `POST`.
**Response `200`**: `{"doc_id": 42}`
**Response `404`**: document not found.
**Response `400`**: missing `title` or `body`.

## `DELETE /api/documents/{id}`

Delete a document; triggers incremental index removal.

**Response `204`**: no body.
**Response `404`**: document not found.

---

## `POST /api/index/rebuild`

Full index rebuild from the `documents` table (recovery path, docs/algorithms.md section 6).

**Response `200`**
```json
{"documents_indexed": 134, "took_ms": 812.4}
```

---

## `GET /api/stats`

Index & corpus statistics, consumed by the Search Analytics UI.

**Response `200`**
```json
{
  "document_count": 134,
  "vocabulary_size": 2876,
  "avg_document_length": 312.4,
  "index_size_bytes": 1048576
}
```

---

## `GET /api/health`

Liveness probe. No DB access.

**Response `200`**: `{"status": "ok"}`

---

## Status code summary

| Code | Meaning |
|------|---------|
| 200 | Success (read, or write that doesn't create a resource) |
| 201 | Resource created (`POST /api/documents`) |
| 204 | Success, no content (`DELETE`) |
| 400 | Validation error (missing/invalid params) |
| 404 | Resource not found |
| 500 | Unexpected server error |
