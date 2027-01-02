"""The step row's ``instruments`` list: the instruments that step reserved (Y155).

Reservations carry only ``step_index`` / ``step_retry``; two steps can share both, so a
reservation belongs to the step that opens (or is open) at that point in the event order.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pyarrow.parquet as pq
import pytest

from testerkit.data.backends._event_accumulator import EventAccumulator
from testerkit.data.backends.parquet import materialize_run_to_parquet
from testerkit.data.events import (
    InstrumentConnected,
    InstrumentReserved,
    RunStarted,
    StepEnded,
    StepStarted,
)
from tests.test_execution.test_sequence_roles import ARGS, _project
from tests.test_execution.test_sequence_run import run_sequence
from tests.test_execution.test_sequence_sweeps import DEFAULTS

pytest_plugins = ["pytester"]


def _acc(run_id: UUID, session_id: UUID) -> EventAccumulator:
    acc = EventAccumulator()
    acc.on_event(
        RunStarted(
            session_id=session_id,
            run_id=run_id,
            station_definition="st1",
            uut_serial_number="SN001",
            occurred_at=datetime(2026, 1, 1, tzinfo=UTC),
        )
    )
    for role, resource in (("dmm", "GPIB::16"), ("dmm_b", "GPIB::17")):
        acc.on_event(
            InstrumentConnected(
                session_id=session_id,
                run_id=run_id,
                instrument_role=role,
                definition=f"{role}-def",
                resource_name=resource,
            )
        )
    return acc


def _step(acc: EventAccumulator, session_id: UUID, run_id: UUID, name: str, role: str) -> None:
    """One step at ``step_index`` 1: reserve, start, end (the order a run emits them)."""
    acc.on_event(
        InstrumentReserved(
            session_id=session_id,
            run_id=run_id,
            instrument_role=role,
            resource_name="x",
            waited_seconds=0.0,
            step_index=1,
            step_retry=0,
        )
    )
    common = {
        "session_id": session_id,
        "run_id": run_id,
        "step_name": name,
        "step_index": 1,
        "step_path": name,
        "occurred_at": datetime(2026, 1, 1, 0, 0, 1, tzinfo=UTC),
    }
    acc.on_event(StepStarted(**common))
    acc.on_event(StepEnded(**common, outcome="passed"))


def test_two_steps_that_share_a_step_index_do_not_share_instruments(tmp_path: Path) -> None:
    run_id, session_id = uuid4(), uuid4()
    acc = _acc(run_id, session_id)
    _step(acc, session_id, run_id, "meter_a", "dmm")
    _step(acc, session_id, run_id, "meter_b", "dmm_b")
    path = materialize_run_to_parquet(acc, tmp_path / "results", outcome="passed")
    assert path is not None
    rows = pq.read_table(path).to_pylist()
    by_step = {
        r["step_path"]: sorted(i["role"] for i in r["instruments"])
        for r in rows
        if r["record_type"] == "step"
    }
    assert by_step == {"meter_a": ["dmm"], "meter_b": ["dmm_b"]}


def test_two_steps_running_one_test_on_two_meters_list_their_own(
    pytester: pytest.Pytester,
) -> None:
    _project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: meter_a
    test: tests/test_rail.py::test_rail
  - name: meter_b
    test: tests/test_rail.py::test_rail
    roles: {{dmm: dmm_b}}
    params: {{expected: dmm_b}}
""",
    )
    result, _, step_rows = run_sequence(pytester, *ARGS, want=2)
    result.assert_outcomes(passed=2)
    (file_path,) = {r.file_path for r in step_rows}
    assert file_path is not None
    rows = pq.read_table(file_path).to_pylist()
    roles = {
        r["step_path"]: [i["role"] for i in r["instruments"]]
        for r in rows
        if r["record_type"] == "step"
    }
    assert roles["meter_a"] == ["dmm"]
    assert roles["meter_b"] == ["dmm_b"]
