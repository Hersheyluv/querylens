"""
Flask route handlers (API layer).

IMPORTANT: handlers in this module must stay "thin". They are responsible
for:
  1. Parsing & validating HTTP request parameters.
  2. Calling into the search-engine orchestration layer
     (``app.search.engine.SearchEngine``) or the DB access layer
     (``app.db``) for document CRUD.
  3. Serializing results back into JSON responses with correct status codes.

They must NOT contain algorithm logic (tokenization, BM25 math, heap
mechanics, trie traversal, edit-distance computation). That isolation is a
deliberate architectural decision -- see docs/architecture.md section
"Why algorithms are isolated from route handlers" -- so that:
  - Algorithms are unit-testable without spinning up Flask / HTTP.
  - The same algorithm code is reusable from the benchmarking suite
    (app/benchmark) without duplicating logic or going through HTTP.

Full endpoint contracts (request/response schemas, status codes) are
documented in docs/api-design.md.
"""
from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from app import db as db_module

api_bp = Blueprint("api", __name__)


def _ql():
    """The current app's QueryLens extension bundle (db/index/trie/engine)."""
    return current_app.extensions["querylens"]


@api_bp.get("/health")
def health():
    """Liveness/readiness probe.

    Returns:
        200 JSON ``{"status": "ok"}`` -- always succeeds if the process is up.
        This endpoint intentionally does not touch the database so it can be
        used as a pure process-liveness check by orchestrators (Docker, etc).
    """
    return jsonify({"status": "ok"}), 200


@api_bp.get("/search")
def search():
    """Search the corpus for a free-text query.

    Query params:
        q (str, required): the search query text.
        k (int, optional, default 10): number of results to return (Top-K).
        fuzzy (bool, optional, default true): whether fuzzy fallback may
            trigger for low-recall terms (see docs/algorithms.md).
        category (str, optional): filter results to this category.

    Response 200: see docs/api-design.md "GET /api/search".
    Response 400: missing/invalid `q` or out-of-range `k`.
    """
    query_text = request.args.get("q", "", type=str)
    if not query_text.strip():
        return jsonify({"error": "query parameter 'q' is required"}), 400

    k_raw = request.args.get("k", "10", type=str)
    try:
        k = int(k_raw)
    except (TypeError, ValueError):
        return jsonify({"error": "query parameter 'k' must be an integer"}), 400
    if not 1 <= k <= 100:
        return jsonify({"error": "query parameter 'k' must be between 1 and 100"}), 400

    fuzzy_raw = request.args.get("fuzzy", "true", type=str).lower()
    fuzzy = fuzzy_raw not in ("false", "0", "no")
    category = request.args.get("category", None, type=str) or None

    engine = _ql()["search_engine"]
    result = engine.search(query_text, k=k, fuzzy=fuzzy, category=category)
    return jsonify(result), 200


@api_bp.get("/suggest")
def suggest():
    """Autocomplete suggestions for a partial query term (trie prefix lookup).

    Query params:
        prefix (str, required)
        limit (int, optional, default 10)

    Response 200: {"prefix": str, "suggestions": [str, ...]}
    Response 400: missing `prefix`.
    """
    prefix = request.args.get("prefix", "", type=str)
    if not prefix:
        return jsonify({"error": "query parameter 'prefix' is required"}), 400

    limit_raw = request.args.get("limit", "10", type=str)
    try:
        limit = int(limit_raw)
    except (TypeError, ValueError):
        return jsonify({"error": "query parameter 'limit' must be an integer"}), 400
    if limit < 1:
        return jsonify({"error": "query parameter 'limit' must be positive"}), 400

    engine = _ql()["search_engine"]
    suggestions = engine.suggest(prefix, limit=limit)
    return jsonify({"prefix": prefix, "suggestions": suggestions}), 200


