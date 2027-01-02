"""Shared helpers for ``EventSubscriber`` exporters.

Cross-format utilities for the per-format subscribers in this
package. Currently scoped to dynamic-column discovery — every
flat-row exporter (CSV, TDMS, HDF5) needs to walk a
``MeasurementRecorded`` sequence and collect the ordered set of
``inputs`` / ``outputs`` keys that appear anywhere in the run.
"""

from __future__ import annotations

from collections.abc import Hashable, Iterable, Iterator
from datetime import datetime
from typing import Any

from pydantic import BaseModel

from testerkit.data.backends._event_accumulator import worst_outcome
from testerkit.data.events import MeasurementRecorded, StepEnded, StepStarted, VectorStarted
from testerkit.data.step_names import with_files


def discover_dynamic_columns(
    measurements: Iterable[Any],
) -> tuple[list[str], list[str]]:
    """Return ordered, deduplicated ``(in_keys, out_keys)`` across the events.

    Walks each event's ``inputs`` and ``outputs`` dicts in arrival
    order and records each new key the first time it's seen.
    Insertion order is preserved so deterministic output formats
    (CSV column order, TDMS channel order) stay stable across runs
    of the same test.
    """
    in_keys: list[str] = []
    out_keys: list[str] = []
    in_seen: set[str] = set()
    out_seen: set[str] = set()
    for m in measurements:
        for k in m.inputs:
            if k not in in_seen:
                in_seen.add(k)
                in_keys.append(k)
        for k in m.outputs:
            if k not in out_seen:
                out_seen.add(k)
                out_keys.append(k)
    return in_keys, out_keys


def names_beside(given: Iterable[str], added: Iterable[str]) -> list[str]:
    """The names TesterKit gives in one place of a file, beside the *given* ones: each of
    *added* as it is, or with ``_2``, ``_3`` and so on where the name is taken.

    A name that another one of *added* would have by itself is taken, too, so that
    ``in_x_2`` is always the input ``x_2`` and never a second ``in_x``."""
    wanted = list(added)
    used = set(given)
    reserved = used | set(wanted)
    names = []
    for want in wanted:
        name, number = want, 1
        while name in (used if number == 1 else reserved):
            number += 1
            name = f"{want}_{number}"
        used.add(name)
        reserved.add(name)
        names.append(name)
    return names


def group_paths(starts: dict[int, StepStarted]) -> dict[int, str]:
    """The path of each step for a format that names its groups by it, by ``step_index``: with
    the file (its ``/`` written ``.``) where tests of two files share the path, so that each
    keeps a group of its own."""
    indices = sorted(starts)
    names = with_files(
        [
            (
                starts[i].step_path or starts[i].step_name,
                (starts[i].step_target or "").replace("/", "."),
            )
            for i in indices
        ]
    )
    return dict(zip(indices, names, strict=True))


def number_vectors(
    measurements: Iterable[MeasurementRecorded],
) -> list[tuple[int, MeasurementRecorded]]:
    """Give each reading the number of its vector in a JSON, HDF5 or MDF4 file.

    A test without a sweep of its own has no number other than 0, so the pass of the
    swept class around it is its vector. A test with its own sweep keeps its numbers,
    unless they start again in each pass, as those of a ``vectors`` loop do: then they
    count on through the passes.
    """
    readings = list(measurements)
    passes: dict[int, dict[int, set[int | None]]] = {}
    for m in readings:
        numbers = passes.setdefault(m.step_index, {})
        numbers.setdefault(m.vector_index or 0, set()).add(m.vector_outer_index)

    def number(m: MeasurementRecorded) -> int:
        own = passes[m.step_index]
        outer = m.vector_outer_index or 0
        if max(own) == 0:
            return outer
        if any(len(seen) > 1 for seen in own.values()):
            return outer * (max(own) + 1) + (m.vector_index or 0)
        return m.vector_index or 0

    return [(number(m), m) for m in readings]


class LastReadings:
    """The readings of a run that a format with one place for each can hold.

    A place is a name in a vector of a step. A reading taken again in the same place (a
    retry, a repeat) replaces the earlier one.
    """

    def __init__(self) -> None:
        self._last: dict[tuple[Hashable, int, str], MeasurementRecorded] = {}
        # (step, name) -> the step's path and the number of readings.
        self._taken: dict[tuple[Hashable, str], tuple[str, int]] = {}

    def add(self, step: Hashable, number: int, m: MeasurementRecorded) -> None:
        self._last[step, number, m.measurement_name] = m
        key = (step, m.measurement_name)
        count = self._taken.get(key, ("", 0))[1]
        self._taken[key] = (m.step_path or m.step_name, count + 1)

    def __iter__(self) -> Iterator[tuple[Hashable, int, MeasurementRecorded]]:
        for (step, number, _), m in self._last.items():
            yield step, number, m

    def left_out(self) -> tuple[str, ...]:
        """One line for each name of a step that had readings replaced."""
        kept: dict[tuple[Hashable, str], int] = {}
        for step, _, name in self._last:
            kept[step, name] = kept.get((step, name), 0) + 1
        names = [name for _, name in self._taken]
        lines = []
        for (step, name), (path, taken) in self._taken.items():
            if taken == kept[step, name]:
                continue
            label = f"{path}, {name}" if names.count(name) > 1 else name
            what = (
                f"only the last of {taken} readings is in this file"
                if kept[step, name] == 1
                else "only the last reading of each vector is in this file, "
                f"{kept[step, name]} of {taken} readings"
            )
            lines.append(f"{label}: {what}. CSV has them all.")
        return tuple(lines)


