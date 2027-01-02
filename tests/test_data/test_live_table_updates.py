"""The runs service's live tables are brought up to date step by step, not run by run.

After any event they must hold exactly the rows a whole rebuild of the run gives.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import duckdb
import pytest

from testerkit.data import _duckdb_daemon as events_daemon
from testerkit.data import _runs_duckdb_daemon as runs_daemon
from testerkit.data._accumulator_pool import AccumulatorPool
from testerkit.data._runs_duckdb_daemon import _create_inflight_tables, apply_overlay_delta
from testerkit.data.channels.index import ChannelIndex
from testerkit.data.events import InstrumentReserved, StepEnded, StepsDiscovered, StepStarted
from testerkit.data.files.catalog import ensure_schema as ensure_files_schema
from tests.test_data.live_streams import (
    RUN_ID,
    SESSION_ID,
    as_dicts,
    plain_step_events,
    representative_events,
    ts,
)

RID = str(RUN_ID)


def _call_event(kind: type, path: str, index: int, t: float, **fields: Any) -> Any:
    return kind(
        session_id=SESSION_ID,
        run_id=RUN_ID,
        step_name=path.rsplit("/", 1)[-1],
        step_index=index,
        step_path=path,
        occurred_at=ts(t),
        **fields,
    )


def _events() -> list[Any]:
    """The representative run, plus steps and sweep points that never run, a call inside a call
    that ends early, and a reservation."""
    out = representative_events()
    at = next(i for i, e in enumerate(out) if isinstance(e, StepsDiscovered))
    points = {"sweeps": [{"v": [1, 2, 3, 4, 5]}]}
    passes = {"outer_sweeps": [{"o": [1, 2]}]}
    planned = [
        {"step_path": "never", "step_target": "t.py::never", "step_index": 9, **points, **passes},
        {"step_path": "unnumbered", "step_target": "t.py::unnumbered"},
        {"step_path": "skipped", "step_target": "t.py::s", "step_index": 11, "skip_reason": "no"},
        {"step_path": "call", "step_target": "", "step_index": 12, "step_type": "sequence"},
        {"step_path": "call/in", "step_target": "", "step_index": 0, "step_type": "sequence"},
        {"step_path": "call/in/a", "step_target": "t.py::a", "step_index": 0},
        {"step_path": "call/b", "step_target": "t.py::b", "step_index": 1, **points},
    ]
    items = [out[at].items[0] | points, *out[at].items[1:], *planned]
    out[at] = out[at].model_copy(update={"items": items})
    reserved = InstrumentReserved(
        session_id=SESSION_ID,
        run_id=RUN_ID,
        instrument_role="dmm",
        resource_name="r",
        waited_seconds=0.0,
    )
    calls = [
        reserved,
        _call_event(StepStarted, "call", 12, 40, step_type="sequence"),
        _call_event(StepStarted, "call/in", 0, 41, step_type="sequence"),
        _call_event(StepEnded, "call/in", 0, 42, outcome="failed", message="inner stop"),
        _call_event(StepEnded, "call", 12, 43, outcome="failed", message="outer stop"),
        *plain_step_events("unplanned", 13, t=44),
    ]
    return [*out[:-1], *calls, out[-1]]


def _held(con: duckdb.DuckDBPyConnection, table: str) -> list[str]:
    return sorted(map(repr, con.table(f"overlay.{table}").fetchall()))


def _rebuilt(table: str, rows: list[dict[str, Any]]) -> list[str]:
    """What the live *table* holds when *rows* are all written at once."""
    given: dict[str, list[dict[str, Any]]] = {"inflight_steps": [], "inflight_measurements": []}
    given[table] = rows
    with duckdb.connect() as con:
        _create_inflight_tables(con)
        runs_daemon.insert_live_rows(
            con,
            runs=[],
            steps=given["inflight_steps"],
            measurements=given["inflight_measurements"],
        )
        return _held(con, table)


@pytest.mark.parametrize("batch", [1, 4])
def test_live_tables_equal_a_whole_rebuild_after_every_batch(batch: int) -> None:
    events = as_dicts(_events())
    pool = AccumulatorPool()
    rebuilt_whole = 0
    with duckdb.connect() as con:
        _create_inflight_tables(con)
        for start in range(0, len(events), batch):
            for event in events[start : start + batch]:
                pool.dispatch(event)
            delta = pool.take_delta()
            assert delta is not None
            rebuilt_whole += RID not in delta.paths
            apply_overlay_delta(con, delta)
            acc = pool.get(RID)
            assert acc is not None
            where = f"after {start + batch} events ({events[start]['event_type']})"
            steps, measurements = acc.snapshot_step_rows(), acc.snapshot_measurement_rows()
            assert _held(con, "inflight_steps") == _rebuilt("inflight_steps", steps), where
            assert _held(con, "inflight_measurements") == _rebuilt(
                "inflight_measurements", measurements
            ), where
            assert len(con.table("overlay.inflight_runs").fetchall()) == 1
        acc = pool.get(RID)
        assert acc is not None
        rows = acc.snapshot_step_rows()
        points = [
            r["step_path"] for r in rows if r["vector_index"] is not None and not r["outcome"]
        ]
        assert (points.count("never"), points.count("sweep"), points.count("call/b")) == (10, 2, 5)
        reasons = {r["step_path"]: r["message"] for r in rows if r["vector_index"] is None}
        assert reasons["call/in/a"] == "not started: inner stop"
        assert reasons["call/b"] == "not started: outer stop"
        # Only the start of the run (its plan and instruments) and its end rebuild all of it.
        assert rebuilt_whole <= 4
        pool.evict(RID)
        gone = pool.take_delta()
        assert gone is not None
        apply_overlay_delta(con, gone)
        for table in ("inflight_runs", "inflight_steps", "inflight_measurements"):
            assert _held(con, table) == []


def test_a_change_that_was_not_written_is_rebuilt_whole_next_time() -> None:
    events = as_dicts(_events())
    pool = AccumulatorPool()
    for event in events[:4]:
        pool.dispatch(event)
    assert pool.take_delta() is not None
    pool.dispatch(events[4])
    lost = pool.take_delta()
    assert lost is not None and RID in lost.paths
    pool.mark_changed(lost.touched)
    again = pool.take_delta()
    assert again is not None and RID in again.touched and RID not in again.paths


def _runs_tables(con: duckdb.DuckDBPyConnection) -> None:
    runs_daemon._ensure_schema(con)
    _create_inflight_tables(con)


@pytest.mark.parametrize(
    "create",
    [_runs_tables, events_daemon._ensure_schema, ensure_files_schema, ChannelIndex._ensure_schema],
    ids=["runs", "events", "files", "channels"],
)
def test_no_shared_table_stores_a_nested_column(
    create: Callable[[duckdb.DuckDBPyConnection], None],
) -> None:
    """DuckDB 2.0.1 kills the whole database when a stored MAP, LIST or STRUCT is read while a
    row is added (see ``_create_inflight_tables``). Store such a value as JSON text instead."""
    with duckdb.connect() as con:
        create(con)
        stored = con.execute(
            "SELECT table_name, column_name, data_type FROM duckdb_columns() "
            "JOIN duckdb_tables() USING (database_name, schema_name, table_name)"
        ).fetchall()
    assert stored
    nested = [
        c for c in stored if c[2].endswith("]") or c[2].startswith(("MAP", "STRUCT", "UNION"))
    ]
    assert nested == []
