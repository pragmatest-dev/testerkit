"""HDF5 subscriber — h5py library.

EventSubscriber that accumulates events and writes HDF5 on close.

Hierarchical structure:
  / (root attrs: run metadata)
  ├── instruments/{role}  (group attrs from InstrumentConnected)
  └── steps/{step_path}/  (group attrs: step metadata)
      └── vectors/{idx}/  (group)
          └── measurements/{meas_name}  (scalar dataset, attrs)

A ``/`` in a measurement's name is a ``.`` there; the attribute ``name`` has the name as given.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

import h5py  # pyright: ignore[reportMissingImports]

from testerkit.data._atomic import atomic_output
from testerkit.data._json_numbers import fits_int64, spell_non_finite
from testerkit.data.backends._event_accumulator import fold_instrument_events
from testerkit.data.event_log import EventSubscriber
from testerkit.data.events import (
    InstrumentConnected,
    MeasurementRecorded,
    RunEnded,
    RunStarted,
    StepEnded,
    StepStarted,
    VectorStarted,
)
from testerkit.data.exporters._helpers import (
    LastReadings,
    PlainStepOutputs,
    StepEnds,
    group_paths,
    names_beside,
    number_vectors,
    vector_values,
)
from testerkit.data.subscribers._output_file import OutputFile

# Instrument attributes written when set (``resource_name`` is always written).
_INSTRUMENT_ATTRS = (
    "definition",
    "driver",
    "manufacturer",
    "model",
    "serial_number",
    "firmware",
    "cal_due",
)


def _h5_attr(val: Any) -> Any:
    """Coerce a free-form value to an h5py-storable attribute.

    h5py attributes accept scalars (int/float/str/bool/bytes); the
    ``inputs`` / ``outputs`` dicts are ``dict[str, Any]``,
    so a list/dict/datetime/UUID value would raise mid-export. Scalars pass
    through; everything else is JSON-encoded to a string. A whole number outside
    64 bits, which h5py can't store, is its digits.
    """
    if isinstance(val, int) and not fits_int64(val):
        return str(val)
    if isinstance(val, (int, float, str, bool, bytes)):
        return val
    return json.dumps(spell_non_finite(val), default=str)


def _dataset_names(measurement_names: Iterable[str]) -> dict[str, str]:
    """The dataset of each measurement, the same in every vector of the file.

    HDF5 reads a ``/`` as a folder and ``.`` as the folder itself, so a name with one of
    them is written another way, and never as the name of another measurement."""
    names = dict.fromkeys(measurement_names)
    odd = {n: n.replace("/", ".") for n in names if "/" in n}
    odd |= {n: "_" for n in names if n in ("", ".")}
    plain = [n for n in names if n not in odd]
    others = names_beside(plain, ("_" if v == "." else v for v in odd.values()))
    return {n: n for n in plain} | dict(zip(odd, others, strict=True))


# ── Event subscriber ────────────────────────────────────────────────


class Hdf5Subscriber(EventSubscriber):
    """EventSubscriber that writes HDF5 on close."""

    format_name = "hdf5"
    event_types: set[type] = {
        RunStarted,
        InstrumentConnected,
        StepStarted,
        VectorStarted,
        MeasurementRecorded,
        StepEnded,
        RunEnded,
    }

    def __init__(
        self,
        output_dir: Path,
        *,
        on_output: Callable[[OutputFile], None] | None = None,
    ) -> None:
        self._output_dir = output_dir / "exports" / "hdf5"
        self._on_output = on_output
        self._run_started: RunStarted | None = None
        self._instruments: list[InstrumentConnected] = []
        self._step_starts: dict[int, StepStarted] = {}
        self._step_ends = StepEnds()
        self._plain = PlainStepOutputs()
        self._measurements: list[MeasurementRecorded] = []
        self._written = False

    def open(self) -> None:
        self._output_dir.mkdir(parents=True, exist_ok=True)

    def on_event(self, event: Any) -> None:
        if isinstance(event, RunStarted):
            self._run_started = event
        elif isinstance(event, InstrumentConnected):
            self._instruments.append(event)
        elif isinstance(event, StepStarted):
            self._step_starts[event.step_index] = event
        elif isinstance(event, MeasurementRecorded):
            self._measurements.append(event)
        elif isinstance(event, VectorStarted):
            self._plain.add(event)
        elif isinstance(event, StepEnded):
            self._step_ends.add(event)
            self._plain.add(event)
        elif isinstance(event, RunEnded):
            self._write(outcome=event.outcome, run_inputs=event.inputs, run_outputs=event.outputs)

    def close(self) -> None:
        if not self._written:
            self._write()

    def _write(
        self,
        outcome: str | None = None,
        run_inputs: dict[str, Any] | None = None,
        run_outputs: dict[str, Any] | None = None,
    ) -> None:
        if self._written:
            return
        self._written = True

        s = self._run_started
        if not s:
            return

        run_id = self._short_run_id(s.run_id)
        out_file = self._output_dir / f"{run_id}.hdf5"

        with atomic_output(out_file) as partial, h5py.File(partial, "w") as f:
            # Root attrs from RunStarted
            f.attrs["run_id"] = str(s.run_id) if s.run_id else ""
            f.attrs["started_at"] = s.occurred_at.isoformat()
            f.attrs["outcome"] = outcome or "errored"
            f.attrs["station_definition"] = s.station_definition or ""
            f.attrs["project_name"] = s.project_name or ""
            f.attrs["test_phase"] = s.test_phase or ""
            f.attrs["run_rehearsal"] = bool(s.run_rehearsal)
            f.attrs["uut_serial_number"] = s.uut_serial_number
            if s.uut_part_number:
                f.attrs["uut_part_number"] = s.uut_part_number
            if s.uut_revision:
                f.attrs["uut_revision"] = s.uut_revision
            if s.uut_lot_number:
                f.attrs["uut_lot_number"] = s.uut_lot_number
            if s.station_name:
                f.attrs["station_name"] = s.station_name
            if s.operator_id:
                f.attrs["operator_id"] = s.operator_id
            if s.part_definition:
                f.attrs["part_definition"] = s.part_definition
            for prefix, values in (
                ("run_input_", run_inputs or {}),
                ("run_output_", run_outputs or {}),
            ):
                for key, val in values.items():
                    f.attrs[f"{prefix}{key}"] = _h5_attr(val)

            # Instruments
            if self._instruments:
                inst_grp = f.create_group("instruments")
                for inst in fold_instrument_events(self._instruments):
                    ig = inst_grp.create_group(inst["role"])
                    ig.attrs["resource_name"] = inst["resource_name"] or ""
                    for field in _INSTRUMENT_ATTRS:
                        if inst[field]:
                            ig.attrs[field] = inst[field]

            # Steps
            steps_grp = f.create_group("steps")

            # Create step groups
            step_h5: dict[int, h5py.Group] = {}
            paths = group_paths(self._step_starts)
            for idx in sorted(self._step_starts):
                ss = self._step_starts[idx]
                grp = steps_grp.require_group(paths[idx])
                grp.attrs["name"] = ss.step_name
                grp.attrs["step_index"] = idx
                grp.attrs["started_at"] = ss.occurred_at.isoformat()
                if ss.description:
                    grp.attrs["description"] = ss.description
                end = self._step_ends.get(idx)
                if end:
                    grp.attrs["ended_at"] = end.ended_at.isoformat()
                if end and end.outcome:
                    grp.attrs["outcome"] = end.outcome
                grp.create_group("vectors")
                step_h5[idx] = grp

            # Measurements → datasets
            numbered = number_vectors(self._plain.fill(self._measurements))
            values = vector_values(numbered)
            dataset_names = _dataset_names(m.measurement_name for m in self._measurements)
            readings = LastReadings()
            for number, m in numbered:
                grp = step_h5.get(m.step_index)
                if grp is not None:
                    readings.add(grp.name, number, m)

            for _, number, m in readings:
                grp = step_h5[m.step_index]
                vec_grp = grp.require_group(f"vectors/{number}")
                for attr_key, v in values[m.step_index, number].items():
                    if attr_key not in vec_grp.attrs:
                        vec_grp.attrs[attr_key] = _h5_attr(v)

                meas_grp = vec_grp.require_group("measurements")
                dataset = dataset_names[m.measurement_name]
                if m.value is not None:
                    ds = meas_grp.create_dataset(dataset, data=m.value)
                else:
                    ds = meas_grp.create_dataset(dataset, data=float("nan"))
                    ds.attrs["value_missing"] = True
                ds.attrs["name"] = m.measurement_name

                if m.unit:
                    ds.attrs["unit"] = m.unit
                if m.limit_comparator:
                    ds.attrs["limit_comparator"] = m.limit_comparator
                if m.limit_low is not None:
                    ds.attrs["limit_low"] = m.limit_low
                if m.limit_high is not None:
                    ds.attrs["limit_high"] = m.limit_high
                if m.limit_nominal is not None:
                    ds.attrs["limit_nominal"] = m.limit_nominal
                if m.outcome:
                    ds.attrs["outcome"] = m.outcome
                if m.characteristic:
                    ds.attrs["characteristic"] = m.characteristic
                if m.uut_pin:
                    ds.attrs["uut_pin"] = m.uut_pin
                if m.instrument_role:
                    ds.attrs["instrument_role"] = m.instrument_role

            for idx, number, _, outputs in self._plain.without_readings(self._measurements):
                grp = step_h5.get(idx)
                if grp is not None:
                    vec_grp = grp.require_group(f"vectors/{number}")
                    for name, v in outputs.items():
                        vec_grp.attrs[f"output_{name}"] = _h5_attr(v)

        if self._on_output:
            self._on_output(
                OutputFile(path=out_file, format="hdf5", run_id=run_id, notes=readings.left_out())
            )
