"""Run Parquet written before the station-time columns (and ``machine_id``) existed.

Those columns are additive and nullable, so a file without them must still be read: the local
index ingests it (batch and per-file paths), `derive_run` and `run_detail` project it, and its run
lands on its UTC day. The "old" files here are real writer output with the columns dropped.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from testerkit.data import read_models
from testerkit.data._runs_duckdb_daemon import (
    _create_inflight_tables,
    _create_views,
    _ensure_schema,
    _ingest_file_batch,
    _ingest_one_file,
)
from testerkit.data.schemas import ADDITIVE_RUN_COLUMNS
from tests.test_read_models import _Meas, _synthetic_run

# 23:30 UTC on the 14th: a station at -420 would put it on the 14th, one at +540 on the 15th.
_LATE = datetime(2026, 3, 14, 23, 30, tzinfo=UTC)


def _meas() -> list[_Meas]:
    return [_Meas(name="vout", value=3.3, low=3.0, high=3.6)]


def _old_file(tmp_path: Path, name: str, **run: object) -> Path:
    """A real run Parquet, rewritten without the additive columns (as an older release wrote it)."""
    _, table = _synthetic_run(tmp_path, _meas(), **run)  # type: ignore[arg-type]
    old = table.drop_columns(list(ADDITIVE_RUN_COLUMNS))
    assert not set(ADDITIVE_RUN_COLUMNS) & set(old.column_names)
    path = tmp_path / name
    pq.write_table(old, path)
    return path


def _new_file(tmp_path: Path, **run: object) -> Path:
    path, table = _synthetic_run(tmp_path, _meas(), **run)  # type: ignore[arg-type]
    assert set(ADDITIVE_RUN_COLUMNS) <= set(table.column_names)
    return path


@pytest.fixture
def conn() -> Iterator[duckdb.DuckDBPyConnection]:
    c = duckdb.connect(":memory:")
    c.execute("SET TimeZone='America/Denver'")
    _ensure_schema(c)
    _create_inflight_tables(c)
    _create_views(c)
    yield c
    c.close()


def _batch(paths: list[Path]) -> list[tuple[str, float, int, os.stat_result]]:
    stats = [p.stat() for p in paths]
    return [(str(p), s.st_mtime, s.st_size, s) for p, s in zip(paths, stats, strict=True)]


def _statuses(conn: duckdb.DuckDBPyConnection) -> set[str]:
    return {row[0] for row in conn.execute("SELECT status FROM _ingested").fetchall()}


def test_an_old_only_batch_is_ingested_not_quarantined(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    paths = [_old_file(tmp_path, f"old{i}.parquet", started=_LATE) for i in range(2)]
    _ingest_file_batch(conn, _batch(paths), collect_run_ids=False)
    assert _statuses(conn) == {"ok"}
    rows = conn.execute(
        "SELECT station_utc_offset_minutes, station_timezone, machine_id FROM runs_materialized"
    ).fetchall()
    assert rows == [(None, None, None)] * 2
    assert conn.execute("SELECT COUNT(*) FROM measurements_materialized").fetchone() == (2,)


def test_an_old_file_ingested_alone_is_ingested(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    path = _old_file(tmp_path, "old.parquet", started=_LATE)
    stat = path.stat()
    _ingest_one_file(conn, path, stat)
    assert _statuses(conn) == {"ok"}
    assert conn.execute("SELECT COUNT(*) FROM runs_materialized").fetchone() == (1,)


def test_a_mixed_old_and_new_batch_keeps_each_runs_own_values(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    old = _old_file(tmp_path, "old.parquet", started=_LATE)
    new = _new_file(tmp_path, started=_LATE, offset=540, zone="Asia/Tokyo")
    _ingest_file_batch(conn, _batch([old, new]), collect_run_ids=False)
    assert _statuses(conn) == {"ok"}
    by_file = {
        Path(fp).name: (off, zone)
        for fp, off, zone in conn.execute(
            "SELECT file_path, station_utc_offset_minutes, station_timezone FROM runs_materialized"
        ).fetchall()
    }
    assert by_file == {old.name: (None, None), new.name: (540, "Asia/Tokyo")}


def test_old_runs_land_on_their_utc_day(conn: duckdb.DuckDBPyConnection, tmp_path: Path) -> None:
    path = _old_file(tmp_path, "old.parquet", started=_LATE)
    _ingest_file_batch(conn, _batch([path]), collect_run_ids=False)
    days = conn.execute("SELECT DISTINCT CAST(day AS VARCHAR) FROM measurements_day_summary")
    assert days.fetchall() == [("2026-03-14",)]


def test_derive_run_and_run_detail_read_a_file_without_the_columns(tmp_path: Path) -> None:
    path = _old_file(tmp_path, "old.parquet", started=_LATE)
    assert not set(ADDITIVE_RUN_COLUMNS) & set(pq.read_schema(path).names)
    for source in (path, pq.read_table(path)):
        derived = read_models.derive_run(source)
        detail = read_models.run_detail(source)
        for run in (derived.run, detail.run):
            assert run.station_utc_offset_minutes is None
            assert run.station_timezone is None
            assert run.machine_id is None
        assert {s.day.isoformat() for s in derived.measurements_run_summary} == {"2026-03-14"}


def test_padding_leaves_a_table_that_has_the_columns_unchanged(tmp_path: Path) -> None:
    _, table = _synthetic_run(tmp_path, _meas(), started=_LATE, offset=-420, zone="America/Denver")
    padded = read_models.pad_additive_columns(table)
    assert padded.equals(table)
    assert isinstance(padded, pa.Table)
