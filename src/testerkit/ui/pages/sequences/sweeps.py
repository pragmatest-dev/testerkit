"""The sweeps of a step and of the whole sequence. No UI code here."""

from __future__ import annotations

import math
import re
from collections.abc import Sequence as Listed
from typing import TYPE_CHECKING, Any

from testerkit.editing import Edit
from testerkit.execution.sequence import StepVectors, without_names
from testerkit.ui.editor.sweeps import SweepEdits, SweepPlace, Swept, swept
from testerkit.ui.editor.values import as_map, count_text
from testerkit.ui.pages.sequences import params

if TYPE_CHECKING:
    from testerkit.ui.pages.sequences.editor_data import Sequence


def headline(
    count: StepVectors | None, *, own: int, pending: bool = False, broken: bool = False
) -> tuple[str, str]:
    """The vector count in all, and how it comes about. ``own`` is the number of the item's
    own loops, the innermost of the counted ones; the others are passes."""
    if pending:
        return "counting vectors", ""
    if broken:
        return "counted once the problem is corrected", ""
    if count is None or count.total is None:
        return "not counted", ""
    said = count_text(count.total, "vector")
    if count.terms:
        terms = (
            f"{term.count} ({', '.join(f'{k}={v}' for k, v in term.outer.items())})"
            for term in count.terms
        )
        return said, f"= {' + '.join(terms)}"
    inner = count.levels[len(count.levels) - own :]
    factors = " × ".join(str(level.count) for level in inner)
    if len(count.levels) > len(inner):
        return said, f"= {passes([count], len(count.levels) - len(inner))} passes × {factors}"
    return said, f"= {factors}" if len(inner) > 1 else ""


def passes(counts: Listed[StepVectors], loops: int) -> int | None:
    """How often the whole sequence runs, from the outer ``loops`` of any step's count."""
    for count in counts:
        if count.total is not None and len(count.levels) >= loops:
            return math.prod(level.count or 0 for level in count.levels[:loops])
    return None


def step_lines(text: str, name: str) -> range:
    """The lines (from 0) a file's text spends on one step."""
    lines = text.splitlines()
    wanted = rf"(?:^\s*(?:-\s*)?|[{{,]\s*)name:\s*[\"']?{re.escape(name)}[\"']?\s*(?:[,}}#]|$)"
    found = next((i for i, line in enumerate(lines) if re.search(wanted, line)), None)
    if found is None:
        return range(0)
    start = found
    while start and not lines[start].lstrip().startswith("- "):
        start -= 1
    depth = len(lines[start]) - len(lines[start].lstrip())
    end = start + 1
    while end < len(lines):
        stripped = lines[end].lstrip()
        if stripped and len(lines[end]) - len(stripped) <= depth:
            break
        end += 1
    return range(start, end)


def place(sequence: Sequence, step: str | None) -> SweepPlace:
    """Where the sweeps of a step, or of the whole sequence, are. A step that states none has
    those of its test's code."""
    if step is None:
        return SweepPlace((), sequence.all)
    held = sequence.steps[step]
    code = sequence.layers(held) if "sequence" not in held else None
    given = {n for n, v in as_map(held.get("params")).items() if v is not None}
    unread = code is not None and "sweeps" in code.unread  # testerkit_sweeps, not parametrize
    # loops read from some of the markers are not shown as all of them
    read = without_names(code.sweeps, given) if code and not unread else []
    return SweepPlace(sequence.paths[step], held, [dict(e.root) for e in read], unread=unread)


def loops(sequence: Sequence, step: str | None) -> list[list[Swept]]:
    """The loops of a step, or of the whole sequence, outermost first."""
    layers = place(sequence, step).layers
    return [[swept(str(name), found) for name, found in layer.items()] for layer in layers]


def first_values(sequence: Sequence, step: str | None, name: str) -> list[Any]:
    """The values a new sweep of the name starts with: the one value it has now."""
    declared = as_map(sequence.all.get("params"))
    if step is None:
        value = declared.get(name)
    else:
        written = as_map(sequence.steps[step].get("params"))
        value = written.get(name)
        link = as_map(value)
        if set(link) == {"param"}:
            value = declared.get(link["param"])
        if value is None:
            value = params.default_of(sequence, step, name)
    return [] if value is None else [value]


class SequenceSweepEdits(SweepEdits):
    """The changes to the sweeps of one sequence."""

    sequence: Sequence

    def sweep_place(self, item: str | None) -> SweepPlace:
        return place(self.sequence, item)

    def sweep_comments(self, item: str | None) -> list[str]:
        text = self.ws.text(self.kind, self.id).splitlines()
        lines = step_lines("\n".join(text), item) if item else range(len(text))
        found = (re.search(r"(?:^|\s)#\s*(.+?)\s*$", text[i]) for i in lines)
        return [match[1] for match in found if match]

    def sweep_first(self, item: str | None, name: str) -> list[Any]:
        return first_values(self.sequence, item, name)

    def sweep_beside(
        self, item: str | None, name: str, values: list[Any] | None
    ) -> tuple[list[Edit], str]:
        if item is None:
            # a sweep of the whole sequence loops over a declared param
            declared = self.own.get("params")
            first = values if values is not None else first_values(self.sequence, None, name)
            if name in as_map(declared) or not first:
                return [], ""
            path = ("params", name) if isinstance(declared, dict) else ("params",)
            value = first[0] if isinstance(declared, dict) else {name: first[0]}
            return [self._set(path, value)], ""
        if values is not None:
            return [], ""
        # the sweep wins over a fixed value, so the value goes
        held = as_map(self.sequence.steps[item].get("params"))
        if name not in held:
            return [], ""
        where = (*self.sequence.paths[item], "params")
        removed = self._remove(where if len(held) == 1 else (*where, name))
        return [removed], f". Its value {params.shown_value(held[name])} is removed"
