"""Tests for HDF5 subscriber."""

from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

pytest.importorskip("h5py")
import h5py  # pyright: ignore[reportMissingImports]

from testerkit.data.events import InstrumentConnected, RunStarted
from testerkit.data.exporters.hdf5 import Hdf5Subscriber
from testerkit.data.models import TestRun
from tests.test_data.conftest import _replay_events


def _dataset(obj: object) -> h5py.Dataset:
    """Narrow h5py's Group|Dataset|Datatype union to a Dataset at read sites."""
    assert isinstance(obj, h5py.Dataset), f"expected Dataset, got {type(obj).__name__}"
    return obj


def _group(obj: object) -> h5py.Group:
    """Narrow h5py's Group|Dataset|Datatype union to a Group at read sites."""
    assert isinstance(obj, h5py.Group), f"expected Group, got {type(obj).__name__}"
    return obj


class TestHdf5Subscriber:
    """Test the event-driven subscriber path."""

    def _write_via_subscriber(
        self,
        test_run: TestRun,
        tmp_path: Path,
        replay: Callable[[TestRun, Any], None],
    ) -> Path:
        sub = Hdf5Subscriber(tmp_path)
        sub.open()
        replay(test_run, sub)
        sub.close()
        run_id = str(test_run.run_id)[:8]
        return tmp_path / "exports" / "hdf5" / f"{run_id}.hdf5"

    def test_creates_file(
        self,
        realistic_test_run: TestRun,
        tmp_path: Path,
        replay_events: Callable[[TestRun, Any], None],
    ):
        result = self._write_via_subscriber(
            realistic_test_run,
            tmp_path,
            replay_events,
        )
        assert result.exists()

    def test_root_attrs(
        self,
        realistic_test_run: TestRun,
        tmp_path: Path,
        replay_events: Callable[[TestRun, Any], None],
    ):
        result = self._write_via_subscriber(
            realistic_test_run,
            tmp_path,
            replay_events,
        )
        with h5py.File(result, "r") as f:
            assert f.attrs["station_definition"] == "station_alpha"
            assert f.attrs["uut_serial_number"] == "UUT-001"
            assert f.attrs["uut_part_number"] == "PN-200"
            assert f.attrs["test_phase"] == "qualification"
            assert f.attrs["operator_id"] == "OP-42"
            assert f.attrs["part_definition"] == "PROD-100"

    def test_run_inputs_and_outputs(
        self,
        realistic_test_run: TestRun,
        tmp_path: Path,
    ):
        result = self._write_via_subscriber(
            realistic_test_run,
            tmp_path,
            lambda run, sub: _replay_events(
                run, sub, run_inputs={"batch": "2026-Q1"}, run_outputs={"lab_temp": 25.0}
            ),
        )
        with h5py.File(result, "r") as f:
            assert f.attrs["run_input_batch"] == "2026-Q1"
            assert f.attrs["run_output_lab_temp"] == 25.0

    def test_step_hierarchy(
        self,
        realistic_test_run: TestRun,
        tmp_path: Path,
        replay_events: Callable[[TestRun, Any], None],
    ):
        result = self._write_via_subscriber(
            realistic_test_run,
            tmp_path,
            replay_events,
        )
        with h5py.File(result, "r") as f:
            assert "steps/power/output/voltage" in f
            grp = f["steps/power/output/voltage"]
            assert grp.attrs["name"] == "voltage_check"

    def test_measurement_values(
        self,
        realistic_test_run: TestRun,
        tmp_path: Path,
        replay_events: Callable[[TestRun, Any], None],
    ):
        result = self._write_via_subscriber(
            realistic_test_run,
            tmp_path,
            replay_events,
        )
        with h5py.File(result, "r") as f:
            vout = _dataset(f["steps/power/output/voltage/vectors/0/measurements/vout"])
            assert abs(float(vout[()]) - 3.30) < 0.01
            assert vout.attrs["unit"] == "V"
            assert vout.attrs["limit_comparator"] == "GELE"
            assert vout.attrs["limit_low"] == 3.0
            assert vout.attrs["limit_high"] == 3.6
            assert vout.attrs["outcome"] == "passed"
            assert vout.attrs["characteristic"] == "SPEC-001"
            assert vout.attrs["uut_pin"] == "VOUT"
            assert vout.attrs["instrument_role"] == "DMM_01"

    def test_inputs_as_vec_attrs(
        self,
        realistic_test_run: TestRun,
        tmp_path: Path,
        replay_events: Callable[[TestRun, Any], None],
    ):
        """Event inputs dict → vector group attrs."""
        result = self._write_via_subscriber(
            realistic_test_run,
            tmp_path,
            replay_events,
        )
        with h5py.File(result, "r") as f:
            vec0 = f["steps/power/output/voltage/vectors/0"]
            assert vec0.attrs["input_vin"] == 5.0
            assert vec0.attrs["input_load"] == 100.0

    def test_null_value_stored_as_nan(
        self,
        realistic_test_run: TestRun,
        tmp_path: Path,
        replay_events: Callable[[TestRun, Any], None],
    ):
        result = self._write_via_subscriber(
            realistic_test_run,
            tmp_path,
            replay_events,
        )
        with h5py.File(result, "r") as f:
            broken = _dataset(f["steps/power/protection/vectors/0/measurements/broken_sensor"])
            assert math.isnan(float(broken[()]))
            assert broken.attrs["value_missing"] == True  # noqa: E712

    def test_multiple_vectors(
        self,
        realistic_test_run: TestRun,
        tmp_path: Path,
        replay_events: Callable[[TestRun, Any], None],
    ):
        """Step with 2 vectors has both in the hierarchy."""
        result = self._write_via_subscriber(
            realistic_test_run,
            tmp_path,
            replay_events,
        )
        with h5py.File(result, "r") as f:
            vectors = _group(f["steps/power/output/voltage/vectors"])
            assert "0" in vectors
            assert "1" in vectors

    def test_nominal_comparator(
        self,
        realistic_test_run: TestRun,
        tmp_path: Path,
        replay_events: Callable[[TestRun, Any], None],
    ):
        """EQ comparator measurement stores nominal attr."""
        result = self._write_via_subscriber(
            realistic_test_run,
            tmp_path,
            replay_events,
        )
        with h5py.File(result, "r") as f:
            vref = f["steps/power/output/voltage/vectors/1/measurements/vref_eq"]
            assert vref.attrs["limit_comparator"] == "EQ"
            assert vref.attrs["limit_nominal"] == 1.25


def test_two_events_for_one_role_write_one_group(tmp_path: Path) -> None:
    """The declared and the real InstrumentConnected for a role fold into one group."""
    session_id, run_id = uuid4(), uuid4()
    sub = Hdf5Subscriber(tmp_path)
    sub.open()
    sub.on_event(
        RunStarted(
            session_id=session_id,
            run_id=run_id,
            station_definition="st1",
            uut_serial_number="SN001",
        )
    )
    for connected in (False, True):
        sub.on_event(
            InstrumentConnected(
                session_id=session_id,
                run_id=run_id,
                instrument_role="dmm",
                definition="acme_dmm",
                resource_name="GPIB0::22::INSTR",
                connected=connected,
            )
        )
    sub.close()
    out = tmp_path / "exports" / "hdf5" / f"{str(run_id)[:8]}.hdf5"
    with h5py.File(out, "r") as f:
        assert list(_group(f["instruments"]).keys()) == ["dmm"]
        assert _group(_group(f["instruments"])["dmm"]).attrs["definition"] == "acme_dmm"
