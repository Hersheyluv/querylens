"""
SQLite connection management.

A single long-lived connection per Flask app instance (not per-request):
the `InvertedIndex`/`AutocompleteTrie` pair built at app-factory time hold
a reference to it, and for ``:memory:`` databases (used by the test suite)
a fresh connection *is* the database -- a new connection per request would
each see an empty, freshly-created schema. ``check_same_thread=False``
lets Flask's (potentially multi-threaded) dev server share it safely for
this project's purposes (SQLite serializes writers internally).
"""
from __future__ import annotations

import os
import sqlite3

_SCHEMA_PATH = os.path.join(os.path.dirname(__file__), "schema.sql")


def connect(database_path: str) -> sqlite3.Connection:
    """Open a SQLite connection at ``database_path`` and ensure the
    QueryLens schema exists on it (``CREATE TABLE IF NOT EXISTS``, so this
    is safe to call against an already-populated database too).
    """
    conn = sqlite3.connect(database_path, check_same_thread=False)
    conn.execute("PRAGMA foreign_keys = ON")
    with open(_SCHEMA_PATH, encoding="utf-8") as f:
        conn.executescript(f.read())
    return conn


def get_or_create_category_id(conn: sqlite3.Connection, category_name: str | None) -> int | None:
    """Resolve ``category_name`` to its ``category_id``, creating the row
    if this is a never-seen category. Returns ``None`` if ``category_name``
    is falsy (documents may have no category).
    """
    if not category_name:
        return None
    row = conn.execute(
        "SELECT category_id FROM categories WHERE name = ?", (category_name,)
    ).fetchone()
    if row is not None:
        return row[0]
    cur = conn.execute("INSERT INTO categories (name) VALUES (?)", (category_name,))
    return cur.lastrowid


def category_name(conn: sqlite3.Connection, category_id: int | None) -> str | None:
    """Resolve ``category_id`` back to its name (``None`` if ``category_id``
    is ``None`` or no longer exists)."""
    if category_id is None:
        return None
    row = conn.execute(
        "SELECT name FROM categories WHERE category_id = ?", (category_id,)
    ).fetchone()
    return row[0] if row else None
