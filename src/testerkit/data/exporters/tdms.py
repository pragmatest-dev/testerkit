"""TDMS subscriber — npTDMS library (NI ecosystem).

EventSubscriber that accumulates events and writes TDMS on close.

3-level TDMS structure:
  Root (properties: run metadata from RunStarted)
  └── Group per step (flattened step_path with ".")
      Properties: step-level constants (name, outcome, description)
      └── Channels: rectangular dataframe per step
          - vector_index: int channel
          - in_{param}: input parameter channels
          - out_{obs}: output channels
          - {meas_name}: measurement value channels (props: limits/unit)
          - {meas_name}_outcome: outcome string channels

      A measurement keeps its name. Where that is the name of another channel in this
      list, the other one gets ``_2`` behind it, and its usual name as ``usual_name``.

Constants (station, UUT, operator) go in root/group properties.
Only per-vector-varying data becomes channels.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
from nptdms import (  # pyright: ignore[reportMissingImports]
    ChannelObject,
    GroupObject,
    RootObject,
    TdmsWriter,
)

from testerkit.data._atomic import atomic_output
from testerkit.data._json_numbers import fits_int64, spell_non_finite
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
    discover_dynamic_columns,
    group_paths,
    names_beside,
)
from testerkit.data.subscribers._output_file import OutputFile


def _group_name(step_path: str, step_name: str) -> str:
    """Build TDMS group name from step_path (flattened with '.')."""
    if step_path:
        return step_path.replace("/", ".")
    return step_name


def _column(values: list[Any]) -> np.ndarray:
    """An input or output channel: numbers, or text when a value isn't a number, or is a
    whole number outside 64 bits, which a float would round."""
    if not any(isinstance(v, int) and not fits_int64(v) for v in values):
        try:
            return np.array(
                [float("nan") if v is None else float(v) for v in values],
                dtype=np.float64,
            )
        except (TypeError, ValueError):
            pass
    return np.array([_text(v) for v in values])


def _text(value: Any) -> str:
    """One value of a text channel."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, int) and not fits_int64(value):
        return str(value)
    return json.dumps(spell_non_finite(value), default=str)


def _build_step_channels(
    grp_name: str,
    measurements: list[MeasurementRecorded],
    unread: list[dict[str, Any]],
) -> list[ChannelObject]:
    """Build rectangular channel arrays from measurements for one step.

    All channels in the group have equal length (one row per measurement
    event, then one for each of *unread*, the values observed in a test or
    pass that took no reading), forming a square dataframe.
    """
    if not measurements and not unread:
        return []

    # Discover all column names — inputs / outputs via shared helper,
    # measurement names locally (TDMS-specific channel layout).
    all_in_keys, all_out_keys = discover_dynamic_columns(measurements)
    all_out_keys = list(dict.fromkeys([*all_out_keys, *(k for o in unread for k in o)]))
    all_meas_names: list[str] = []
    meas_set: set[str] = set()
    for m in measurements:
        if m.measurement_name not in meas_set:
            meas_set.add(m.measurement_name)
            all_meas_names.append(m.measurement_name)

    n_rows = len(measurements) + len(unread)
    no_reading = [float("nan")] * len(unread)

    # Build column arrays
    vec_indices = np.zeros(n_rows, dtype=np.int32)
    meas_vals: dict[str, list[float]] = {n: [] for n in all_meas_names}
    meas_outcomes: dict[str, list[str]] = {n: [] for n in all_meas_names}

    for i, m in enumerate(measurements):
        vec_indices[i] = m.vector_index or 0

        for mname in all_meas_names:
            if mname == m.measurement_name:
                val = m.value if m.value is not None else float("nan")
                meas_vals[mname].append(val)
                meas_outcomes[mname].append(m.outcome or "")
            else:
                meas_vals[mname].append(float("nan"))
                meas_outcomes[mname].append("")

    channels: list[ChannelObject] = []

    added = [
        "vector_index",
        *(f"in_{k}" for k in all_in_keys),
        *(f"out_{k}" for k in all_out_keys),
        *(f"{n}_outcome" for n in all_meas_names),
    ]
    added_names = iter(zip(added, names_beside(all_meas_names, added), strict=True))

    def add(values: np.ndarray) -> None:
        """Append the next of the *added* channels."""
        usual, name = next(added_names)
        props = {"usual_name": usual} if name != usual else None
        channels.append(ChannelObject(grp_name, name, values, properties=props))

    add(vec_indices)

    for k in all_in_keys:
        values = _column([m.inputs.get(k) for m in measurements] + [None] * len(unread))
        add(values)

    for k in all_out_keys:
        values = _column([m.outputs.get(k) for m in measurements] + [o.get(k) for o in unread])
        add(values)

    # Find first measurement event per name for metadata
    first_meas: dict[str, MeasurementRecorded] = {}
    for m in measurements:
        if m.measurement_name not in first_meas:
            first_meas[m.measurement_name] = m

    for mname in all_meas_names:
        fm = first_meas[mname]
        props: dict[str, object] = {}
        if fm.unit:
            props["unit"] = fm.unit
        if fm.limit_comparator:
            props["limit_comparator"] = fm.limit_comparator
        if fm.limit_low is not None:
            props["limit_low"] = fm.limit_low
        if fm.limit_high is not None:
            props["limit_high"] = fm.limit_high
        if fm.limit_nominal is not None:
            props["limit_nominal"] = fm.limit_nominal

        channels.append(
            ChannelObject(
                grp_name,
                mname,
                np.array(meas_vals[mname] + no_reading, dtype=np.float64),
                properties=props if props else None,
            )
        )
        add(np.array(meas_outcomes[mname] + [""] * len(unread)))

    return channels


