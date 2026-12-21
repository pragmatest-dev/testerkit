"""A failed refusal write (disk full, locked index) must not escape and strand the run."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import duckdb
import pyarrow.flight as flight
import pytest

from testerkit.data import _runs_duckdb_daemon as daemon
from testerkit.data._flight_errors import FlightErrorKind, classify
from testerkit.data._run_refusals import IN_MOMENT_GAPS, RetryQueue
from testerkit.data._runs_duckdb_daemon import IngestOutcome


@pytest.fixture
def conn() -> Iterator[duckdb.DuckDBPyConnection]:
    c = duckdb.connect()
    daemon._ensure_schema(c)
    yield c
    c.close()


@pytest.fixture
def damaged(tmp_path: Path) -> Path:
    f = tmp_path / "20260531T120000Z_081a168b_SN-BAD.parquet"
    f.write_bytes(b"junk")
    return f


def _failing_write(*_a: object, **_k: object) -> None:
    raise duckdb.IOException("IO Error: could not write (disk full)")


def test_a_failed_refusal_write_is_retried_on_the_same_schedule(
    conn: duckdb.DuckDBPyConnection, damaged: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(daemon, "_mark_ingested", _failing_write)
    retries = RetryQueue()
    outcome = daemon._ingest_run_file_atomic(conn, damaged, os.stat(damaged), retries=retries)
    assert outcome is IngestOutcome.RETRY_LATER
    assert len(retries) == 1


def test_a_failed_refusal_write_that_keeps_failing_gives_up_and_settles(
    conn: duckdb.DuckDBPyConnection, damaged: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(daemon, "_mark_ingested", _failing_write)
    retries = RetryQueue()
    outcome = daemon._ingest_run_file_atomic(
        conn, damaged, os.stat(damaged), retries=retries, attempt=len(IN_MOMENT_GAPS)
    )
    assert outcome is IngestOutcome.REFUSED  # returned, not raised: the caller settles it
    assert len(retries) == 0


def test_without_a_retry_queue_a_failed_refusal_write_does_not_raise(
    conn: duckdb.DuckDBPyConnection, damaged: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(daemon, "_mark_ingested", _failing_write)
    assert daemon._ingest_run_file_atomic(conn, damaged, os.stat(damaged)) is IngestOutcome.REFUSED


@pytest.mark.filterwarnings("ignore")  # a swallowed error only warned; it must raise instead
def test_a_failed_io_index_statement_is_recorded_with_its_real_cause(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    """The error is not swallowed inside the run's transaction (which would abort it and
    record "Current transaction is aborted" instead)."""
    from tests.test_data.real_run import write_run

    conn.execute("DROP TABLE measurement_io_schema_materialized")
    conn.execute(
        "CREATE TABLE measurement_io_schema_materialized (file_path VARCHAR, step_index INTEGER,"
        " role VARCHAR, name VARCHAR, value_type VARCHAR, CHECK (file_path = 'never'))"
    )
    path = write_run(tmp_path, {"capture": "file://2026-01-01/abcdef12/x.bin"})
    outcome = daemon._ingest_run_file_atomic(conn, path, os.stat(path))
    row = conn.execute("SELECT status, error FROM _ingested WHERE path = ?", [str(path)]).fetchone()
    assert outcome is IngestOutcome.REFUSED
    assert row is not None and row[0] == "quarantined"
    assert "aborted" not in row[1].lower()
    assert "check" in row[1].lower() or "constraint" in row[1].lower()


class _DeadDatabase:
    """A connection whose database DuckDB has shut down: every statement fails the same way."""

    def execute(self, *_a: object) -> None:
        raise duckdb.FatalException("FATAL Error: Failed: database has been invalidated")


def test_a_dead_database_is_not_blamed_on_the_run(damaged: Path) -> None:
    """The run is neither recorded as refused nor settled: the next process adds it."""
    dead: Any = _DeadDatabase()
    retries = RetryQueue()
    assert daemon.database_is_dead(dead)
    with pytest.raises(duckdb.FatalException):
        daemon._ingest_run_file_atomic(dead, damaged, os.stat(damaged), retries=retries)
    assert len(retries) == 0


def test_an_ordinary_failure_does_not_mean_the_database_is_dead(
    conn: duckdb.DuckDBPyConnection,
) -> None:
    with pytest.raises(duckdb.Error):
        conn.execute("SELECT * FROM not_a_table")
    assert not daemon.database_is_dead(conn)


@pytest.mark.parametrize(
    ("message", "kind"),
    [
        ("INTERNAL Error: Attempting to dereference an optional pointer", "TRANSIENT"),
        ("FATAL Error: Failed: database has been invalidated because of a", "TRANSIENT"),
        ("Flight returned internal error, with message: Binder Error: no column", "PERMANENT"),
    ],
)
def test_a_client_asks_again_when_the_database_died_but_not_for_a_wrong_query(
    message: str, kind: str
) -> None:
    assert classify(flight.FlightServerError(message)) is FlightErrorKind[kind]
