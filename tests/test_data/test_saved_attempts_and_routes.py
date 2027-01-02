"""An event file of 0.7, or of a development build, gives the answers of a new one (#466)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pyarrow as pa
import pyarrow.ipc as ipc
import pytest

from testerkit.data._event_json import read_event_json, write_event_json
from testerkit.data.backends._event_accumulator import EventAccumulator
from testerkit.data.event_log import read_event_file
from testerkit.data.events import (
    ALL_EVENTS,
    EventBase,
    InstrumentConnected,
    InstrumentDisconnected,
    InstrumentIdentityVerified,
    InstrumentReleased,
    InstrumentReserved,
    MeasurementRecorded,
    OutputRecorded,
    RouteClosed,
    RouteOpened,
    RunEnded,
    RunStarted,
    StepEnded,
    StepStarted,
    VectorEnded,
    VectorStarted,
)

_START = datetime(2026, 9, 26, 12, 0, tzinfo=UTC)
_RUN: dict[str, Any] = {
    "session_id": UUID(int=1),
    "run_id": UUID(int=2),
}
_MODELS = {cls.model_fields["event_type"].default: cls for cls in ALL_EVENTS}

_OLD_TYPES = {
    "step.started": "test.step_started",
    "step.ended": "test.step_ended",
    "vector.started": "test.vector_started",
    "vector.ended": "test.vector_ended",
    "measurement.recorded": "test.measurement",
    "output.recorded": "test.observation",
    "instrument.connected": "fixture.instrument_connected",
    "instrument.disconnected": "fixture.instrument_disconnected",
    "instrument.identity_verified": "fixture.identity_verified",
}


def _events() -> list[EventBase]:
    """A step whose second attempt passes, and a loop whose second vector needs two attempts."""
    plain = {**_RUN, "step_name": "a", "step_index": 0, "step_path": "a"}
    swept = {**_RUN, "step_name": "b", "step_index": 1, "step_path": "b"}
    route = {
        "session_id": _RUN["session_id"],
        "fixture_connection": "vout",
        "switch_role": "mux",
        "channels": ["ch1"],
    }
    events: list[EventBase] = []
    events += [
        RunStarted(**_RUN, station_hostname="bench"),
        InstrumentConnected(**_RUN, instrument_role="dmm", resource_name="R", connected=True),
        InstrumentReserved(**_RUN, instrument_role="dmm", resource_name="R", waited_seconds=0.5),
        InstrumentReleased(**_RUN, instrument_role="dmm", resource_name="R"),
        InstrumentDisconnected(**_RUN, instrument_role="dmm"),
        InstrumentIdentityVerified(
            session_id=_RUN["session_id"],
            instrument_role="dmm",
            expected={"serial_number": "A"},
            actual={"serial_number": "B"},
            matches=False,
        ),
    ]
    for attempt, outcome in enumerate(("failed", "passed")):
        events += [
            StepStarted(**plain, step_retry=attempt),
            RouteClosed(**route),
            MeasurementRecorded(
                **plain,
                step_retry=attempt,
                measurement_name="v",
                value=float(attempt),
                outcome=outcome,
            ),
            RouteOpened(**route),
            StepEnded(**plain, step_retry=attempt, outcome=outcome),
        ]
    events.append(StepStarted(**swept, step_retry=0))
    for index, attempt, outcome in ((0, 0, "passed"), (1, 0, "failed"), (1, 1, "passed")):
        vector = {**swept, "vector_index": index, "vector_retry": attempt}
        events += [
            VectorStarted(**vector, inputs={"vin": index}),
            MeasurementRecorded(
                **vector,
                inputs={"vin": index},
                measurement_name="w",
                value=10.0 + attempt,
                outcome=outcome,
            ),
            OutputRecorded(**vector, name="note", value=f"{index}-{attempt}"),
            VectorEnded(**vector, outcome=outcome),
        ]
    events += [
        StepEnded(**swept, step_retry=0, outcome="passed"),
        RunEnded(**_RUN, outcome="passed"),
    ]
    for number, event in enumerate(events):
        event.id = UUID(int=100 + number)
        event.occurred_at = _START + timedelta(seconds=number)
        if isinstance(event, MeasurementRecorded):
            event.measured_at = event.occurred_at
    return events


def _as_0_7(event: dict[str, Any]) -> dict[str, Any]:
    kind = event["event_type"]
    renames = {"fixture_connection": "connection_name", "measured_at": "measurement_timestamp"}
    renames["step_retry" if kind.startswith("step.") else "vector_retry"] = "retry"
    if kind.startswith("instrument."):
        renames["instrument_role"] = "role"
    old = {renames.get(name, name): value for name, value in event.items()}
    old["event_type"] = _OLD_TYPES.get(kind, kind)
    if kind == "instrument.reserved":
        old["waited_ms"] = old.pop("waited_seconds") * 1000
    if kind == "output.recorded":
        old.pop("step_retry")  # 0.7 did not write it
    for side in ("expected", "actual"):
        if kind == "instrument.identity_verified":
            old[side] = {"serial": old[side]["serial_number"]}
    return old


def _file(path: Path, events: list[dict[str, Any]], version: str) -> Path:
    table = pa.table(
        {
            "id": [str(e["id"]) for e in events],
            "event_type": [e["event_type"] for e in events],
            "json": [json.dumps(e) for e in events],
            "role": pa.array([e.get("role") for e in events], pa.string()),
            "instrument_role": pa.array([e.get("instrument_role") for e in events], pa.string()),
        },
        metadata={"schema_version": version, "event_catalog_version": version},
    )
    if version == "0.5":
        table = table.drop_columns(["role"])
    with pa.OSFile(str(path), "wb") as sink, ipc.new_stream(sink, table.schema) as writer:
        writer.write_table(table)
    return path


def _read(path: Path) -> list[EventBase]:
    table, complete = read_event_file(path)
    assert table is not None and complete
    saved = [read_event_json(text) for text in table.column("json").to_pylist()]
    assert table.column("event_type").to_pylist() == [e["event_type"] for e in saved]
    roles = [e.get("instrument_role") for e in saved]
    assert table.column("instrument_role").to_pylist() == roles
    assert "role" not in table.column_names
    return [_MODELS[e["event_type"]].model_validate(e) for e in saved]


def _answers(events: list[EventBase]) -> list[Any]:
    accumulator = EventAccumulator()
    for event in events:
        accumulator.on_event(event)
    return [
        accumulator.snapshot_run_row(),
        accumulator.snapshot_step_rows(),
        accumulator.snapshot_measurement_rows(),
    ]


@pytest.mark.parametrize("version", ["0.2", "0.3", "0.4"])
def test_an_earlier_event_file_gives_the_same_answers(tmp_path: Path, version: str) -> None:
    new = [json.loads(write_event_json(event)) for event in _events()]
    current = _read(_file(tmp_path / "new.arrow", new, "0.5"))
    earlier = _read(_file(tmp_path / "old.arrow", [_as_0_7(e) for e in new], version))

    outputs = [e for e in earlier if isinstance(e, OutputRecorded)]
    assert len(outputs) == 3 and {e.step_retry for e in outputs} == {None}
    assert [e.model_dump(exclude={"step_retry"}) for e in earlier] == [
        e.model_dump(exclude={"step_retry"}) for e in current
    ]
    dumped = [e.model_dump() for e in earlier]
    roles = [e["instrument_role"] for e in dumped if e["event_type"].startswith("instrument.")]
    assert roles == ["dmm"] * 5
    answers = _answers(current)
    assert _answers(earlier) == answers

    readings = [(m["measurement_name"], m["step_retry"], m["vector_retry"]) for m in answers[2]]
    assert readings == [("v", 0, None), ("v", 1, None), ("w", 0, 0), ("w", 0, 0), ("w", 0, 1)]
    assert [e.fixture_connection for e in earlier if isinstance(e, RouteClosed | RouteOpened)] == [
        "vout"
    ] * 4


@pytest.mark.parametrize(
    ("model", "old", "new"),
    [
        (StepStarted, "retry", "step_retry"),
        (StepEnded, "retry", "step_retry"),
        (VectorStarted, "retry", "vector_retry"),
        (VectorEnded, "retry", "vector_retry"),
        (MeasurementRecorded, "retry", "vector_retry"),
        (OutputRecorded, "retry", "vector_retry"),
        (InstrumentConnected, "role", "instrument_role"),
        (InstrumentDisconnected, "role", "instrument_role"),
        (InstrumentIdentityVerified, "role", "instrument_role"),
        (InstrumentReserved, "role", "instrument_role"),
        (InstrumentReleased, "role", "instrument_role"),
        (RouteClosed, "connection_name", "fixture_connection"),
        (RouteOpened, "connection_name", "fixture_connection"),
    ],
)
def test_an_event_refuses_the_old_field(model: type[EventBase], old: str, new: str) -> None:
    with pytest.raises(ValueError, match=f"has no '{old}'; it is now '{new}'"):
        model.model_validate({**_RUN, old: 1})
