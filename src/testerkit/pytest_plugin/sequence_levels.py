"""Where a step sits in the sequences around it: the lists it is in, and what runs with it.

A sequence has three lists of steps: ``setup``, ``steps`` and ``cleanup``. A step of a called
sequence sits in the list of its own sequence and in the list of the call step that runs it,
and so on up to the run's own sequence. These levels let a run narrowed to some steps still run
the setup and cleanup steps of every sequence those steps are in.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

import pytest

from testerkit.models.sequence import Section


@dataclass(frozen=True)
class StepLevel:
    """Where a step sits in one of the sequences around it: the sequence's call path and
    iteration, the list it is in, and its name in that list."""

    path: str
    instance: tuple[int, ...]
    section: Section
    name: str

    @property
    def scope(self) -> tuple[str, tuple[int, ...]]:
        return (self.path, self.instance)


# One entry per sequence around the step, the run's own first.
STEP_LEVELS: pytest.StashKey[tuple[StepLevel, ...]] = pytest.StashKey()


def levels_of(item: pytest.Item) -> tuple[StepLevel, ...]:
    return item.stash.get(STEP_LEVELS, ())


def with_support(
    running: Iterable[int], levels: list[tuple[StepLevel, ...]], never: Iterable[int] = ()
) -> set[int]:
    """The steps (by position) that run when *running* do: those plus the setup and cleanup
    steps of every sequence they are in. A step in *never* is not added."""
    out, blocked = set(running), set(never)
    while True:
        scopes = {level.scope for i in out for level in levels[i]}
        more = {
            i
            for i, around in enumerate(levels)
            if i not in out
            and i not in blocked
            and any(level.section != "steps" and level.scope in scopes for level in around)
        }
        if not more:
            return out
        out |= more
