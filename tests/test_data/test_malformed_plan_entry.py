"""A malformed plan entry costs its own placeholders, never the whole run's materialization
(L3c review m2)."""

from __future__ import annotations

import logging

import pytest
from pydantic import JsonValue

from testerkit.data.backends._event_accumulator import EventAccumulator
from testerkit.data.backends.parquet import _build_unified_rows_from_acc
from testerkit.data.events import RunEnded, StepsDiscovered
from tests.test_data.live_streams import (
    RUN_ID,
    SESSION_ID,
    plain_step_events,
    run_started,
    ts,
)


def _item(path: str, **extra: JsonValue) -> dict[str, JsonValue]:
    return {
        "step_target": f"tests/test_hw.py::{path}",
        "step_index": 0,
        "step_path": path,
        "step_type": "test",
        "markers": None,
        **extra,
    }


@pytest.mark.parametrize(
    "bad",
    [
        {"sweeps": [{"vin": [1.0, 2.0], "iout": [0.1]}]},  # unequal lengths
        {"sweeps": [{"vin": {"nonesuch": {"n": 3}}}]},  # unknown generator
        {"outer_sweeps": [{"t": [1, 2], "u": [1]}]},  # a bad pass layer
    ],
)
def test_a_malformed_plan_entry_keeps_the_rest_of_the_run(
    bad: dict[str, JsonValue], caplog: pytest.LogCaptureFixture
) -> None:
    acc = EventAccumulator()
    discovered = StepsDiscovered(
        session_id=SESSION_ID,
        run_id=RUN_ID,
        items=[_item("broken", **bad), _item("never")],
        occurred_at=ts(0.5),
    )
    events = [
        run_started(),
        discovered,
        *plain_step_events("plain", 0, t=1),
        RunEnded(session_id=SESSION_ID, run_id=RUN_ID, outcome="terminated", occurred_at=ts(9)),
    ]
    with caplog.at_level(logging.WARNING):
        for event in events:
            acc.on_event(event)
        rows = _build_unified_rows_from_acc(acc, acc.run_ended_at, acc.run_outcome)
    paths = {r["step_path"] for r in rows if r["record_type"] == "step"}
    assert {"plain", "never"} <= paths
    assert "broken" in caplog.text
