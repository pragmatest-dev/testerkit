"""MDF4 subscriber — asammdf library (ASAM automotive).

EventSubscriber that accumulates events and writes MDF4 on close.

Time-series oriented format:
  - Each step → channel group
  - Each measurement name → Signal with one sample per vector
  - Limits stored in Signal comments as XML fragments
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import numpy as np
from asammdf import MDF, Signal  # pyright: ignore[reportMissingImports]
from asammdf.blocks.utils import MdfException  # pyright: ignore[reportMissingImports]

from testerkit.data._atomic import atomic_output
from testerkit.data.event_log import EventSubscriber
from testerkit.data.events import (
    MeasurementRecorded,
    RunEnded,
    RunStarted,
    StepEnded,
    StepStarted,
)
from testerkit.data.exporters._helpers import LastReadings, number_vectors
from testerkit.data.subscribers._output_file import OutputFile


def _build_comment(
    meas_name: str,
    unit: str | None,
    comparator: str | None,
    low: float | None,
    high: float | None,
    nominal: float | None,
) -> str:
    """Build XML comment fragment with limit metadata."""
    parts = [f'<measurement name="{meas_name}">']
    if unit:
        parts.append(f"  <unit>{unit}</unit>")
    if comparator:
        parts.append(f"  <comparator>{comparator}</comparator>")
    if low is not None:
        parts.append(f"  <limit_low>{low}</limit_low>")
    if high is not None:
        parts.append(f"  <limit_high>{high}</limit_high>")
    if nominal is not None:
        parts.append(f"  <nominal>{nominal}</nominal>")
    parts.append("</measurement>")
    return "\n".join(parts)


def _signals_from_measurements(
    measurements: list[tuple[int, MeasurementRecorded]],
) -> list[Signal]:
    """Build Signals from the readings of a step, each with the number of its vector.

    Groups measurements by name. Each name becomes one Signal with
    one sample per vector, and the unit and limits of its first vector.
    """
    # Collect data per measurement name
    by_name: dict[str, dict[int, MeasurementRecorded]] = {}
    for vec_idx, m in measurements:
        by_name.setdefault(m.measurement_name, {})[vec_idx] = m

    meas_data: dict[str, dict[int, float]] = {}
    meas_meta: dict[str, dict[str, Any]] = {}
    max_vec = 0

    for mname, vectors in by_name.items():
        first = next(iter(vectors.values()))
        meas_meta[mname] = {
            "unit": first.unit if isinstance(first.unit, str) else None,
            "limit_comparator": first.limit_comparator,
            "limit_low": first.limit_low,
            "limit_high": first.limit_high,
            "limit_nominal": first.limit_nominal,
        }
        meas_data[mname] = {
            vec_idx: m.value if m.value is not None else float("nan")
            for vec_idx, m in vectors.items()
        }
        max_vec = max(max_vec, *vectors)

    if not meas_data:
        return []

    n_vectors = max_vec + 1
    timestamps = np.arange(n_vectors, dtype=np.float64)

    signals: list[Signal] = []
    for mname, vec_vals in meas_data.items():
        samples = np.full(n_vectors, float("nan"), dtype=np.float64)
        for vi, val in vec_vals.items():
            samples[vi] = val

        meta = meas_meta[mname]
        comment = _build_comment(
            mname,
            meta["unit"],
            meta["limit_comparator"],
            meta["limit_low"],
            meta["limit_high"],
            meta["limit_nominal"],
        )
        signals.append(
            Signal(
                samples=samples,
                timestamps=timestamps,
                name=mname,
                unit=meta["unit"] or "",
                comment=comment,
            )
        )

    return signals


# Characters that XML 1.0 has no way to hold, such as the GS1 separator of a serial number.
_NOT_IN_XML = re.compile("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


def _xml_text(value: str) -> str:
    """Write the characters XML cannot hold as visible text, such as \\x1d."""
    return _NOT_IN_XML.sub(lambda m: m[0].encode("unicode_escape").decode("ascii"), value)


def _header_comment(properties: dict[str, str]) -> str:
    """Build the file's header comment, with the unit and the run as common properties."""
    root = ElementTree.Element("HDcomment")
    ElementTree.SubElement(root, "TX")
    common = ElementTree.SubElement(root, "common_properties")
    for name, value in properties.items():
        ElementTree.SubElement(common, "e", name=name).text = _xml_text(value)
    return ElementTree.tostring(root, encoding="unicode")


# ── Event subscriber ────────────────────────────────────────────────


class Mdf4Subscriber(EventSubscriber):
    """EventSubscriber that writes ASAM MDF4 on close."""

    format_name = "mdf4"
    write_errors = (MdfException,)
    event_types: set[type] = {
        RunStarted,
        StepStarted,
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
        self._output_dir = output_dir / "exports" / "mdf4"
        self._on_output = on_output
        self._run_started: RunStarted | None = None
        self._step_starts: dict[int, StepStarted] = {}
        self._step_ends: dict[int, StepEnded] = {}
        self._meas_by_step: dict[int, list[MeasurementRecorded]] = {}
        self._outcome: str | None = None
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
        elif isinstance(event, StepEnded):
            self._step_ends[event.step_index] = event
        elif isinstance(event, RunEnded):
            self._outcome = event.outcome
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

        mdf = MDF()
        properties = {
            "run_id": str(s.run_id) if s.run_id else "",
            "started_at": s.occurred_at.isoformat(),
            "outcome": self._outcome or "errored",
            "uut_serial_number": s.uut_serial_number,
        }
        if s.uut_part_number:
            properties["uut_part_number"] = s.uut_part_number
        mdf.header.comment = _header_comment(properties)
        mdf.header.start_time = s.occurred_at

        all_indices = sorted(
            set(self._step_starts) | set(self._meas_by_step),
        )
        readings = LastReadings()
        by_step: dict[int, list[tuple[int, MeasurementRecorded]]] = {}
        for idx in all_indices:
            for number, m in number_vectors(self._meas_by_step.get(idx, [])):
                readings.add(idx, number, m)
        for _, number, m in readings:
            by_step.setdefault(m.step_index, []).append((number, m))

        for idx in all_indices:
            step_meas = by_step.get(idx, [])
            if not step_meas:
                continue

            signals = _signals_from_measurements(step_meas)
            if not signals:
                continue

            ss = self._step_starts.get(idx)
            comment = ss.step_name if ss else f"step_{idx}"
            mdf.append(signals, comment=comment)

        run_id = self._short_run_id(s.run_id)
        out_file = self._output_dir / f"{run_id}.mf4"
        with atomic_output(out_file) as partial:
            mdf.save(partial, overwrite=True)

        if self._on_output:
            self._on_output(
                OutputFile(path=out_file, format="mdf4", run_id=run_id, notes=readings.left_out())
            )
