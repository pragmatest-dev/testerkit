"""A swept step's ``step_outcome`` rolls up every call, not the last one.

A swept leaf step (``@parametrize`` / ``testerkit_sweeps``) and a swept class
container are called once per variant under ONE step key. The step row's
verdict is the worst call outcome on the severity ladder, in the at-rest
materialization AND the in-flight projection (same accumulator, same rule).
"""

from datetime import UTC, datetime
from uuid import uuid4

import pyarrow.parquet as pq
import pytest

from testerkit.data.backends._event_accumulator import EventAccumulator
from testerkit.data.backends.parquet import materialize_run_to_parquet
from testerkit.data.events import RunStarted, StepEnded, StepStarted
from testerkit.data.live_projection import PartitionedAccumulator

_T0 = datetime(2026, 6, 27, 12, 0, 0, tzinfo=UTC)


def _tick(n: int) -> datetime:
    return datetime(2026, 6, 27, 12, 0, n, tzinfo=UTC)


def _acc(cls, calls, *, path="t", step_type="test", voi=None):
    """Drive one StepStarted/StepEnded pair per ``calls`` outcome under one key."""
    acc = cls()
    rid, sid = uuid4(), uuid4()
    acc.on_event(
        RunStarted(
            session_id=sid,
            run_id=rid,
            station_definition="st1",
            uut_serial_number="SN1",
            occurred_at=_T0,
        )
    )
    common = {
        "session_id": sid,
        "run_id": rid,
        "step_name": path,
        "step_index": 0,
        "step_path": path,
        "vector_outer_index": voi,
    }
    for i, outcome in enumerate(calls):
        acc.on_event(StepStarted(**common, step_type=step_type, occurred_at=_tick(2 * i + 1)))
        acc.on_event(StepEnded(**common, outcome=outcome, occurred_at=_tick(2 * i + 2)))
    return acc


def _at_rest(acc, tmp_path):
    path = materialize_run_to_parquet(acc, tmp_path / "results", outcome="failed")
    assert path is not None
    return [
        r["step_outcome"]
        for r in pq.read_table(path).to_pylist()
        if r["record_type"] == "step" and r["step_path"] == "t"
    ]


def _in_flight(acc):
    return [
        r["outcome"]
        for r in acc.snapshot_step_rows()
        if r["vector_index"] is None and r["step_path"] == "t"
    ]


@pytest.mark.parametrize(
    ("calls", "step_type", "expected"),
    [
        (["failed", "passed", "passed"], "test", "failed"),  # parametrize, first fails
        (["passed", "passed", "passed"], "test", "passed"),
        (["done", "done"], "test", "done"),  # measure-only
        (["failed", "passed", "passed"], "container", "failed"),  # swept class container
    ],
)
@pytest.mark.parametrize("cls", [EventAccumulator, PartitionedAccumulator])
def test_step_outcome_rolls_up_every_call(tmp_path, cls, calls, step_type, expected):
    acc = _acc(cls, calls, step_type=step_type)
    at_rest = _at_rest(acc, tmp_path)
    in_flight = _in_flight(acc)
    # One row per key, unchanged, and both projections agree on the verdict.
    assert at_rest == [expected]
    assert in_flight == [expected]


def test_partition_replay_agrees_with_whole_run():
    acc = _acc(PartitionedAccumulator, ["failed", "passed", "passed"])
    part = acc.partition("t", None)
    assert [r["outcome"] for r in part.snapshot_step_rows() if r["vector_index"] is None] == [
        "failed"
    ]


@pytest.mark.parametrize(
    ("calls", "expected"),
    [
        (["xfail"], "xfail"),  # not an Outcome value: passed through as written
        (["xfail", "passed"], "xfail"),  # ranked below FAILED, above PASSED
        (["xfail", "failed"], "failed"),  # FAILED wins
    ],
)
@pytest.mark.parametrize("cls", [EventAccumulator, PartitionedAccumulator])
def test_non_outcome_step_outcome_does_not_raise(tmp_path, cls, calls, expected):
    acc = _acc(cls, calls)
    assert _at_rest(acc, tmp_path) == [expected]
    assert _in_flight(acc) == [expected]
