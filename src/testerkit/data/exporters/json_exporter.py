"""JSON subscriber — stdlib, no extra dependencies.

EventSubscriber that accumulates all events and writes a structured
JSON file on close.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from testerkit.data._atomic import atomic_output
from testerkit.data._json_numbers import fits_int64, word_for
from testerkit.data.event_log import EventSubscriber
from testerkit.data.events import (
    MeasurementRecorded,
    RunEnded,
    RunStarted,
    StepEnded,
    StepStarted,
    VectorStarted,
)
from testerkit.data.exporters._helpers import (
    PlainStepOutputs,
    StepEnds,
    number_vectors,
)
from testerkit.data.measurement_text import bound_value
from testerkit.data.subscribers._output_file import OutputFile


def _jsonable(obj: Any) -> Any:
    """Coerce a value tree to valid-JSON-safe form before ``json.dumps``.

    Non-finite floats (``NaN``/``Inf`` are not valid JSON) become their words (Y243), and whole
    numbers outside 64 bits their digits (Y342);
    ``datetime`` / ``UUID`` / ``bytes`` / ``set`` — which can appear in the
    free-form ``inputs`` / ``outputs`` dicts — become
    strings/lists. Without this a NaN measurement emits invalid JSON and a
    datetime in an input raises ``TypeError`` mid-export.
    """
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else word_for(obj)
    if isinstance(obj, int):  # outside 64 bits it is text, as in all JSON that is sent
        return obj if fits_int64(obj) else str(obj)
    if isinstance(obj, dict):
        return {k: _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set, frozenset)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, UUID):
        return str(obj)
    if isinstance(obj, bytes):
        return obj.decode("utf-8", "replace")
    return obj


class JsonSubscriber(EventSubscriber):
    """EventSubscriber that writes a JSON file on close.

    Accumulates all events and builds a structured JSON document
    mirroring the TestRun hierarchy.
    """

    format_name = "json"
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
        self._step_starts: dict[int, StepStarted] = {}
        self._step_ends = StepEnds()
        self._plain = PlainStepOutputs()
        self._measurements: list[MeasurementRecorded] = []
        self._run_ended: RunEnded | None = None
        self._written = False

    def open(self) -> None:
        self._output_dir.mkdir(parents=True, exist_ok=True)

    def on_event(self, event: Any) -> None:
        if isinstance(event, RunStarted):
            self._run_started = event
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
            self._run_ended = event
            self._write()

    def close(self) -> None:
        if not self._written:
            self._write()

    def _write(self) -> None:
        if self._written:
            return
        self._written = True

        s = self._run_started
        if not s:
            return

        run_id = self._short_run_id(s.run_id)
        out_file = self._output_dir / f"{run_id}.json"

        # Build step hierarchy from events
        steps: list[dict[str, Any]] = []
        # Group measurements by step_index
        meas_by_step: dict[int, list[tuple[int, MeasurementRecorded]]] = {}
        for number, m in number_vectors(self._plain.fill(self._measurements)):
            meas_by_step.setdefault(m.step_index, []).append((number, m))
        unread: dict[int, list[dict[str, Any]]] = {}
        for step, number, retry, outputs in self._plain.without_readings(self._measurements):
            unread.setdefault(step, []).append(
                {
                    "index": number,
                    "measurements": [],
                    "observations": outputs,
                    "step_retry": retry,
                    "vector_retry": 0,
                }
            )

        all_indices = sorted(
            set(self._step_starts) | set(self._step_ends) | set(meas_by_step),
        )
        for idx in all_indices:
            ss = self._step_starts.get(idx)
            se = self._step_ends.get(idx)
            step_name = ss.step_name if ss else f"step_{idx}"

            # One vector for each number and attempt; a reading taken outside a test's
            # own loop stays apart from its vector 0.
            vec_meas: dict[tuple[int, bool, int, int], list[MeasurementRecorded]] = {}
            for number, m in meas_by_step.get(idx, []):
                key = (number, m.vector_index is not None, m.step_retry, m.vector_retry)
                vec_meas.setdefault(key, []).append(m)

            vectors: list[dict[str, Any]] = []
            for key in sorted(vec_meas):
                meas_list = vec_meas[key]
                measurements: list[dict[str, Any]] = []
                for m in meas_list:
                    md: dict[str, Any] = {
                        "name": m.measurement_name,
                        "value": m.value,
                    }
                    if m.unit:
                        md["unit"] = m.unit
                    if m.outcome:
                        md["outcome"] = m.outcome
                    if m.limit_low is not None:
                        md["limit_low"] = bound_value(m.limit_low)
                    if m.limit_high is not None:
                        md["limit_high"] = bound_value(m.limit_high)
                    if m.limit_nominal is not None:
                        md["limit_nominal"] = bound_value(m.limit_nominal)
                    if m.limit_comparator:
                        md["limit_comparator"] = m.limit_comparator
                    if m.characteristic:
                        md["characteristic"] = m.characteristic
                    if m.uut_pin:
                        md["uut_pin"] = m.uut_pin
                    if m.instrument_role:
                        md["instrument_role"] = m.instrument_role
                    measurements.append(md)

                vec_dict: dict[str, Any] = {
                    "index": key[0],
                    "measurements": measurements,
                }
                # The readings of one attempt of a vector share its conditions, which each
                # MeasurementRecorded event carries.
                first = meas_list[0]
                if first.inputs:
                    vec_dict["params"] = dict(first.inputs)
                if first.outputs:
                    vec_dict["observations"] = dict(first.outputs)
                vec_dict["step_retry"] = first.step_retry
                vec_dict["vector_retry"] = first.vector_retry
                vectors.append(vec_dict)

            if idx in unread:
                vectors = sorted(vectors + unread[idx], key=lambda v: v["index"])

            step_dict: dict[str, Any] = {
                "name": step_name,
                "vectors": vectors,
            }
            if se:
                step_dict["outcome"] = se.outcome
            if ss and ss.step_path:
                step_dict["step_path"] = ss.step_path
            if ss and ss.step_target:
                step_dict["step_target"] = ss.step_target
            if ss and ss.step_section:
                step_dict["step_section"] = ss.step_section
            if ss and ss.description:
                step_dict["description"] = ss.description
            if ss:
                step_dict["started_at"] = ss.occurred_at.isoformat()
            if se:
                step_dict["ended_at"] = se.ended_at.isoformat()
            steps.append(step_dict)

        data: dict[str, Any] = {
            "run_id": str(s.run_id) if s.run_id else None,
            "station_definition": s.station_definition,
            "uut": {
                "serial_number": s.uut_serial_number,
                "part_number": s.uut_part_number,
                "revision": s.uut_revision,
                "lot_number": s.uut_lot_number,
            },
            "project_name": s.project_name,
            "test_phase": s.test_phase,
            "run_rehearsal": s.run_rehearsal,
            "started_at": s.occurred_at.isoformat(),
            "outcome": self._run_ended.outcome if self._run_ended else "errored",
            "steps": steps,
        }
        if s.operator_id:
            data["operator_id"] = s.operator_id
        if s.operator_name:
            data["operator_name"] = s.operator_name
        if s.station_name:
            data["station_name"] = s.station_name
        if s.part_definition:
            data["part_definition"] = s.part_definition
        if self._run_ended is not None:
            if self._run_ended.inputs:
                data["run_inputs"] = dict(self._run_ended.inputs)
            if self._run_ended.outputs:
                data["run_outputs"] = dict(self._run_ended.outputs)

        with atomic_output(out_file) as partial:
            partial.write_text(json.dumps(_jsonable(data), indent=2) + "\n")

        if self._on_output:
            self._on_output(OutputFile(path=out_file, format="json", run_id=run_id))
