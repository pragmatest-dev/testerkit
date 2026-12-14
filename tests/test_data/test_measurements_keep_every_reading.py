"""Two identical readings of one name in one step count twice (decision 174).

``measurements`` and ``measurement_facts`` combine stored and live rows with
UNION ALL BY NAME, so a repeated reading is never collapsed. Ppk and trend
count every reading (``count(measurement_value)`` is the n they use).

In-memory DuckDB, as in ``test_inflight_suppression``.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from uuid import UUID, uuid4

import duckdb
import pyarrow as pa
import pytest

from testerkit.data import _runs_duckdb_daemon as daemon
from testerkit.data._accumulator_pool import (
    INFLIGHT_MEASUREMENTS_SCHEMA,
    INFLIGHT_RUNS_SCHEMA,
    INFLIGHT_STEPS_SCHEMA,
)
from testerkit.data.backends._event_accumulator import EventAccumulator
from testerkit.data.backends.parquet import materialize_run_to_parquet
from testerkit.data.events import (
    MeasurementRecorded,
    RunEnded,
    RunStarted,
    StepEnded,
    StepStarted,
)
from tests.test_data.test_overlay_schema_consistency import _SESSION_ID, _T0, _ts

_VIEWS = ("measurements", "measurement_facts")


def _build(run_id: UUID, timestamp: datetime | None) -> EventAccumulator:
    acc = EventAccumulator()
    acc.on_event(
        RunStarted(
            session_id=_SESSION_ID,
            run_id=run_id,
            station_definition="st1",
            station_name="Station One",
            station_hostname="host-1",
            site_index=0,
            uut_serial_number=f"SN-{run_id}",
            uut_part_number="PN-100",
            occurred_at=_T0,
        )
    )
    step = {"step_name": "t", "step_index": 0, "step_path": "t", "vector_index": 0}
    acc.on_event(
        StepStarted(
            session_id=_SESSION_ID,
            run_id=run_id,
            step_type="test",
            step_target="tests/test_x.py::t",
            occurred_at=_ts(1),
            **step,
        )
    )
    for _ in range(2):  # the same reading twice: value, limits, timestamp identical
        acc.on_event(
            MeasurementRecorded(
                session_id=_SESSION_ID,
                run_id=run_id,
                measurement_name="vout",
                measurement_timestamp=timestamp,
                value=2.0,
                unit="V",
                outcome="passed",
                limit_low=1.9,
                limit_high=2.1,
                **step,
            )
        )
    acc.on_event(
        StepEnded(
            session_id=_SESSION_ID, run_id=run_id, outcome="passed", occurred_at=_ts(2), **step
        )
    )
    acc.on_event(
        RunEnded(session_id=_SESSION_ID, run_id=run_id, outcome="passed", occurred_at=_ts(3))
    )
    return acc


@pytest.fixture
def conn() -> Iterator[duckdb.DuckDBPyConnection]:
    c = duckdb.connect()
    daemon._ensure_schema(c)
    daemon._create_inflight_tables(c)
    daemon._create_views(c)
    yield c
    c.close()


def _n(conn: duckdb.DuckDBPyConnection, view: str, run_id: UUID) -> tuple[int, int]:
    """(row count, count of non-null values: the n Ppk uses) for the run in ``view``."""
    row = conn.execute(
        f"SELECT count(*), count(measurement_value) FROM {view} "
        "WHERE run_id = ? AND measurement_name = 'vout'",
        [str(run_id)],
    ).fetchone()
    assert row is not None
    return row[0], row[1]


@pytest.mark.parametrize("timestamp", [_ts(1, 30), None], ids=["timestamp", "null-timestamp"])
def test_materialized_run_counts_every_reading(
    conn: duckdb.DuckDBPyConnection, timestamp: datetime | None
) -> None:
    run_id = uuid4()
    with tempfile.TemporaryDirectory() as td:
        path = materialize_run_to_parquet(
            _build(run_id, timestamp), Path(td) / "results", outcome="passed", run_ended_at=_ts(3)
        )
        assert path is not None
        daemon._ingest_run_file_atomic(conn, path, os.stat(path))
    for view in _VIEWS:
        assert _n(conn, view, run_id) == (2, 2), view


@pytest.mark.parametrize("timestamp", [_ts(1, 30), None], ids=["timestamp", "null-timestamp"])
def test_live_run_counts_every_reading(
    conn: duckdb.DuckDBPyConnection, timestamp: datetime | None
) -> None:
    run_id = uuid4()
    acc = _build(run_id, timestamp)
    for rows, schema, tbl in (
        ([acc.snapshot_run_row() or {}], INFLIGHT_RUNS_SCHEMA, "overlay.inflight_runs"),
        (acc.snapshot_step_rows(), INFLIGHT_STEPS_SCHEMA, "overlay.inflight_steps"),
        (
            acc.snapshot_measurement_rows(),
            INFLIGHT_MEASUREMENTS_SCHEMA,
            "overlay.inflight_measurements",
        ),
    ):
        conn.from_arrow(pa.Table.from_pylist(rows, schema=schema)).insert_into(tbl)
    for view in _VIEWS:
        assert _n(conn, view, run_id) == (2, 2), view
