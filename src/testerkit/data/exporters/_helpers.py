"""Shared helpers for ``EventSubscriber`` exporters.

Cross-format utilities for the per-format subscribers in this
package. Currently scoped to dynamic-column discovery — every
flat-row exporter (CSV, TDMS, HDF5) needs to walk a
``MeasurementRecorded`` sequence and collect the ordered set of
``inputs`` / ``outputs`` keys that appear anywhere in the run.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from datetime import datetime
from typing import Any

from pydantic import BaseModel

from testerkit.data.backends._event_accumulator import worst_outcome
from testerkit.data.events import StepEnded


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
        if last and end.retry > last[0].retry:
            last.clear()
        if not last or end.retry == last[0].retry:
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
