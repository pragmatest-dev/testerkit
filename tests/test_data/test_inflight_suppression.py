"""Read views suppress an in-flight run once it is materialized (no double rows),
and the two non-batch ingest paths commit a run atomically (invariant R1).

In-memory DuckDB (no daemon, no data dir): ``_ensure_schema`` + the overlay
tables + ``_create_views``; the overlay is filled from real accumulator
snapshots exactly as the daemon's overlay sync does.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pytest

from testerkit.data import _runs_duckdb_daemon as daemon
from testerkit.data._accumulator_pool import (
    INFLIGHT_MEASUREMENTS_SCHEMA,
    INFLIGHT_RUNS_SCHEMA,
    INFLIGHT_STEPS_SCHEMA,
)
from testerkit.data.backends.parquet import materialize_run_to_parquet
from tests.test_data.test_overlay_schema_consistency import _RUN_ID, _build_accumulator, _ts

_LIVE_RUN_ID = "99999999-9999-9999-9999-999999999999"
_MATERIALIZED_TABLES = (
    "runs_materialized",
    "steps_materialized",
    "vectors_materialized",
    "measurements_materialized",
)


def _fill_overlay(conn: duckdb.DuckDBPyConnection, *, run_id: str | None = None) -> None:
    """Insert the accumulator's in-flight rows (optionally re-keyed to ``run_id``)."""
    acc = _build_accumulator()
    for rows, schema, tbl in (
        ([acc.snapshot_run_row() or {}], INFLIGHT_RUNS_SCHEMA, "overlay.inflight_runs"),
        (acc.snapshot_step_rows(), INFLIGHT_STEPS_SCHEMA, "overlay.inflight_steps"),
        (
            acc.snapshot_measurement_rows(),
            INFLIGHT_MEASUREMENTS_SCHEMA,
            "overlay.inflight_measurements",
        ),
    ):
        if run_id is not None:
            rows = [{**r, "run_id": run_id} for r in rows]
        conn.from_arrow(pa.Table.from_pylist(rows, schema=schema)).insert_into(tbl)


@pytest.fixture
def parquet_path() -> Iterator[Path]:
    with tempfile.TemporaryDirectory() as td:
        path = materialize_run_to_parquet(
            _build_accumulator(), Path(td) / "results", outcome="failed", run_ended_at=_ts(7)
        )
        assert path is not None
        yield path


@pytest.fixture
def conn() -> Iterator[duckdb.DuckDBPyConnection]:
    c = duckdb.connect()
    daemon._ensure_schema(c)
    daemon._create_inflight_tables(c)
    daemon._create_views(c)
    yield c
    c.close()


def _counts(conn: duckdb.DuckDBPyConnection, view: str, run_id: str) -> tuple[int, int]:
    """(rows from materialized, rows from overlay) for ``run_id`` in ``view``."""
    rows = conn.execute(f"SELECT file_path FROM {view} WHERE run_id = ?", [run_id]).fetchall()
    return sum(1 for r in rows if r[0] is not None), sum(1 for r in rows if r[0] is None)


_VIEWS = ("runs", "steps", "vectors", "measurements", "measurement_facts")


def test_overlap_run_appears_once_from_materialized(
    conn: duckdb.DuckDBPyConnection, parquet_path: Path
) -> None:
    """Same run in overlay AND materialized: each view returns it from the parquet only;
    a different live run still comes from the overlay."""
    daemon._ingest_run_file_atomic(conn, parquet_path, os.stat(parquet_path))
    _fill_overlay(conn)  # same run id as the ingested one
    _fill_overlay(conn, run_id=_LIVE_RUN_ID)  # a distinct live run

    run_id = str(_RUN_ID)
    for view in _VIEWS:
        mat, live = _counts(conn, view, run_id)
        assert mat > 0, f"{view}: materialized run missing"
        assert live == 0, f"{view}: overlapping run duplicated from the overlay"
        mat_b, live_b = _counts(conn, view, _LIVE_RUN_ID)
        assert (mat_b, live_b) != (0, 0), f"{view}: live run hidden"
        assert mat_b == 0, f"{view}: live run attributed to materialized"


def test_no_gap_overlay_only_then_materialized(
    conn: duckdb.DuckDBPyConnection, parquet_path: Path
) -> None:
    """Visible from the overlay before ingest, from the parquet after (never absent)."""
    _fill_overlay(conn)
    run_id = str(_RUN_ID)
    for view in _VIEWS:
        mat, live = _counts(conn, view, run_id)
        assert (mat, live > 0) == (0, True), view
    daemon._ingest_run_file_atomic(conn, parquet_path, os.stat(parquet_path))
    conn.execute("DELETE FROM overlay.inflight_runs")
    conn.execute("DELETE FROM overlay.inflight_steps")
    conn.execute("DELETE FROM overlay.inflight_measurements")
    for view in _VIEWS:
        mat, live = _counts(conn, view, run_id)
        assert mat > 0 and live == 0, view


def _table_counts(conn: duckdb.DuckDBPyConnection) -> dict[str, int]:
    return {
        t: (conn.execute(f"SELECT count(*) FROM {t}").fetchone() or (0,))[0]
        for t in _MATERIALIZED_TABLES
    }


def test_ingest_run_file_atomic_commits_all_tables(
    conn: duckdb.DuckDBPyConnection, parquet_path: Path
) -> None:
    daemon._ingest_run_file_atomic(conn, parquet_path, os.stat(parquet_path))
    counts = _table_counts(conn)
    assert all(n > 0 for n in counts.values()), counts
    status = conn.execute(
        "SELECT status FROM _ingested WHERE path = ?", [str(parquet_path)]
    ).fetchone()
    assert status == ("ok",)


def test_ingest_run_file_atomic_failure_leaves_no_partial_rows(
    conn: duckdb.DuckDBPyConnection, parquet_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failure after runs/steps/measurements were inserted rolls the whole run back."""

    def boom(*_a: Any, **_k: Any) -> None:
        raise RuntimeError("instrument insert failed")

    monkeypatch.setattr(daemon, "_bulk_insert_instrument_rows", boom)
    daemon._ingest_run_file_atomic(conn, parquet_path, os.stat(parquet_path))
    assert _table_counts(conn) == dict.fromkeys(_MATERIALIZED_TABLES, 0)
    status = conn.execute(
        "SELECT status FROM _ingested WHERE path = ?", [str(parquet_path)]
    ).fetchone()
    assert status == ("quarantined",)


def test_batch_fallback_isolates_corrupt_file_atomically(
    conn: duckdb.DuckDBPyConnection, parquet_path: Path
) -> None:
    """A corrupt file in a batch forces the per-file fallback: the good run lands whole,
    the corrupt one is quarantined with no rows."""
    bad = parquet_path.parent / "corrupt.parquet"
    bad.write_bytes(b"not a parquet file")
    batch = [(str(p), p.stat().st_mtime, p.stat().st_size, p.stat()) for p in (bad, parquet_path)]
    run_ids = daemon._ingest_file_batch(conn, batch, collect_run_ids=True)
    assert run_ids == [str(_RUN_ID)]
    assert all(n > 0 for n in _table_counts(conn).values())
    status = dict(conn.execute("SELECT path, status FROM _ingested").fetchall())
    assert status[str(parquet_path)] == "ok"
    assert status[str(bad)] == "quarantined"
