"""A measurement with any name exports to HDF5 and TDMS, and keeps its name (#411)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from testerkit.data.events import MeasurementRecorded, RunEnded, RunStarted, StepEnded, StepStarted
from testerkit.data.exporters._helpers import names_beside

AT = datetime(2027, 1, 2, 12, 0, tzinfo=UTC)


def _export(
    subscriber: Any, names: list[str], *, inputs: dict[str, Any] | None = None, vectors: int = 1
) -> Path:
    """A run of one step that takes a reading of each name: 1.0, 2.0 and so on."""
    ids: dict[str, Any] = {"session_id": uuid4(), "run_id": uuid4(), "occurred_at": AT}
    step: dict[str, Any] = {**ids, "step_name": "rail", "step_path": "rail", "step_index": 0}
    written: list[Path] = []
    sub = subscriber(on_output=lambda output: written.append(output.path))
    sub.open()
    sub.on_event(RunStarted(**ids, station_definition="bench", uut_serial_number="SN1"))
    sub.on_event(StepStarted(**step))
    for vector in range(vectors):
        for value, name in enumerate(names, 1):
            sub.on_event(
                MeasurementRecorded(
                    **step,
                    vector_index=vector,
                    measurement_name=name,
                    value=float(value),
                    outcome="passed",
                    inputs=inputs or {},
                )
            )
    sub.on_event(StepEnded(**step, outcome="passed"))
    sub.on_event(RunEnded(**ids, outcome="passed"))
    sub.close()
    return written[0]


def _hdf5(
    tmp_path: Path, names: list[str], *, vectors: int = 1
) -> list[dict[str, tuple[str, Any]]]:
    """The measurements of each vector: dataset -> (attribute ``name``, value)."""
    h5py = pytest.importorskip("h5py")
    from testerkit.data.exporters.hdf5 import Hdf5Subscriber

    out = _export(lambda **kw: Hdf5Subscriber(tmp_path, **kw), names, vectors=vectors)
    with h5py.File(out, "r") as f:
        return [
            {
                key: (dataset.attrs["name"], float(dataset[()]))
                for key, dataset in f[f"steps/rail/vectors/{v}/measurements"].items()
            }
            for v in range(vectors)
        ]


def _tdms(tmp_path: Path, names: list[str], **inputs: Any) -> Any:
    nptdms = pytest.importorskip("nptdms")
    from testerkit.data.exporters.tdms import TdmsSubscriber

    out = _export(lambda **kw: TdmsSubscriber(tmp_path, **kw), names, inputs=inputs)
    return nptdms.TdmsFile.read(out)["rail"]


def _usual_names(group: Any) -> dict[str, str]:
    return {
        c.name: c.properties["usual_name"] for c in group.channels() if "usual_name" in c.properties
    }


@pytest.mark.parametrize("names", [["a", "a/b"], ["a/b", "a"]])
def test_hdf5_takes_a_name_that_another_one_begins_with(tmp_path: Path, names: list[str]) -> None:
    (read,) = _hdf5(tmp_path, names)
    assert read == {n.replace("/", "."): (n, float(value)) for value, n in enumerate(names, 1)}


def test_hdf5_keeps_every_measurement_apart_by_the_same_name_in_each_vector(
    tmp_path: Path,
) -> None:
    names = ["a/b", "a.b", "a//b", "/a/b", ".", "/", "_", "b"]
    first, second = _hdf5(tmp_path, names, vectors=2)
    assert first == second
    assert sorted(first.values()) == sorted((n, float(v)) for v, n in enumerate(names, 1))
    # A name that HDF5 can hold is the dataset's own, whatever came before it.
    for plain in ("a.b", "_", "b"):
        assert first[plain][0] == plain


def test_tdms_gives_a_measurement_its_name_and_moves_the_outcome(tmp_path: Path) -> None:
    group = _tdms(tmp_path, ["w", "w_outcome"])
    assert group["w"][0] == 1.0
    assert group["w_outcome"][1] == 2.0
    assert list(group["w_outcome_2"][:]) == ["passed", ""]
    assert list(group["w_outcome_outcome"][:]) == ["", "passed"]
    assert _usual_names(group) == {"w_outcome_2": "w_outcome"}


def test_tdms_gives_a_measurement_its_name_and_moves_vector_index(tmp_path: Path) -> None:
    group = _tdms(tmp_path, ["vector_index"])
    assert list(group["vector_index"][:]) == [1.0]
    assert list(group["vector_index_2"][:]) == [0]
    assert _usual_names(group) == {"vector_index_2": "vector_index"}


def test_tdms_gives_a_measurement_its_name_and_moves_an_input(tmp_path: Path) -> None:
    group = _tdms(tmp_path, ["in_vin", "load"], vin=5, vin_2=7)
    assert group["in_vin"][0] == 1.0
    # in_vin_2 is the input vin_2, as in any other file.
    assert list(group["in_vin_2"][:]) == [7.0, 7.0]
    assert list(group["in_vin_3"][:]) == [5.0, 5.0]
    assert _usual_names(group) == {"in_vin_3": "in_vin"}


def test_tdms_channels_of_other_names_are_as_before(tmp_path: Path) -> None:
    group = _tdms(tmp_path, ["vout"], vin=5)
    assert [c.name for c in group.channels()] == ["vector_index", "in_vin", "vout", "vout_outcome"]
    assert _usual_names(group) == {}


def test_names_beside_numbers_only_a_taken_name() -> None:
    assert names_beside(["a"], ["b", "c"]) == ["b", "c"]
    assert names_beside(["a", "a_2"], ["a", "a"]) == ["a_3", "a_4"]
    assert names_beside(["a"], ["a", "a_2"]) == ["a_3", "a_2"]
