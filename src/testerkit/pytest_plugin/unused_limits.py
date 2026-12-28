"""Warn when a limit written on a step was never used (Y288).

A step is one definition: its vectors, retries and loop passes count together, so the answer
comes once the last of its items has ended. A step of which any item was skipped, not run or
stopped early says nothing.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from testerkit.config_errors import show_config_warning
from testerkit.execution._state import MeasurementNames, set_measurement_names


@dataclass
class _Step:
    """One step definition and what its items have asked for and measured so far."""

    where: str
    # Limit name -> the file it is written in.
    limits: dict[str, str]
    items: set[str] = field(default_factory=set)
    # Item -> whether its last attempt ran its body to the end.
    ended: dict[str, bool] = field(default_factory=dict)
    names: MeasurementNames = field(default_factory=MeasurementNames)
    warned: bool = False


_STEPS: pytest.StashKey[dict[tuple[str, str], _Step]] = pytest.StashKey()
_STEP: pytest.StashKey[_Step] = pytest.StashKey()
_BODY_ENDED: pytest.StashKey[bool] = pytest.StashKey()


def watch_step_limits(
    item: pytest.Item, definition: tuple[str, str], where: str, limits: Iterable[tuple[str, Path]]
) -> None:
    """Remember the limits written on *item*'s step, each with the file it stands in."""
    written = {name: _shown(item.config, file) for name, file in limits}
    if not written:
        return
    steps = item.config.stash.setdefault(_STEPS, {})
    step = steps.setdefault(definition, _Step(where, written))
    step.items.add(item.nodeid)
    item.stash[_STEP] = step


def start_item(item: pytest.Item) -> None:
    """Collect the names *item* asks for and measures, from its setup on."""
    step = item.stash.get(_STEP, None)
    set_measurement_names(None if step is None else step.names)
    item.stash[_BODY_ENDED] = False


def body_ended(item: pytest.Item, raised: bool) -> None:
    item.stash[_BODY_ENDED] = not raised


def end_item(item: pytest.Item) -> None:
    """After *item*'s teardown: warn once every item of its step has run to the end."""
    step = item.stash.get(_STEP, None)
    set_measurement_names(None)
    if step is None:
        return
    step.ended[item.nodeid] = item.stash.get(_BODY_ENDED, False)
    if step.warned or set(step.ended) < step.items or not all(step.ended.values()):
        return
    step.warned = True
    unused: dict[str, list[str]] = {}
    for name, file in step.limits.items():
        if name not in step.names.asked:
            unused.setdefault(file, []).append(name)
    measured = ", ".join(step.names.measured) or "nothing"
    for file, names in unused.items():
        listed = ", ".join(repr(name) for name in names)
        what = "limit for {} was" if len(names) == 1 else "limits for {} were"
        show_config_warning(
            f"{file}: step {step.where}: the {what.format(listed)} not used.\n"
            f"  Measured: {measured}"
        )


def _shown(config: pytest.Config, file: Path) -> str:
    """*file* as written from the project's root, where it is under it."""
    try:
        return file.resolve().relative_to(config.rootpath.resolve()).as_posix()
    except ValueError:
        return str(file)
