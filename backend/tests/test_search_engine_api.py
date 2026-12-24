"""
Phase 6 integration tests: the Flask API wired to real SearchEngine /
IncrementalIndexer logic, exercised via ``test_client()`` -- no stubs.
"""
from __future__ import annotations

import pytest

from app import create_app


@pytest.fixture
def client():
    app = create_app({"DATABASE_PATH": ":memory:"})
    return app.test_client()


def _create(client, title, body, category=None):
    payload = {"title": title, "body": body}
    if category:
        payload["category"] = category
    resp = client.post("/api/documents", json=payload)
    assert resp.status_code == 201
    return resp.get_json()["doc_id"]


def test_search_ranks_most_relevant_document_first(client):
    _create(
        client,
        "Building a Search Engine",
        "Core components of a search engine include tokenization, an inverted index, "
        "and a ranking function such as BM25.",
        category="engineering",
    )
    _create(
        client,
        "Gardening Tips",
        "Watering your garden early in the morning helps roses and tomatoes thrive.",
        category="lifestyle",
    )
    _create(
        client,
        "Ranking Functions Explained",
        "BM25 is a ranking function that scores documents for a given search query.",
        category="engineering",
    )

    resp = client.get("/api/search?q=search+engine+ranking&k=5")
    assert resp.status_code == 200
    body = resp.get_json()

    assert body["query"] == "search engine ranking"
    doc_ids = [r["doc_id"] for r in body["results"]]
    assert 2 not in doc_ids  # gardening doc must not match an IR query
    assert doc_ids[0] == 1  # the doc mentioning all 3 query terms ranks first
    assert body["results"][0]["score"] > body["results"][1]["score"]
    assert "<mark>search</mark>" in body["results"][0]["snippet"]
    assert body["total_candidates"] >= 1
    assert body["fuzzy_applied"] is False


def test_search_requires_query_param(client):
    resp = client.get("/api/search")
    assert resp.status_code == 400


def test_search_rejects_out_of_range_k(client):
    _create(client, "Doc", "alpha beta gamma")
    resp = client.get("/api/search?q=alpha&k=0")
    assert resp.status_code == 400
    resp = client.get("/api/search?q=alpha&k=101")
    assert resp.status_code == 400


def test_search_fuzzy_fallback_handles_typo(client):
    _create(client, "Doc", "the quick brown fox jumps over the lazy dog")
    resp = client.get("/api/search?q=jupms")  # typo for "jumps"
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["fuzzy_applied"] is True
    assert any(r["doc_id"] for r in body["results"])


def test_search_fuzzy_can_be_disabled(client):
    _create(client, "Doc", "the quick brown fox jumps over the lazy dog")
    resp = client.get("/api/search?q=jupms&fuzzy=false")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["fuzzy_applied"] is False
    assert body["results"] == []


def test_search_category_filter(client):
    _create(client, "Eng Doc", "search engine ranking", category="engineering")
    _create(client, "Life Doc", "search for happiness ranking high", category="lifestyle")

    resp = client.get("/api/search?q=search+ranking&category=engineering")
    assert resp.status_code == 200
    body = resp.get_json()
    doc_ids = [r["doc_id"] for r in body["results"]]
    assert doc_ids == [1]
    assert all(r["category"] == "engineering" for r in body["results"])


def test_suggest_returns_trie_matches(client):
    _create(client, "Doc", "ranking functions rank documents")
    resp = client.get("/api/suggest?prefix=rank")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["prefix"] == "rank"
    assert set(body["suggestions"]) == {"rank", "ranking"}


def test_suggest_requires_prefix(client):
    resp = client.get("/api/suggest")
    assert resp.status_code == 400


def test_document_crud_lifecycle(client):
    doc_id = _create(client, "Original Title", "original body text", category="engineering")

    resp = client.get("/api/documents")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["total"] == 1
    assert body["documents"][0]["doc_id"] == doc_id

    resp = client.put(
        f"/api/documents/{doc_id}",
        json={"title": "Updated Title", "body": "updated body text", "category": "engineering"},
    )
    assert resp.status_code == 200
    assert resp.get_json() == {"doc_id": doc_id}

    # Search must reflect the *new* body, not the old one.
    resp = client.get("/api/search?q=updated")
    assert resp.status_code == 200
    assert [r["doc_id"] for r in resp.get_json()["results"]] == [doc_id]
    resp = client.get("/api/search?q=original")
    assert resp.get_json()["results"] == []

    resp = client.delete(f"/api/documents/{doc_id}")
    assert resp.status_code == 204

    resp = client.get("/api/search?q=updated")
    assert resp.get_json()["results"] == []

    resp = client.get("/api/documents")
    assert resp.get_json()["total"] == 0


def test_update_missing_document_returns_404(client):
    resp = client.put("/api/documents/999", json={"title": "x", "body": "y"})
    assert resp.status_code == 404


def test_delete_missing_document_returns_404(client):
    resp = client.delete("/api/documents/999")
    assert resp.status_code == 404


def test_create_document_requires_title_and_body(client):
    resp = client.post("/api/documents", json={"title": "only title"})
    assert resp.status_code == 400


def test_stats_reflects_indexed_corpus(client):
    _create(client, "Doc 1", "alpha beta gamma")
    _create(client, "Doc 2", "beta delta")

    resp = client.get("/api/stats")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["document_count"] == 2
    assert body["vocabulary_size"] == 4  # alpha, beta, gamma, delta
    assert body["avg_document_length"] == pytest.approx(2.5)
    assert body["index_size_bytes"] > 0


def test_rebuild_index_reports_count_and_keeps_search_working(client):
    _create(client, "Doc 1", "alpha beta gamma")
    _create(client, "Doc 2", "beta delta")

    resp = client.post("/api/index/rebuild")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["documents_indexed"] == 2
    assert body["took_ms"] >= 0

    resp = client.get("/api/search?q=alpha")
    assert [r["doc_id"] for r in resp.get_json()["results"]] == [1]

    resp = client.get("/api/suggest?prefix=be")
    assert resp.get_json()["suggestions"] == ["beta"]