# ── Event subscriber ────────────────────────────────────────────────


class TdmsSubscriber(EventSubscriber):
    """EventSubscriber that writes NI TDMS on close."""

    format_name = "tdms"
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
        self._output_dir = output_dir / "exports" / "tdms"
        self._on_output = on_output
        self._run_started: RunStarted | None = None
        self._step_starts: dict[int, StepStarted] = {}
        self._step_ends = StepEnds()
        self._plain = PlainStepOutputs()
        # Measurements grouped by step_index
        self._meas_by_step: dict[int, list[MeasurementRecorded]] = {}
        self._written = False

    def open(self) -> None:
        self._output_dir.mkdir(parents=True, exist_ok=True)

    def on_event(self, event: Any) -> None:
        if isinstance(event, RunStarted):
            self._run_started = event
        elif isinstance(event, StepStarted):
            self._step_starts[event.step_index] = event
        elif isinstance(event, MeasurementRecorded):
            self._meas_by_step.setdefault(
                event.step_index,
                [],
            ).append(event)
        elif isinstance(event, VectorStarted):
            self._plain.add(event)
        elif isinstance(event, StepEnded):
            self._step_ends.add(event)
            self._plain.add(event)
        elif isinstance(event, RunEnded):
            self._write(outcome=event.outcome)

    def close(self) -> None:
        if not self._written:
            self._write()

    def _write(self, outcome: str | None = None) -> None:
        if self._written:
            return
        self._written = True

        s = self._run_started
        if not s:
            return

        run_id = self._short_run_id(s.run_id)
        out_file = self._output_dir / f"{run_id}.tdms"

        root_props: dict[str, object] = {
            "run_id": str(s.run_id) if s.run_id else "",
            "started_at": s.occurred_at.isoformat(),
            "outcome": outcome or "errored",
            "station_definition": s.station_definition or "",
            "project_name": s.project_name or "",
            "test_phase": s.test_phase or "",
            "run_rehearsal": bool(s.run_rehearsal),
            "uut_serial_number": s.uut_serial_number,
        }
        if s.uut_part_number:
            root_props["uut_part_number"] = s.uut_part_number
        if s.operator_id:
            root_props["operator_id"] = s.operator_id
        if s.station_name:
            root_props["station_name"] = s.station_name
        if s.station_hostname:
            root_props["station_hostname"] = s.station_hostname

        with atomic_output(out_file) as partial, TdmsWriter(partial) as writer:
            segments: list[RootObject | GroupObject | ChannelObject] = []
            segments.append(RootObject(properties=root_props))
            readings = [m for step in self._meas_by_step.values() for m in step]
            unread: dict[int, list[dict[str, Any]]] = {}
            for step, _, _, outputs in self._plain.without_readings(readings):
                unread.setdefault(step, []).append(outputs)

            all_indices = sorted(
                set(self._step_starts) | set(self._step_ends),
            )
            paths = group_paths(self._step_starts)
            for idx in all_indices:
                ss = self._step_starts.get(idx)
                se = self._step_ends.get(idx)
                step_name = ss.step_name if ss else f"step_{idx}"
                grp_name = _group_name(paths.get(idx, ""), step_name)

                grp_props: dict[str, object] = {
                    "step_name": step_name,
                }
                if se and se.outcome:
                    grp_props["outcome"] = se.outcome
                if ss and ss.description:
                    grp_props["description"] = ss.description
                if ss:
                    grp_props["started_at"] = ss.occurred_at.isoformat()
                if se:
                    grp_props["ended_at"] = se.ended_at.isoformat()

                segments.append(
                    GroupObject(grp_name, properties=grp_props),
                )
                step_meas = self._plain.fill(self._meas_by_step.get(idx, []))
                segments.extend(
                    _build_step_channels(grp_name, step_meas, unread.get(idx, [])),
                )

            writer.write_segment(segments)

        if self._on_output:
            self._on_output(OutputFile(path=out_file, format="tdms", run_id=run_id))
