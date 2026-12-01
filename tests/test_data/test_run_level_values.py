"""Run-level values ride on ``RunEnded`` and fill the run row's ``inputs`` / ``outputs`` (L3c-4)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path

import pyarrow.parquet as pq

from testerkit.data.backends._event_accumulator import EventAccumulator
from testerkit.data.backends._row_helpers import decode_io_structs
from testerkit.data.backends.parquet import materialize_run_to_parquet
from testerkit.data.events import MeasurementRecorded, RunEnded, RunStarted
from testerkit.execution.run_scope import RunScope

T0 = datetime(2026, 6, 20, 12, 0, 0, tzinfo=UTC)


def _accumulator(ended: RunEnded) -> EventAccumulator:
    acc = EventAccumulator()
    session_id, run_id = ended.session_id, ended.run_id
    acc.on_event(
        RunStarted(
            session_id=session_id,
            run_id=run_id,
            uut_serial_number="SN-RUN-LEVEL",
            occurred_at=T0,
            custom_metadata={"badge": "EMP-1"},
        )
    )
    acc.on_event(
        MeasurementRecorded(
            session_id=session_id,
            run_id=run_id,
            step_name="s",
            step_index=0,
            measurement_name="vout",
            value=3.3,
            outcome="passed",
        )
    )
    acc.on_event(ended)
    return acc


def test_the_run_row_carries_the_values_the_run_ended_with(tmp_path: Path) -> None:
    ended = RunEnded(
        session_id=uuid.uuid4(),
        run_id=uuid.uuid4(),
        outcome="passed",
        inputs={"supply": 5.0},
        outputs={"ambient": 23.5},
        input_units={"supply": "V"},
        output_units={"ambient": "degC"},
    )
    path = materialize_run_to_parquet(_accumulator(ended), tmp_path / "results", outcome="passed")
    assert path is not None
    rows = pq.read_table(path).to_pylist()
    (run_row,) = [r for r in rows if r["record_type"] == "run"]
    assert decode_io_structs(run_row["inputs"]) == {"supply": 5.0}
    assert decode_io_structs(run_row["outputs"]) == {"ambient": 23.5}
    assert {e["name"]: e["unit"] for e in run_row["inputs"]} == {"supply": "V"}
    assert {e["name"]: e["unit"] for e in run_row["outputs"]} == {"ambient": "degC"}
    # Step rows are unchanged by run-level values.
    assert all(decode_io_structs(r["inputs"]) == {} for r in rows if r["record_type"] == "step")


def test_no_parquet_file_level_custom_metadata_is_written(tmp_path: Path) -> None:
    ended = RunEnded(session_id=uuid.uuid4(), run_id=uuid.uuid4(), outcome="passed")
    path = materialize_run_to_parquet(_accumulator(ended), tmp_path / "results", outcome="passed")
    assert path is not None
    metadata = pq.read_schema(path).metadata or {}
    assert b"custom_metadata" not in metadata
    assert b"environment_json" in metadata or b"schema_version" in metadata


class _Recorder:
    def __init__(self) -> None:
        self.events: list[object] = []

    def emit(self, event: object) -> None:
        self.events.append(event)


def test_a_run_scope_holds_run_level_values_and_emits_them_on_the_end_event() -> None:
    scope = RunScope(uut_serial="SN-1", station_definition="station_001")
    recorder = _Recorder()
    scope.event_log = recorder  # type: ignore[assignment]
    scope.record_run_input("supply", 5.0, unit="V")
    scope.record_run_output("ambient", 23.5, unit="degC")
    scope.finalize()
    (ended,) = [e for e in recorder.events if isinstance(e, RunEnded)]
    assert ended.inputs == {"supply": 5.0}
    assert ended.outputs == {"ambient": 23.5}
    assert ended.input_units == {"supply": "V"}
    assert ended.output_units == {"ambient": "degC"}
