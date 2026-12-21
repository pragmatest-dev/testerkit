"""A run that ended with a message is ONE run in every projection (L3c review C1).

``run_message`` is a run-level column like ``run_outcome``: it repeats on every row of
the run's parquet so the runs projection (which groups by run-level columns) yields one
row per run, the daemon ingest keeps the message, and ``run_detail`` finds one run.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

from testerkit.data import _runs_duckdb_daemon as daemon
from testerkit.data.backends._event_accumulator import EventAccumulator
from testerkit.data.backends.parquet import _build_unified_rows_from_acc, materialize_run_to_parquet
from testerkit.data.events import RunEnded
from testerkit.data.read_models import run_detail
from testerkit.data.run_projection import runs_projection_select
from tests.test_data.live_streams import RUN_ID, SESSION_ID, run_started, swept_step_events, ts

MESSAGE = "operator pressed Stop"


def _terminated_with_message() -> EventAccumulator:
    acc = EventAccumulator()
    for event in [
        run_started(),
        *swept_step_events("s", 0, vectors=2, t=1),
        RunEnded(
            session_id=SESSION_ID,
            run_id=RUN_ID,
            outcome="terminated",
            message=MESSAGE,
            occurred_at=ts(9),
        ),
    ]:
        acc.on_event(event)
    return acc


def test_every_row_carries_the_run_message() -> None:
    acc = _terminated_with_message()
    rows = _build_unified_rows_from_acc(
        acc, run_ended_at=acc.run_ended_at, run_outcome=acc.run_outcome
    )
    assert {r["record_type"] for r in rows} >= {"run", "vector", "step"}
    assert {r["run_message"] for r in rows} == {MESSAGE}


def test_runs_projection_is_one_row_with_the_message(tmp_path: Path) -> None:
    path = materialize_run_to_parquet(_terminated_with_message(), tmp_path, outcome="terminated")
    assert path is not None
    source = daemon._runs_parquet_source([str(path)], filename=True)
    rows = (
        duckdb.connect()
        .sql(f"SELECT run_id, message, num_steps FROM ({runs_projection_select(source)})")
        .fetchall()
    )
    assert len(rows) == 1
    assert rows[0][1] == MESSAGE
    assert rows[0][2] == 1


def test_ingest_keeps_the_message(tmp_path: Path) -> None:
    path = materialize_run_to_parquet(_terminated_with_message(), tmp_path, outcome="terminated")
    assert path is not None
    conn = duckdb.connect(":memory:")
    daemon._ensure_schema(conn)
    daemon._bulk_insert_runs(conn, [str(path)])
    rows = conn.sql("SELECT message, num_steps FROM runs_materialized").fetchall()
    assert rows == [(MESSAGE, 1)]


def test_run_detail_reads_one_run(tmp_path: Path) -> None:
    path = materialize_run_to_parquet(_terminated_with_message(), tmp_path, outcome="terminated")
    assert path is not None
    assert run_detail(path).run.message == MESSAGE