@api_bp.get("/documents")
def list_documents():
    """List documents (paginated).

    Query params: page (int, default 1), page_size (int, default 20, max 100),
        category (str, optional filter)
    Response 200: {"documents": [...], "page": int, "page_size": int, "total": int}
    """
    conn = _ql()["db"]

    try:
        page = int(request.args.get("page", "1"))
        page_size = int(request.args.get("page_size", "20"))
    except (TypeError, ValueError):
        return jsonify({"error": "'page' and 'page_size' must be integers"}), 400
    if page < 1 or page_size < 1:
        return jsonify({"error": "'page' and 'page_size' must be positive"}), 400
    page_size = min(page_size, 100)

    category = request.args.get("category", None, type=str) or None

    where_clause = ""
    params: list = []
    if category:
        where_clause = "WHERE categories.name = ?"
        params.append(category)

    total = conn.execute(
        f"SELECT COUNT(*) FROM documents LEFT JOIN categories "
        f"ON documents.category_id = categories.category_id {where_clause}",
        params,
    ).fetchone()[0]

    offset = (page - 1) * page_size
    rows = conn.execute(
        f"SELECT documents.doc_id, documents.title, categories.name, documents.created_at "
        f"FROM documents LEFT JOIN categories "
        f"ON documents.category_id = categories.category_id {where_clause} "
        f"ORDER BY documents.doc_id LIMIT ? OFFSET ?",
        params + [page_size, offset],
    ).fetchall()

    documents = [
        {"doc_id": doc_id, "title": title, "category": cat_name, "created_at": created_at}
        for doc_id, title, cat_name, created_at in rows
    ]
    return jsonify({"documents": documents, "page": page, "page_size": page_size, "total": total}), 200


@api_bp.post("/documents")
def create_document():
    """Create a new document and incrementally index it.

    Request JSON: {"title": str, "body": str, "category": str (optional)}
    Response 201: {"doc_id": int}
    Response 400: validation error (missing title/body).
    """
    payload = request.get_json(silent=True) or {}
    title, body = payload.get("title"), payload.get("body")
    if not title or not body:
        return jsonify({"error": "'title' and 'body' are required"}), 400

    conn = _ql()["db"]
    category_id = db_module.get_or_create_category_id(conn, payload.get("category"))

    with conn:
        cur = conn.execute(
            "INSERT INTO documents (title, body, category_id) VALUES (?, ?, ?)",
            (title, body, category_id),
        )
        doc_id = cur.lastrowid

    _ql()["incremental_indexer"].on_document_created(doc_id, body)
    return jsonify({"doc_id": doc_id}), 201


@api_bp.put("/documents/<int:doc_id>")
def update_document(doc_id: int):
    """Update a document's content and incrementally re-index it.

    Request JSON: {"title": str, "body": str, "category": str (optional)}
    Response 200: {"doc_id": int}
    Response 404: document not found.
    Response 400: missing title/body.
    """
    payload = request.get_json(silent=True) or {}
    title, body = payload.get("title"), payload.get("body")
    if not title or not body:
        return jsonify({"error": "'title' and 'body' are required"}), 400

    conn = _ql()["db"]
    existing = conn.execute(
        "SELECT body FROM documents WHERE doc_id = ?", (doc_id,)
    ).fetchone()
    if existing is None:
        return jsonify({"error": "document not found"}), 404
    old_body = existing[0]

    category_id = db_module.get_or_create_category_id(conn, payload.get("category"))
    with conn:
        conn.execute(
            "UPDATE documents SET title = ?, body = ?, category_id = ?, "
            "updated_at = datetime('now') WHERE doc_id = ?",
            (title, body, category_id, doc_id),
        )

    _ql()["incremental_indexer"].on_document_updated(doc_id, old_body, body)
    return jsonify({"doc_id": doc_id}), 200


@api_bp.delete("/documents/<int:doc_id>")
def delete_document(doc_id: int):
    """Delete a document and incrementally remove it from the index.

    Response 204: deleted.
    Response 404: not found.
    """
    conn = _ql()["db"]
    existing = conn.execute(
        "SELECT body FROM documents WHERE doc_id = ?", (doc_id,)
    ).fetchone()
    if existing is None:
        return jsonify({"error": "document not found"}), 404
    body = existing[0]

    # De-index *before* deleting the `documents` row: the schema's
    # ON DELETE CASCADE wipes doc_stats/postings for this doc_id as soon as
    # the parent row is gone, which would make IncrementalIndexer's
    # document_frequency bookkeeping (and the trie sync depending on it)
    # a no-op if run afterwards.
    _ql()["incremental_indexer"].on_document_deleted(doc_id, body)
    with conn:
        conn.execute("DELETE FROM documents WHERE doc_id = ?", (doc_id,))

    return "", 204


@api_bp.post("/index/rebuild")
def rebuild_index():
    """Full index rebuild from the documents table (recovery path).

    Response 200: {"documents_indexed": int, "took_ms": float}
    """
    result = _ql()["search_engine"].rebuild_index()
    return jsonify(result), 200


@api_bp.get("/stats")
def stats():
    """Index & corpus statistics for the Search Analytics UI.

    Response 200:
        {
          "document_count": int,
          "vocabulary_size": int,
          "avg_document_length": float,
          "index_size_bytes": int
        }
    """
    return jsonify(_ql()["search_engine"].stats()), 200
