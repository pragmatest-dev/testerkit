"""CSV subscriber — stdlib, no extra dependencies.

EventSubscriber that accumulates MeasurementRecorded events and writes
one row per measurement as CSV on close, with all metadata denormalized.
"""

from __future__ import annotations

import csv
from collections.abc import Callable
from pathlib import Path
from typing import Any

from testerkit.data._atomic import atomic_output
from testerkit.data.event_log import EventSubscriber
from testerkit.data.events import (
    MeasurementRecorded,
    RunEnded,
    RunStarted,
    StepEnded,
    StepStarted,
    VectorStarted,
)
from testerkit.data.exporters._helpers import PlainStepOutputs
from testerkit.data.measurement_text import bound_value
from testerkit.data.subscribers._output_file import OutputFile

# Fixed columns written first (in this order), followed by any
# dynamic columns discovered across all rows.
_FIXED_COLUMNS = [
    "run_id",
    "step_name",
    "step_section",
    "step_index",
    "vector_index",
    "step_retry",
    "vector_retry",
    "measurement_name",
    "value",
    "unit",
    "limit_low",
    "limit_high",
    "limit_nominal",
    "limit_comparator",
    "outcome",
    "characteristic",
    "spec_ref",
    "uut_pin",
    "instrument_role",
    "uut_serial_number",
    "station_definition",
    "operator_id",
    "test_phase",
    "run_rehearsal",
    "step_target",
]


class CsvSubscriber(EventSubscriber):
    """EventSubscriber that writes CSV (one row per measurement) on close.

    Accumulates MeasurementRecorded events with RunStarted metadata,
    then writes a denormalized CSV with fixed + dynamic columns.
    """

    format_name = "csv"
    event_types: set[type] = {
        RunStarted,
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
        self._output_dir = output_dir
        self._on_output = on_output
        self._run_started: RunStarted | None = None
        self._run_ended: RunEnded | None = None
        self._measurements: list[MeasurementRecorded] = []
        # The section (setup, main or cleanup) each step path started in.
        self._sections: dict[str, str] = {}
        # The file and function of the test of each step, by ``step_index``.
        self._targets: dict[int, str] = {}
        self._plain = PlainStepOutputs()
        self._written = False

    def open(self) -> None:
        self._output_dir.mkdir(parents=True, exist_ok=True)

    def on_event(self, event: Any) -> None:
        if isinstance(event, RunStarted):
            self._run_started = event
        elif isinstance(event, StepStarted):
            if event.step_target:
                self._targets[event.step_index] = event.step_target
            if event.step_section:
                self._sections[event.step_path or event.step_name] = event.step_section
        elif isinstance(event, MeasurementRecorded):
            self._measurements.append(event)
        elif isinstance(event, (StepEnded, VectorStarted)):
            self._plain.add(event)
        elif isinstance(event, RunEnded):
            self._run_ended = event

    def close(self) -> None:
        if not self._written:
            self._write()

    def _write(self) -> None:
        if self._written:
            return
        self._written = True

        s = self._run_started
        if not s or not self._measurements:
            return

        run_id = self._short_run_id(s.run_id)
        out_file = self._output_dir / f"{run_id}.csv"

        # Build flat rows from measurement events + run metadata
        flat_rows: list[dict[str, Any]] = []
        extra_keys: list[str] = []
        seen: set[str] = set(_FIXED_COLUMNS)

        for m in self._plain.fill(self._measurements):
            row: dict[str, Any] = {
                "run_id": str(s.run_id) if s.run_id else "",
                "step_name": m.step_name,
                "step_section": self._sections.get(m.step_path or m.step_name, ""),
                "step_index": m.step_index,
                "vector_index": m.vector_index or 0,
                "step_retry": m.step_retry,
                "vector_retry": m.vector_retry,
                "measurement_name": m.measurement_name,
                "value": m.value,
                "unit": m.unit or "",
                "limit_low": bound_value(m.limit_low),
                "limit_high": bound_value(m.limit_high),
                "limit_nominal": bound_value(m.limit_nominal),
                "limit_comparator": m.limit_comparator or "",
                "outcome": m.outcome or "",
                "characteristic": m.characteristic or "",
                "spec_ref": m.spec_ref or "",
                "uut_pin": m.uut_pin or "",
                "instrument_role": m.instrument_role or "",
                "uut_serial_number": s.uut_serial_number,
                "station_definition": s.station_definition,
                "operator_id": s.operator_id or "",
                "test_phase": s.test_phase,
                "run_rehearsal": s.run_rehearsal,
                "step_target": self._targets.get(m.step_index, ""),
            }
            # Dynamic columns from inputs/outputs
            for k, v in m.inputs.items():
                key = f"input_{k}"
                row[key] = v
                if key not in seen:
                    seen.add(key)
                    extra_keys.append(key)
            for k, v in m.outputs.items():
                key = f"output_{k}"
                row[key] = v
                if key not in seen:
                    seen.add(key)
                    extra_keys.append(key)
            # The run's own recorded values, repeated on every row like the run metadata.
            run_values = self._run_ended
            if run_values is not None:
                for prefix, values in (
                    ("run_input_", run_values.inputs),
                    ("run_output_", run_values.outputs),
                ):
                    for k, v in values.items():
                        key = f"{prefix}{k}"
                        row[key] = v
                        if key not in seen:
                            seen.add(key)
                            extra_keys.append(key)

            flat_rows.append(row)

        # ``seen`` is seeded with _FIXED_COLUMNS; it only ever grows.
        fieldnames = _FIXED_COLUMNS + extra_keys

        with atomic_output(out_file) as partial, partial.open("w", newline="") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=fieldnames,
                extrasaction="ignore",
            )
            writer.writeheader()
            for row in flat_rows:
                clean: dict[str, Any] = {}
                for k, v in row.items():
                    if hasattr(v, "isoformat"):
                        clean[k] = v.isoformat()
                    elif v is None:
                        clean[k] = ""
                    else:
                        clean[k] = v
                writer.writerow(clean)

        if self._on_output:
            self._on_output(OutputFile(path=out_file, format="csv", run_id=run_id))
