"""The runs service's live tables are brought up to date step by step, not run by run.

After any event they must hold exactly the rows a whole rebuild of the run gives.
"""

from __future__ import annotations

from typing import Any

import duckdb
import pyarrow as pa
import pytest

from testerkit.data._accumulator_pool import (
    INFLIGHT_MEASUREMENTS_SCHEMA,
    INFLIGHT_STEPS_SCHEMA,
    AccumulatorPool,
)
from testerkit.data._runs_duckdb_daemon import _create_inflight_tables, apply_overlay_delta
from testerkit.data.events import InstrumentReserved, StepEnded, StepsDiscovered, StepStarted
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
        session_id=SESSION_ID, run_id=RUN_ID, role="dmm", resource_name="r", waited_ms=0.0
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


def _rebuilt(
    con: duckdb.DuckDBPyConnection, rows: list[dict[str, Any]], schema: pa.Schema
) -> list[str]:
    whole = pa.Table.from_pylist(rows, schema=schema)
    return sorted(map(repr, con.from_arrow(whole).fetchall()))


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
            assert _held(con, "inflight_steps") == _rebuilt(con, steps, INFLIGHT_STEPS_SCHEMA), (
                where
            )
            assert _held(con, "inflight_measurements") == _rebuilt(
                con, measurements, INFLIGHT_MEASUREMENTS_SCHEMA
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
