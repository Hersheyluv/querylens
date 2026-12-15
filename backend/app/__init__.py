"""
QueryLens Flask application factory.

This module wires together the Flask app, CORS, and the API blueprint(s). It
deliberately contains no search/ranking/indexing logic itself: that logic
lives in ``app.search.*`` and is only *orchestrated* here and in
``app.api.routes`` so it can be unit-tested and reused (e.g. by the
benchmarking scripts in ``app.benchmark``) without going through HTTP.
"""
from __future__ import annotations

import os

from flask import Flask
from flask_cors import CORS


def create_app(config: dict | None = None) -> Flask:
    """Application factory.

    Args:
        config: optional dict of config overrides (useful for tests, e.g.
            ``{"DATABASE_PATH": ":memory:"}``).

    Returns:
        A configured Flask app instance with the API blueprint registered.
    """
    app = Flask(__name__)

    app.config.setdefault(
        "DATABASE_PATH",
        os.environ.get(
            "QUERYLENS_DB_PATH",
            os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "querylens.sqlite"),
        ),
    )
    app.config.setdefault("FUZZY_MAX_EDIT_DISTANCE", 2)
    app.config.setdefault("BM25_K1", 1.5)
    app.config.setdefault("BM25_B", 0.75)

    if config:
        app.config.update(config)

    CORS(app)

    from app.api.routes import api_bp

    app.register_blueprint(api_bp, url_prefix="/api")

    return app
