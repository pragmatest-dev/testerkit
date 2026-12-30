"""A ``level="run"`` observation keeps its emitting step's path and lands on the run row only
(owner decision 32): the event carries ``level="run"``; the accumulator folds it into the run
record and never into the step it was emitted from."""

from __future__ import annotations

from testerkit.data.backends._event_accumulator import EventAccumulator
from testerkit.data.backends._row_helpers import decode_io_structs
from testerkit.data.backends.parquet import _build_unified_rows_from_acc
from testerkit.data.events import OutputRecorded
from tests.test_data.live_streams import (
    RUN_ID,
    SESSION_ID,
    plain_step_events,
    run_started,
    ts,
)


def _run_level_observation(**overrides: object) -> OutputRecorded:
    fields: dict[str, object] = {
        "session_id": SESSION_ID,
        "run_id": RUN_ID,
        "step_name": "plain",
        "step_index": 0,
        "step_path": "plain",
        "name": "humidity",
        "value": 40.0,
        "unit": "%",
        "level": "run",
        "occurred_at": ts(1.15),
    }
    fields.update(overrides)
    return OutputRecorded(**fields)  # type: ignore[arg-type]


def test_the_event_keeps_the_emitting_steps_path() -> None:
    event = _run_level_observation()
    assert event.level == "run"
    assert event.step_path == "plain"


def test_a_run_level_observation_lands_on_the_run_row_only() -> None:
    acc = EventAccumulator()
    events = plain_step_events("plain", 0, t=1)
    for event in [run_started(), *events[:-1], _run_level_observation(), events[-1]]:
        acc.on_event(event)
    rows = _build_unified_rows_from_acc(acc)
    by_kind = {r["record_type"]: r for r in rows}
    assert decode_io_structs(by_kind["run"]["outputs"]) == {"humidity": 40.0}
    assert "humidity" not in decode_io_structs(by_kind["step"]["outputs"])
    assert decode_io_structs(by_kind["step"]["outputs"])["temp"] == 25.0
