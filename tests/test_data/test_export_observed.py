"""A value observed in a test without conditions is in the exports (#386).

Such a test has no vector: its values are on the end of its step, not on its readings.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from testerkit.data.events import (
    MeasurementRecorded,
    RunEnded,
    RunStarted,
    StepEnded,
    StepStarted,
)
from testerkit.data.exporters.csv_exporter import CsvSubscriber
from testerkit.data.exporters.json_exporter import JsonSubscriber
from testerkit.data.subscribers._base import get_subscriber_class


def _events() -> list:
    """``rail`` observes a value and takes a reading; ``id`` only observes one."""
    run: dict[str, Any] = {"session_id": uuid4(), "run_id": uuid4()}
    events: list = [RunStarted(**run, uut_serial_number="SN1", test_phase="development")]
    for index, (name, outputs) in enumerate([("rail", {"temp": 21}), ("id", {"fw": "a"})]):
        step: dict[str, Any] = {**run, "step_name": name, "step_index": index, "step_path": name}
        events.append(StepStarted(**step, step_type="test"))
        if name == "rail":
            events.append(MeasurementRecorded(**step, measurement_name="v", value=5.0))
        events.append(StepEnded(**step, step_type="test", outcome="done", outputs=outputs))
    events.append(RunEnded(**run, outcome="done"))
    return events


def _export(subscriber_class: type, out: Path, suffix: str) -> Path:
    subscriber = subscriber_class(out)
    subscriber.open()
    for event in _events():
        if type(event) in subscriber.event_types:
            subscriber.on_event(event)
    subscriber.close()
    [path] = out.rglob(f"*.{suffix}")
    return path


def test_csv(tmp_path: Path) -> None:
    # A step without a reading has no row to hold its value.
    with _export(CsvSubscriber, tmp_path, "csv").open() as f:
        [row] = csv.DictReader(f)
    assert row["output_temp"] == "21"


def test_json(tmp_path: Path) -> None:
    data = json.loads(_export(JsonSubscriber, tmp_path, "json").read_text())
    rail, only = (step["vectors"] for step in data["steps"])
    assert [v["observations"] for v in rail] == [{"temp": 21}]
    assert only == [
        {
            "index": 0,
            "measurements": [],
            "observations": {"fw": "a"},
            "step_retry": 0,
            "vector_retry": 0,
        }
    ]


def test_hdf5(tmp_path: Path) -> None:
    h5py = pytest.importorskip("h5py")
    subscriber = get_subscriber_class("hdf5")
    assert subscriber is not None
    with h5py.File(_export(subscriber, tmp_path, "hdf5"), "r") as f:
        assert f["steps/rail/vectors/0"].attrs["output_temp"] == 21
        assert f["steps/id/vectors/0"].attrs["output_fw"] == "a"


def test_tdms(tmp_path: Path) -> None:
    nptdms = pytest.importorskip("nptdms")
    subscriber = get_subscriber_class("tdms")
    assert subscriber is not None
    groups = nptdms.TdmsFile.read(_export(subscriber, tmp_path, "tdms"))
    assert list(groups["rail"]["out_temp"][:]) == [21]
    assert list(groups["id"]["out_fw"][:]) == ["a"]
