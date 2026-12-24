"""
Benchmark runner: custom engine vs. brute-force vs. SQLite FTS5, per
docs/benchmark-plan.md. Writes timestamped JSON + CSV results to
``app/benchmark/results/``.

Run: ``python -m app.benchmark.run_benchmarks`` from ``backend/``.

Scope note (time-boxed Phase 8): corpus sizes are smaller than the full
docs/benchmark-plan.md plan (100/500 here vs. up to 50,000), and this
covers index-construction + query-latency timing only -- Top-K isolation
timing, memory profiling, and the Precision@K/NDCG@K ranking-quality
evaluation (which needs a hand-labelled relevance set) are not
implemented here and are left as documented follow-up work.
"""
from __future__ import annotations

import csv
import json
import os
import sqlite3
import statistics
import time
from datetime import datetime, timezone

from app.benchmark.brute_force import BruteForceEngine
from app.benchmark.fts5_engine import FTS5Engine
from app.benchmark.generate_corpus import generate_corpus
from app.search.engine import SearchEngine
from app.search.indexing.inverted_index import InvertedIndex
from app.search.ranking.bm25 import BM25Scorer
from app.search.trie.autocomplete_trie import AutocompleteTrie

_SCHEMA_PATH = os.path.join(os.path.dirname(__file__), "..", "db", "schema.sql")
_QUERIES_PATH = os.path.join(os.path.dirname(__file__), "queries.json")
_RESULTS_DIR = os.path.join(os.path.dirname(__file__), "results")

CORPUS_SIZES = (100, 500)
REPEATS_PER_QUERY = 7


def _build_db(size: int) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    with open(_SCHEMA_PATH, encoding="utf-8") as f:
        conn.executescript(f.read())

    category_ids: dict[str, int] = {}
    for title, body, category in generate_corpus(size):
        if category not in category_ids:
            cur = conn.execute("INSERT INTO categories (name) VALUES (?)", (category,))
            category_ids[category] = cur.lastrowid
        conn.execute(
            "INSERT INTO documents (title, body, category_id) VALUES (?, ?, ?)",
            (title, body, category_ids[category]),
        )
    conn.commit()
    return conn


def _timed_queries(fn, queries: list[str], repeats: int) -> dict:
    latencies_ms: list[float] = []
    for query in queries:
        for _ in range(repeats):
            start = time.perf_counter()
            fn(query)
            latencies_ms.append((time.perf_counter() - start) * 1000)
    latencies_ms.sort()
    return {
        "median_ms": statistics.median(latencies_ms),
        "p95_ms": latencies_ms[int(len(latencies_ms) * 0.95) - 1],
        "min_ms": latencies_ms[0],
        "max_ms": latencies_ms[-1],
        "samples": len(latencies_ms),
    }


def run() -> list[dict]:
    with open(_QUERIES_PATH, encoding="utf-8") as f:
        query_set = [q["query"] for q in json.load(f)]

    all_results: list[dict] = []

    for size in CORPUS_SIZES:
        conn = _build_db(size)

        # --- custom engine ---
        index = InvertedIndex(conn)
        start = time.perf_counter()
        index.rebuild_from_db()
        custom_build_ms = (time.perf_counter() - start) * 1000
        trie = AutocompleteTrie()
        for term, df in index.vocabulary():
            trie.insert(term, df)
        bm25 = BM25Scorer(index)
        engine = SearchEngine(conn, index, trie, bm25)
        custom_latency = _timed_queries(
            lambda q: engine.search(q, k=10), query_set, REPEATS_PER_QUERY
        )

        # --- brute force ---
        documents = conn.execute("SELECT doc_id, body FROM documents").fetchall()
        brute = BruteForceEngine(documents)
        brute_latency = _timed_queries(
            lambda q: brute.search(q, k=10), query_set, REPEATS_PER_QUERY
        )

        # --- SQLite FTS5 ---
        fts5 = FTS5Engine(conn)
        start = time.perf_counter()
        fts5.rebuild()
        fts5_build_ms = (time.perf_counter() - start) * 1000
        fts5_latency = _timed_queries(
            lambda q: fts5.search(q, k=10), query_set, REPEATS_PER_QUERY
        )

        all_results.append(
            {
                "corpus_size": size,
                "custom_engine": {"index_build_ms": custom_build_ms, **custom_latency},
                "brute_force": {"index_build_ms": None, **brute_latency},
                "sqlite_fts5": {"index_build_ms": fts5_build_ms, **fts5_latency},
            }
        )
        conn.close()

    return all_results


def _write_results(results: list[dict]) -> tuple[str, str]:
    os.makedirs(_RESULTS_DIR, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    json_path = os.path.join(_RESULTS_DIR, f"benchmark_{timestamp}.json")
    csv_path = os.path.join(_RESULTS_DIR, f"benchmark_{timestamp}.csv")

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(
            ["corpus_size", "engine", "index_build_ms", "median_ms", "p95_ms", "min_ms", "max_ms", "samples"]
        )
        for row in results:
            for engine_name in ("custom_engine", "brute_force", "sqlite_fts5"):
                m = row[engine_name]
                writer.writerow(
                    [
                        row["corpus_size"],
                        engine_name,
                        m["index_build_ms"],
                        m["median_ms"],
                        m["p95_ms"],
                        m["min_ms"],
                        m["max_ms"],
                        m["samples"],
                    ]
                )
    return json_path, csv_path


if __name__ == "__main__":
    results = run()
    json_path, csv_path = _write_results(results)
    print(json.dumps(results, indent=2))
    print(f"\nWritten to {json_path}\nWritten to {csv_path}")
