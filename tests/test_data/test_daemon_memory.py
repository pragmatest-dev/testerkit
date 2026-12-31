"""Re-ingesting history must not grow a daemon's memory with the number of files.

DuckDB's external file cache keeps every parquet file it reads; a daemon that
re-ingests N run files would hold ~0.75 MB per file (measured) until it hits the
machine's memory. The daemons turn the cache off — indexing reads each file once.
"""

from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from testerkit.data import _runs_duckdb_daemon as runs_daemon
from testerkit.data._daemon_lifecycle import daemon_duckdb_config
from testerkit.data.backends.parquet import ParquetBackend
from testerkit.data.models import UUT, Measurement, Outcome, TestRun, TestStep, TestVector


def test_daemon_connections_do_not_cache_external_files() -> None:
    assert daemon_duckdb_config()["enable_external_file_cache"] is False


def test_reingest_does_not_retain_the_files_it_read(tmp_path: Path) -> None:
    backend = ParquetBackend(data_dir=tmp_path)
    base = datetime(2026, 1, 1, tzinfo=UTC)
    for i in range(40):
        start = base + timedelta(minutes=i)
        backend.save_test_run(
            TestRun(
                run_id=uuid4(),
                started_at=start,
                ended_at=start + timedelta(seconds=30),
                uut=UUT(uut_serial_number=f"SN{i}"),
                station_definition="bench",
                part_definition="widget",
                outcome=Outcome.PASSED,
                steps=[
                    TestStep(
                        name="v",
                        outcome=Outcome.PASSED,
                        vectors=[
                            TestVector(
                                index=0,
                                outcome=Outcome.PASSED,
                                measurements=[
                                    Measurement(
                                        name="vout",
                                        value=3.3,
                                        unit="V",
                                        limit_low=3.0,
                                        limit_high=3.6,
                                        outcome=Outcome.PASSED,
                                    )
                                ],
                            )
                        ],
                    )
                ],
            )
        )
    conn, _ = runs_daemon._open_index(tmp_path / "runs" / "_probe.duckdb")
    runs_daemon._ingest_parquet_files(conn, tmp_path / "runs", threading.Lock(), None)
    assert conn.execute("SELECT count(*) FROM runs_materialized").fetchone() == (40,)
    cached = conn.execute(
        "SELECT coalesce(sum(memory_usage_bytes), 0) FROM duckdb_memory() "
        "WHERE tag = 'EXTERNAL_FILE_CACHE'"
    ).fetchone()
    assert cached is not None and cached[0] < 8_000_000
    conn.close()
