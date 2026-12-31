"""Each step in an export has its own outcome and end time (testerkit#318)."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from testerkit.data.events import RunStarted, StepEnded
from testerkit.data.exporters.json_exporter import JsonSubscriber
from testerkit.data.models import Measurement, Outcome, TestVector
from testerkit.data.subscribers._output_file import OutputFile
from testerkit.execution.harness import TestHarness
from testerkit.execution.run_scope import RunScope


class _Events(list):
    def emit(self, event: Any) -> None:
        self.append(event)


def _scope(events: _Events) -> RunScope:
    scope = RunScope(uut_serial=f"SN-{uuid4().hex[:8]}", station_definition="st")
    scope.event_log = events  # pyright: ignore[reportAttributeAccessIssue]
    return scope


def _step(
    scope: RunScope,
    name: str,
    index: int,
    outcome: Outcome,
    class_name: str,
    reading: str | None = None,
) -> None:
    scope.start_step(name, class_name=class_name, step_index=index)
    scope.log_measurement(Measurement(name=reading or name, value=1.0, outcome=outcome))
    step = scope.test_run.steps[-1]
    step.outcome = outcome
    scope.end_step()


def _started() -> tuple[_Events, RunScope]:
    events = _Events()
    scope = _scope(events)
    events.emit(
        RunStarted(
            session_id=scope.session_id,
            run_id=scope.test_run.run_id,
            station_definition="st",
            uut_serial_number="SN",
        )
    )
    return events, scope


def _class_run() -> _Events:
    """A class with a failed and then a passed test, as the pytest plugin records it."""
    events, scope = _started()
    scope.start_step("TestBoard", class_name="TestBoard", step_index=0)
    container = scope.test_run.steps[-1]
    vector = TestVector(index=0, params={"temp": 1})
    scope.begin_outer_vector(vector)
    _step(scope, "test_b", 1, Outcome.FAILED, "TestBoard")
    _step(scope, "test_c", 2, Outcome.PASSED, "TestBoard")
    container.outcome = Outcome.FAILED
    scope.end_outer_vector(vector)
    scope.end_step()
    return events


def _export(subscriber: Any, events: _Events, tmp_path: Path, suffix: str) -> Path:
    subscriber.open()
    for event in events:
        if isinstance(event, tuple(subscriber.event_types)):
            subscriber.on_event(event)
    subscriber.close()
    (path,) = tmp_path.rglob(f"*.{suffix}")
    return path


def _read_json(events: _Events, tmp_path: Path) -> dict[str, tuple[Any, Any]]:
    path = _export(JsonSubscriber(tmp_path), events, tmp_path, "json")
    steps = json.loads(path.read_text())["steps"]
    return {s["step_path"]: (s.get("outcome"), s.get("ended_at")) for s in steps}


def _read_hdf5(events: _Events, tmp_path: Path) -> dict[str, tuple[Any, Any]]:
    h5py = pytest.importorskip("h5py")
    from testerkit.data.exporters.hdf5 import Hdf5Subscriber

    path = _export(Hdf5Subscriber(tmp_path), events, tmp_path, "hdf5")
    found = {}
    with h5py.File(path, "r") as f:
        for step_path in {e.step_path for e in events if isinstance(e, StepEnded)}:
            attrs = f["steps"][step_path].attrs
            found[step_path] = (attrs.get("outcome"), attrs.get("ended_at"))
    return found


def _read_tdms(events: _Events, tmp_path: Path) -> dict[str, tuple[Any, Any]]:
    nptdms = pytest.importorskip("nptdms")
    from testerkit.data.exporters.tdms import TdmsSubscriber

    path = _export(TdmsSubscriber(tmp_path), events, tmp_path, "tdms")
    paths = {e.step_path.replace("/", "."): e.step_path for e in events if isinstance(e, StepEnded)}
    return {
        paths[g.name]: (g.properties.get("outcome"), g.properties.get("ended_at"))
        for g in nptdms.TdmsFile.read(path).groups()
    }


_FORMATS = pytest.mark.parametrize("read", [_read_json, _read_hdf5, _read_tdms])


def _check(
    found: dict[str, tuple[Any, Any]], events: _Events, expected: dict[str, str | None]
) -> None:
    """Each step has its outcome in *expected* and the time of its last recorded end."""
    ends = {e.step_path: e.occurred_at for e in events if isinstance(e, StepEnded)}
    assert {path: outcome for path, (outcome, _) in found.items()} == expected
    for path, (_, ended_at) in found.items():
        assert datetime.fromisoformat(ended_at) == ends[path], path


@_FORMATS
def test_class_has_its_own_outcome(read: Any, tmp_path: Path) -> None:
    events = _class_run()
    _check(
        read(events, tmp_path),
        events,
        {"TestBoard": "failed", "TestBoard/test_b": "failed", "TestBoard/test_c": "passed"},
    )


@_FORMATS
def test_swept_class_keeps_the_worst_pass(read: Any, tmp_path: Path) -> None:
    events, scope = _started()
    for index, outcome in enumerate((Outcome.FAILED, Outcome.PASSED)):
        scope.start_step("TestBoard", class_name="TestBoard", step_index=0)
        container = scope.test_run.steps[-1]
        vector = TestVector(index=index, params={"vin": 2 - index})
        scope.begin_outer_vector(vector)
        _step(scope, "test_b", 1, outcome, "TestBoard", reading=f"b{index}")
        container.outcome = outcome
        scope.end_outer_vector(vector)
        scope.end_step()
    _check(read(events, tmp_path), events, {"TestBoard": "failed", "TestBoard/test_b": "failed"})


@pytest.mark.parametrize(
    ("ends", "expected"),
    [
        # (vector, attempt, outcome), in the order pytest runs them.
        ([(0, 0, "failed"), (1, 0, "passed")], "failed"),
        ([(0, 0, "failed"), (0, 1, "passed")], "passed"),
        ([(0, 0, "failed"), (0, 1, "passed"), (1, 0, "passed")], "passed"),
        ([(0, 0, "failed"), (0, 1, "failed"), (1, 0, "passed")], "failed"),
        ([(0, 0, "passed"), (1, 0, "failed"), (1, 1, "failed")], "failed"),
    ],
    ids=["swept", "retried", "retried-first-vector", "retried-and-failed", "retried-last-vector"],
)
@_FORMATS
def test_swept_and_retried_test(
    read: Any, ends: list[tuple[int, int, str]], expected: str, tmp_path: Path
) -> None:
    events, scope = _started()
    for number, (index, attempt, outcome) in enumerate(ends):
        scope.start_step("test_a", step_index=0, step_retry=attempt)
        vector = TestVector(index=index, params={"vin": index})
        scope.begin_outer_vector(vector)
        scope.log_measurement(Measurement(name=f"a{number}", value=1.0, outcome=Outcome(outcome)))
        scope.test_run.steps[-1].outcome = Outcome(outcome)
        scope.end_outer_vector(vector)
        scope.end_step()
    _check(read(events, tmp_path), events, {"test_a": expected})


@_FORMATS
def test_step_without_an_outcome(read: Any, tmp_path: Path) -> None:
    events, scope = _started()
    scope.start_step("empty", step_index=0)
    scope.end_step()
    _check(read(events, tmp_path), events, {"empty": None})


def test_reading_after_a_test_belongs_to_the_class(tmp_path: Path) -> None:
    """As a per-test fixture records it: after the test's step has ended."""
    events, scope = _started()
    scope.start_step("TestBoard", class_name="TestBoard", step_index=0)
    for index, name in enumerate(("test_b", "test_c"), start=1):
        _step(scope, name, index, Outcome.PASSED, "TestBoard")
        scope.log_measurement(Measurement(name="after", value=1.0, outcome=Outcome.PASSED))
    scope.end_step()

    steps = json.loads(_export(JsonSubscriber(tmp_path), events, tmp_path, "json").read_text())[
        "steps"
    ]
    readings = {
        s["step_path"]: [m["name"] for v in s["vectors"] for m in v["measurements"]] for s in steps
    }
    assert readings == {
        "TestBoard": ["after", "after"],
        "TestBoard/test_b": ["test_b"],
        "TestBoard/test_c": ["test_c"],
    }
    h5py = pytest.importorskip("h5py")
    from testerkit.data.exporters.hdf5 import Hdf5Subscriber

    written: list[OutputFile] = []
    path = _export(Hdf5Subscriber(tmp_path, on_output=written.append), events, tmp_path, "hdf5")
    with h5py.File(path, "r") as f:
        assert list(f["steps/TestBoard/vectors/0/measurements"]) == ["after"]
    assert written[0].notes == (
        "after: only the last of 2 readings is in this file. CSV has them all.",
    )


def test_every_event_carries_the_index_of_its_own_step() -> None:
    """A step around another one keeps its number after the inner one has ended."""
    events = _Events()
    scope = _scope(events)
    scope.start_step("Outer", class_name="Outer", step_index=0)
    harness = TestHarness(session_id=scope.session_id, logger=scope)
    with harness.step("first"):
        with harness.step("inside"):
            pass
    _step(scope, "test_a", 5, Outcome.PASSED, "Outer")
    scope.log_measurement(Measurement(name="after", value=1.0, outcome=Outcome.PASSED))
    scope.end_step()
    with harness.step("next"):
        pass

    indices: dict[str, set[int]] = {}
    for event in events:
        indices.setdefault(event.step_name, set()).add(event.step_index)
    assert all(len(found) == 1 for found in indices.values()), indices
    # A number that no step was given is still the one after the last given out.
    assert indices["next"] == {6}