def vector_values(
    readings: Iterable[tuple[int, MeasurementRecorded]],
) -> dict[tuple[int, int], dict[str, Any]]:
    """The conditions and outputs of each vector, by (step number, vector number).

    A name has its value from the last attempt that set it, under ``input_<name>`` or
    ``output_<name>``. Within an attempt, the first value counts.
    """
    values: dict[tuple[int, int], dict[str, tuple[tuple[int, int], Any]]] = {}
    for number, m in readings:
        attempt = (m.step_retry, m.vector_retry)
        vector = values.setdefault((m.step_index, number), {})
        for prefix, pairs in (("input_", m.inputs), ("output_", m.outputs)):
            for name, value in pairs.items():
                held = vector.get(f"{prefix}{name}")
                if held is None or attempt > held[0]:
                    vector[f"{prefix}{name}"] = (attempt, value)
    return {
        key: {name: value for name, (_, value) in vector.items()} for key, vector in values.items()
    }


class PlainStepOutputs:
    """What was observed in the tests without conditions: it is on their step's own end.

    A step with vectors has its values on them. A value from such a step's end reaches
    only the readings the step took outside a vector.
    """

    def __init__(self) -> None:
        # (step number, pass of an enclosing sweep, attempt) -> name -> value
        self._outputs: dict[tuple[int, int | None, int], dict[str, Any]] = {}
        self._with_vectors: set[int] = set()

    def add(self, event: StepEnded | VectorStarted) -> None:
        if isinstance(event, VectorStarted):
            self._with_vectors.add(event.step_index)
        # A class or module has no values of its own: they are its tests'.
        elif event.outputs and event.step_type != "sequence":
            key = (event.step_index, event.vector_outer_index, event.step_retry)
            self._outputs.setdefault(key, {}).update(event.outputs)

    def fill(self, readings: Iterable[MeasurementRecorded]) -> list[MeasurementRecorded]:
        """The readings, each one taken outside a vector with its step's values."""
        filled: list[MeasurementRecorded] = []
        for m in readings:
            key = (m.step_index, m.vector_outer_index, m.step_retry)
            if m.vector_index is None and key in self._outputs:
                m = m.model_copy(update={"outputs": {**self._outputs[key], **m.outputs}})
            filled.append(m)
        return filled

    def without_readings(
        self, readings: Iterable[MeasurementRecorded]
    ) -> Iterator[tuple[int, int, int, dict[str, Any]]]:
        """(step number, vector number, attempt, values) of each step without vectors, and
        pass of a swept class, that took no reading: its last attempt."""
        read = {(m.step_index, m.vector_outer_index) for m in readings}
        last: dict[tuple[int, int | None], tuple[int, dict[str, Any]]] = {}
        for (step, outer, retry), outputs in sorted(self._outputs.items(), key=lambda i: i[0][2]):
            last[step, outer] = (retry, outputs)
        for (step, outer), (retry, outputs) in last.items():
            if step not in self._with_vectors and (step, outer) not in read:
                yield step, outer or 0, retry, outputs


class StepResult(BaseModel):
    """What the ends recorded under one step number come to."""

    outcome: str | None
    ended_at: datetime


class StepEnds:
    """The end events of a run's steps, combined by step number.

    A swept step ends once per vector, and a step in a swept class once per pass of the
    class, all under one number. Within a pass the last attempt replaces the earlier ones;
    the outcome is the worst of what is left, and the end time the last of all.
    """

    def __init__(self) -> None:
        # Step number -> pass of an enclosing sweep -> the ends of its last attempt.
        self._ends: dict[int, dict[int | None, list[StepEnded]]] = {}
        self._ended_at: dict[int, datetime] = {}

    def add(self, end: StepEnded) -> None:
        last = self._ends.setdefault(end.step_index, {}).setdefault(end.vector_outer_index, [])
        if last and end.step_retry > last[0].step_retry:
            last.clear()
        if not last or end.step_retry == last[0].step_retry:
            last.append(end)
        self._ended_at[end.step_index] = max(
            end.occurred_at, self._ended_at.get(end.step_index, end.occurred_at)
        )

    def get(self, step_index: int) -> StepResult | None:
        passes = self._ends.get(step_index)
        if passes is None:
            return None
        outcomes = [end.outcome for ends in passes.values() for end in ends if end.outcome]
        return StepResult(
            outcome=worst_outcome(outcomes, None), ended_at=self._ended_at[step_index]
        )

    def __iter__(self) -> Iterator[int]:
        return iter(self._ends)
