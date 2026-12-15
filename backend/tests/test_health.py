from app import create_app


def test_health_endpoint():
    app = create_app({"DATABASE_PATH": ":memory:"})
    client = app.test_client()
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.get_json() == {"status": "ok"}


def test_search_requires_query_param():
    app = create_app({"DATABASE_PATH": ":memory:"})
    client = app.test_client()
    resp = client.get("/api/search")
    assert resp.status_code == 400
