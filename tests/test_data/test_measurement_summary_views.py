"""The local runs index's measurement-summary views (D28 P1).

`measurements_run_summary`, `measurements_day_summary` and `input_sets_catalog` are plain
VIEWS over the existing materialized measurement, vector and run tables: no stored summary table
and no ingest or delete hook of their own. A scratch in-memory DuckDB runs the daemon's own schema,
views and ingest functions (no daemon process, no data dir).
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import pytest

from testerkit.data import read_models
from testerkit.data._runs_duckdb_daemon import (
    _bulk_insert_measurement_rows,
    _bulk_insert_runs,
    _bulk_insert_steps,
    _create_inflight_tables,
    _create_views,
    _delete_file_rows,
    _ensure_schema,
)
from tests.test_read_models import _Meas, _synthetic_run


@pytest.fixture
def conn() -> Iterator[duckdb.DuckDBPyConnection]:
    c = duckdb.connect(":memory:")
    c.execute("SET TimeZone='America/Denver'")  # not UTC: the views must not depend on it
    _ensure_schema(c)
    _create_inflight_tables(c)
    _create_views(c)
    yield c
    c.close()


def _index(conn: duckdb.DuckDBPyConnection, tmp_path: Path, ms: list[_Meas], **run: Any):
    """Write one synthetic run and index it as the daemon does; return (file key, derived)."""
    path, table = _synthetic_run(tmp_path, ms, **run)
    fkey = str(path)
    _bulk_insert_runs(conn, [fkey])
    _bulk_insert_steps(conn, [fkey])
    _bulk_insert_measurement_rows(conn, fkey)
    return fkey, read_models.derive_run(table)


def _view_rows(conn: duckdb.DuckDBPyConnection, view: str) -> list[dict[str, Any]]:
    rel = conn.sql(f"SELECT * FROM {view}")
    cols = rel.columns
    return [dict(zip(cols, row, strict=True)) for row in rel.fetchall()]


def _key(row: dict[str, Any]) -> str:
    return repr(sorted(row.items(), key=lambda kv: kv[0]))


_MS = [
    _Meas(value=1.0, vector_index=0, inputs={"vin": 3.3}, pin="OUT1", low=0.5, high=1.5),
    _Meas(value=2.0, vector_index=1, inputs={"vin": 5.0}, pin="OUT1", low=0.5, high=1.5),
    _Meas(value=2.1, vector_index=1, vector_retry=1, step_retry=1, inputs={"vin": 5.0}),
    _Meas(name="no_inputs", value=7.0, step_path="sum/plain", vector_index=None),  # empty set
]


def test_run_summary_view_equals_the_derive_builder(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    _, derived = _index(conn, tmp_path, _MS)
    want = sorted((r.model_dump() for r in derived.measurements_run_summary), key=_key)
    got = sorted(_view_rows(conn, "measurements_run_summary"), key=_key)
    assert got == want
    assert {r["attempt"] for r in got} == {"final", "retried"}


def test_input_sets_catalog_view_equals_the_derive_builder(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    _, derived = _index(conn, tmp_path, _MS)
    want = sorted((r.model_dump() for r in derived.catalog.input_sets), key=_key)
    assert sorted(_view_rows(conn, "input_sets_catalog"), key=_key) == want


def test_day_view_is_the_fold_of_the_run_view_across_runs(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    _index(conn, tmp_path, _MS)
    _index(conn, tmp_path, _MS)  # a second run, same day, same sets
    runs = _view_rows(conn, "measurements_run_summary")
    assert len({r["run_id"] for r in runs}) == 2
    day = _view_rows(conn, "measurements_day_summary")
    assert len(day) == len(runs) // 2
    assert sum(r["n"] for r in day) == sum(r["n"] for r in runs)
    assert sum(r["row_count"] for r in day) == sum(r["row_count"] for r in runs)
    assert "run_id" not in day[0]


def test_views_follow_the_file_delete_and_no_summary_table_exists(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    fkey, _ = _index(conn, tmp_path, _MS)
    assert _view_rows(conn, "measurements_run_summary")
    tables = {r[0] for r in conn.execute("SELECT table_name FROM duckdb_tables()").fetchall()}
    assert not [t for t in tables if "summary" in t]  # views only; nothing stored
    _delete_file_rows(conn, fkey)
    assert _view_rows(conn, "measurements_run_summary") == []
    assert _view_rows(conn, "measurements_day_summary") == []
    assert _view_rows(conn, "input_sets_catalog") == []


def test_run_summary_view_day_is_the_utc_day_under_a_non_utc_session(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    # 23:30 UTC on 09-26 is 17:30 on 09-26 in Denver (the session zone) but, in a zone east of UTC,
    # already 09-27; the view must report the UTC day whatever the session says.
    late = datetime(2026, 9, 26, 23, 30, tzinfo=UTC)
    _, derived = _index(conn, tmp_path, [_Meas(inputs={"vin": 5.0})], started=late)
    (row,) = _view_rows(conn, "measurements_run_summary")
    assert row["day"].isoformat() == "2026-09-26"
    assert row == derived.measurements_run_summary[0].model_dump()
    conn.execute("SET TimeZone='Asia/Tokyo'")  # local day would be 09-27
    (row,) = _view_rows(conn, "measurements_run_summary")
    assert row["day"].isoformat() == "2026-09-26"


def test_run_summary_view_ranks_attempts_by_vector_records(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    ms = [
        _Meas(value=2.0, outcome="failed", inputs={"vin": 2.0}),
        _Meas(value=None, step_retry=1, vector_retry=1, inputs={"vin": 2.0}, records=False),
    ]
    _, derived = _index(conn, tmp_path, ms)
    got = _view_rows(conn, "measurements_run_summary")
    assert [(r["vmin"], r["attempt"]) for r in got] == [(2.0, "retried")]
    assert got == [r.model_dump() for r in derived.measurements_run_summary]


def test_run_summary_view_survives_infinite_values(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    ms = [
        _Meas(value=1.0, step_index=0, inputs={"vin": 5.0}),
        _Meas(value=float("inf"), step_index=1, inputs={"vin": 5.0}),
    ]
    _index(conn, tmp_path, ms)
    (row,) = _view_rows(conn, "measurements_run_summary")
    assert (row["row_count"], row["n"], row["mean"], row["m2"]) == (2, 1, 1.0, 0.0)
    assert [r["n"] for r in _view_rows(conn, "measurements_day_summary")] == [1]


def test_run_summary_view_variance_overflow_is_infinity_not_an_error(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    ms = [
        _Meas(value=1e200, step_index=0, inputs={"vin": 5.0}),
        _Meas(value=-1e200, step_index=1, inputs={"vin": 5.0}),
    ]
    _, derived = _index(conn, tmp_path, ms)
    (row,) = _view_rows(conn, "measurements_run_summary")
    assert (row["row_count"], row["n"], row["mean"], row["vmin"], row["vmax"]) == (
        2,
        2,
        0.0,
        -1e200,
        1e200,
    )
    assert row["m2"] == float("inf")
    assert [r.m2 for r in derived.measurements_run_summary] == [float("inf")]


def test_input_set_columns_are_stored_once_at_ingest(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    _index(conn, tmp_path, _MS)
    stored = conn.execute(
        "SELECT DISTINCT measurement_name, input_set, input_set_code FROM measurements_materialized"
    ).fetchall()
    assert len(stored) == 3  # vin 3.3, vin 5.0 (both attempts share it), and the empty set
    empty = [r for r in stored if r[0] == "no_inputs"]
    assert empty[0][1] == "[]"
    assert empty[0][2] == conn.execute("SELECT substr(md5('[]'), 1, 16)").fetchone()[0]  # type: ignore[index]
