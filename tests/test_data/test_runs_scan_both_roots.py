"""The runs scan covers both folders: ``<data>/runs/<date>`` (new runs) and
``<data>/runs/runs/<date>`` (where 0.7 saved the runs of pytest), full and catch-up."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import duckdb
import pyarrow.parquet as pq
import pytest

from testerkit.data import _runs_duckdb_daemon as daemon
from tests.test_data.real_run import write_run


@pytest.fixture
def conn() -> Iterator[duckdb.DuckDBPyConnection]:
    c = duckdb.connect()
    daemon._ensure_schema(c)
    daemon._create_inflight_tables(c)
    daemon._create_views(c)
    yield c
    c.close()


def _daemon_run(data: Path) -> tuple[UUID, Path]:
    """Written the way the daemon does: ``data_dir`` is the runs dir."""
    p = write_run(data / "runs", {}, started=datetime.now(UTC))
    assert p.parent.parent == data / "runs" / "runs"
    return _run_id(p), p


def _client_run(data: Path) -> tuple[UUID, Path]:
    """Written the way TesterKitClient does: ``data_dir`` is the data dir."""
    p = write_run(data, {}, started=datetime.now(UTC))
    assert p.parent.parent == data / "runs"
    return _run_id(p), p


def _run_id(path: Path) -> UUID:
    return UUID(str(pq.read_table(path, columns=["run_id"]).column("run_id")[0]))


def _ids(conn: duckdb.DuckDBPyConnection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT CAST(run_id AS VARCHAR) FROM runs").fetchall()}


def _scan(conn: duckdb.DuckDBPyConnection, data: Path) -> None:
    daemon._ingest_parquet_files(conn, data / "runs", threading.Lock(), None)


def test_fresh_index_holds_both_roots(conn: duckdb.DuckDBPyConnection, tmp_path: Path) -> None:
    a, _ = _daemon_run(tmp_path)
    b, _ = _client_run(tmp_path)
    _scan(conn, tmp_path)
    assert _ids(conn) == {str(a), str(b)}


def test_catch_up_scan_finds_a_new_run_in_each_root(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    _scan(conn, tmp_path)  # first start: sets the watermark
    a, _ = _daemon_run(tmp_path)
    _scan(conn, tmp_path)
    b, _ = _client_run(tmp_path)
    _scan(conn, tmp_path)
    assert _ids(conn) == {str(a), str(b)}


def test_deleting_a_file_in_each_root_drops_its_rows(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    a, pa = _daemon_run(tmp_path)
    b, pb = _client_run(tmp_path)
    _scan(conn, tmp_path)
    assert len(_ids(conn)) == 2
    pa.unlink()
    with pytest.warns(UserWarning, match="gone from disk"):
        _scan(conn, tmp_path)  # catch-up: the frozen set covers the scanned folders
    assert _ids(conn) == {str(b)}
    pb.unlink()
    with pytest.warns(UserWarning, match="gone from disk"):
        _scan(conn, tmp_path)
    assert _ids(conn) == set()
