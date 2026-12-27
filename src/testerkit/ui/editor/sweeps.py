"""The loops of a ``sweeps:`` list, for any editor that changes one. No UI code here.

A ``sweeps:`` list holds one loop in each item, the outermost first, and the names of one item
change together. A name's values are a list, a generator (``{linear: {...}}``) or a
``{param: name}`` that stands for the whole list.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict

from testerkit.config_errors import ConfigError
from testerkit.editing import Edit
from testerkit.store import UnwritableChangeError
from testerkit.ui.editor.changes import FileEditor
from testerkit.ui.editor.values import (
    Refused,
    as_map,
    as_typed,
    count_text,
    number,
    typed,
    typed_items,
)
from testerkit.utils.generators import GENERATOR_ARGUMENTS, GENERATORS, generate

Layers = list[dict[str, Any]]
WAYS = {"list": "List", "linear": "Linear", "logarithmic": "Log", "repeat": "Repeat"}
"""The ways to give a name's values, as the file writes them and as the page calls them."""

_REFERENCE = re.compile(r"\{\s*(param|output)\s*:\s*([A-Za-z_]\w*)\s*\}")


def reference(text: str) -> dict[str, str] | None:
    """A typed ``{param: name}`` or ``{output: step}``; ``None`` for anything else."""
    found = _REFERENCE.fullmatch(text.strip())
    return {found[1]: found[2]} if found else None


def list_items(text: str) -> list[Any]:
    """The values typed into a list, or pasted as a row or a column of a spreadsheet."""
    return [reference(item) or typed(item) for item in typed_items(text)]


def item_text(value: Any) -> str:
    return as_typed(value)


def value_text(value: Any) -> str:
    """A value as it is read in a line of values: a number with up to six digits."""
    if isinstance(value, float):
        value = float(f"{value:.6g}")
        return item_text(int(value) if value.is_integer() else value)
    return item_text(value)


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _has_reference(value: Any) -> bool:
    if isinstance(value, dict):
        return "param" in value or any(_has_reference(item) for item in value.values())
    return isinstance(value, list) and any(_has_reference(item) for item in value)


class Swept(BaseModel):
    """One swept name and how its values are given."""

    model_config = ConfigDict(frozen=True)

    name: str
    way: str = ""
    """A key of :data:`WAYS`; empty for values only the file states, such as
    ``{param: name}`` for the whole list."""
    values: list[Any] | None = None
    """The values that come out; ``None`` when they cannot be told from the file."""
    text: str = ""
    """What the field of a list holds."""
    args: dict[str, str] = {}
    """The arguments of a generator, as they can be typed."""
    problem: str = ""
    """Why the generator makes no values."""
    fixes: list[tuple[str, str]] = []
    """The argument and value that would make it, from the message's own numbers."""


def swept(name: str, written: Any) -> Swept:
    """A name's values as a file states them."""
    if isinstance(written, list):
        text = ", ".join(item_text(item) for item in written)
        return Swept(name=name, way="list", values=written, text=text)
    way = next(iter(written), "") if isinstance(written, dict) and len(written) == 1 else ""
    if way not in GENERATORS or not isinstance(written[way], dict):
        return Swept(name=name, text=item_text(written))
    args = written[way]
    found: dict[str, Any] = {
        "args": {key: item_text(value) for key, value in args.items()},
        "text": item_text(written),
    }
    if not _has_reference(args):
        try:
            found["values"] = generate(way, args)
        except ConfigError as exc:
            said = exc.problem[:1].upper() + exc.problem[1:]
            found["problem"] = said
            found["fixes"] = re.findall(r"\b(step|stop) (-?[\d.]+)", exc.fix or "")
    return Swept(name=name, way=way, **found)


def convert(written: Any, way: str) -> tuple[Any, list[str]]:
    """``written`` given another way: what is kept of start, stop and count, and the rest
    that was dropped, in words."""
    was = swept("", written)
    if was.way == way:
        return written, []
    values = was.values
    if way == "list":
        return (list(values), []) if values is not None else ([], [was.text])
    old = dict(written[was.way]) if was.way in GENERATORS else {}
    numbers = [value for value in values or [] if _is_number(value)]
    start = old.get("start", old.get("value", numbers[0] if numbers else None))
    stop = old.get("stop", numbers[-1] if len(numbers) > 1 else None)
    count = old.get("count") or (len(values) if values and len(values) > 1 else None)
    new: dict[str, Any]
    if way == "repeat":
        if start is None and values:
            start = values[0]
        new = {"value": start, "count": count or 10}
    else:
        if way == "logarithmic":
            start, stop = (
                None if v is not None and _is_number(v) and v <= 0 else v for v in (start, stop)
            )
        new = {"start": start, "stop": stop, "count": count or 5}
    new = {key: value for key, value in new.items() if value is not None}
    made = {way: new}
    return made, _dropped(was, old, swept("", made))


def _dropped(was: Swept, old: dict[str, Any], now: Swept) -> list[str]:
    """What of the values as they ``was`` given the new way does not hold."""
    if old:  # a generator: its arguments, those a list of values replaces aside
        kept = {"start", "value"} if "value" in now.args else set(now.args)
        if "value" in old:
            kept |= {"value"} if "start" in now.args else set()
        lost = [f"{key} {item_text(value)}" for key, value in old.items() if key not in kept]
        return lost
    values = now.values or []
    missing = [value for value in was.values or [] if value not in values]
    if not missing:
        return []
    if "start" not in now.args and any(_is_number(v) and v <= 0 for v in missing[:1]):
        return [f"start {value_text(missing[0])}"]
    word = "value" if len(missing) == 1 else "values"
    return [f"the {word} {', '.join(value_text(value) for value in missing)}"]


def layer_of(layers: Layers, name: str) -> int:
    """The index of the loop that holds the name."""
    for index, layer in enumerate(layers):
        if name in layer:
            return index
    raise Refused(f"{name} is not swept.")


class SweepPlace:
    """Where the sweeps of one item are: the path of the item in the file, what the item
    states, and the loops that hold while it states none (those of the test's code)."""

    def __init__(
        self,
        path: tuple[str | int, ...],
        own: dict[str, Any],
        fallback: Layers | None = None,
        *,
        unread: bool = False,
    ) -> None:
        self.path, self.own, self.fallback = path, own, fallback or []
        self.unread = unread  # whether code that cannot be read may give loops
        self.stated = "sweeps" in own
        held = own.get("sweeps") if self.stated else self.fallback
        self.layers: Layers = copy.deepcopy([as_map(layer) for layer in held or []])


class SweepEdits(FileEditor):
    """The changes to the sweeps of one file. An editor says where an item's sweeps are, and
    what else a change of them takes along."""

    def sweep_place(self, item: str | None) -> SweepPlace:
        raise NotImplementedError

    def sweep_first(self, item: str | None, name: str) -> list[Any]:
        """The values a new sweep of the name starts with."""
        raise NotImplementedError

    def sweep_beside(
        self, item: str | None, name: str, values: list[Any] | None
    ) -> tuple[list[Edit], str]:
        """What a sweep of the name takes along, and what to say of it. ``values`` is what
        it now runs over, ``None`` for a sweep that is being made."""
        return [], ""

    def _sweep_write(
        self,
        place: SweepPlace,
        layers: Layers,
        fine: Sequence[Edit],
        label: str,
        more: Sequence[Edit],
    ) -> None:
        """Make the file's loops ``layers``: with the edits ``fine`` where the item states its
        sweeps, so comments stay, else by writing the list."""
        path = (*place.path, "sweeps")
        if layers:
            edits = list(fine) if place.stated else [self._set(path, layers)]
        elif place.fallback or place.unread:
            edits = [self._set(path, [])]  # or the loops of the code would come back
        else:
            edits = [self._remove(path)] if place.stated else []
        self.commit(label, [*edits, *more])

    def sweep_add(self, item: str | None, name: str) -> None:
        """Sweep the name, in a loop of its own inside the others."""
        place = self.sweep_place(item)
        if any(name in layer for layer in place.layers):
            raise Refused(f"{name} is swept already.")
        values = self.sweep_first(item, name)
        more, said = self.sweep_beside(item, name, None)
        layer = {name: values}
        fine = [self._set((*place.path, "sweeps", len(place.layers)), layer)]
        label = f"Every step repeats over {name}" if item is None else f"{name} is swept"
        self._sweep_write(place, [*place.layers, layer], fine, label + said, more)

    def sweeps_none(self, item: str) -> None:
        """No loop at all, over whatever the code gives."""
        path = (*self.sweep_place(item).path, "sweeps")
        self.commit(f"{item}: no sweep", [self._set(path, [])])

    def sweep_remove(self, item: str | None, name: str) -> None:
        place = self.sweep_place(item)
        at = layer_of(place.layers, name)
        layers = copy.deepcopy(place.layers)
        del layers[at][name]
        path = (*place.path, "sweeps", at)
        if layers[at]:
            fine = [self._remove((*path, name))]
        else:
            del layers[at]
            fine = [self._remove(path if layers else path[:-1])]
        self._sweep_write(place, layers, fine, f"{name} is not swept any more", [])

    def sweep_list(self, item: str | None, name: str, text: str) -> None:
        """Set the list typed for a swept name."""
        values = list_items(text)
        place = self.sweep_place(item)
        label = f"{name} has {count_text(len(values), 'value')}"
        self._sweep_set(item, place, name, values, label, values)

    def sweep_join(self, item: str | None, name: str, loop: int | None) -> None:
        """Make the name change together with the names of loop ``loop``, or, with ``None``, in
        a loop of its own just inside the one it leaves."""
        place = self.sweep_place(item)
        at = layer_of(place.layers, name)
        if loop == at or (loop is None and len(place.layers[at]) < 2):
            return
        layers = copy.deepcopy(place.layers)
        value = layers[at].pop(name)
        path = (*place.path, "sweeps")
        if loop is None:
            layers.insert(at + 1, {name: value})
            fine: list[Edit] = [self._remove((*path, at, name)), self._set(path, layers)]
            label = f"{name} changes separately"
        else:
            others = ", ".join(layers[loop])
            layers[loop][name] = value
            # by path, the one in before the other out, so that comments stay
            gone = (*path, at, name) if layers[at] else (*path, at)
            fine = [self._set((*path, loop, name), value), self._remove(gone)]
            layers = [layer for layer in layers if layer]
            label = f"{name} changes with {others}"
        try:
            self._sweep_write(place, layers, fine, label, [])
        except UnwritableChangeError as exc:
            raise Refused(self._in_the_way(item, exc)) from exc

    def sweep_comments(self, item: str | None) -> list[str]:
        """The comments written beside the item's sweeps."""
        return []

    def _in_the_way(self, item: str | None, exc: UnwritableChangeError) -> str:
        said = f"{exc.problem[:1].upper()}{exc.problem[1:]}. {exc.fix or ''}".strip()
        comments = ", ".join(f"“{c}”" for c in self.sweep_comments(item))
        return f"The comments {comments} stand in the way. {said}" if comments else said

    def sweep_move(self, item: str | None, loop: int, by: int) -> None:
        """Move a loop out (``-1``) or in (``1``)."""
        place = self.sweep_place(item)
        other = loop + by
        if not 0 <= other < len(place.layers):
            return
        layers = copy.deepcopy(place.layers)
        layers[loop], layers[other] = layers[other], layers[loop]
        fine: list[Edit] = [self._set((*place.path, "sweeps"), layers)]
        self._sweep_write(place, layers, fine, f"Loop moved {'out' if by < 0 else 'in'}", [])

    def sweep_way(self, item: str | None, name: str, way: str) -> None:
        """Give the values of a swept name another way."""
        place = self.sweep_place(item)
        was = place.layers[layer_of(place.layers, name)][name]
        written, dropped = convert(was, way)
        label = f"{name}: {WAYS[way].lower()}"
        if dropped:
            label += f". Dropped: {', '.join(dropped)}"
        self._sweep_set(item, place, name, written, label, swept(name, written).values)

    def sweep_value(self, item: str | None, name: str, key: str, text: str) -> None:
        """Set one argument of a swept name's generator; an empty text takes it out."""
        place = self.sweep_place(item)
        written = place.layers[layer_of(place.layers, name)][name]
        way = swept(name, written).way
        args = dict(as_map(written.get(way))) if way in GENERATORS else {}
        if not text.strip():
            args.pop(key, None)
        else:
            value = reference(text)
            if value is None:
                value = typed(text) if (way, key) == ("repeat", "value") else number(text)
            args[key] = value
        said = f"{name}: {key} {text.strip() or 'is empty'}"
        self._sweep_args(item, place, name, way, args, said)

    def sweep_by(self, item: str | None, name: str, by: str) -> None:
        """Give a linear sweep by its ``step`` or by its ``count``."""
        place = self.sweep_place(item)
        written = place.layers[layer_of(place.layers, name)][name]
        args = dict(as_map(as_map(written).get("linear")))
        if by in args:
            return
        values = swept(name, written).values or []
        args.pop("count" if by == "step" else "step", None)
        if by == "count":
            args["count"] = len(values) if len(values) > 1 else 5
        elif len(values) > 1:
            step = float(f"{abs(args['stop'] - args['start']) / (len(values) - 1):.6g}")
            args["step"] = int(step) if step.is_integer() else step
        self._sweep_args(item, place, name, "linear", args, f"{name} by {by}")

    def _sweep_args(
        self,
        item: str | None,
        place: SweepPlace,
        name: str,
        way: str,
        args: dict[str, Any],
        label: str,
    ) -> None:
        """Write a generator's arguments, in the order they are always written."""
        args = {key: args[key] for key in GENERATOR_ARGUMENTS[way] if key in args}
        written = {way: args}
        at = layer_of(place.layers, name)
        was = as_map(as_map(place.layers[at][name]).get(way))
        if repr(was) == repr(args):
            return
        path = (*place.path, "sweeps", at, name, way)
        kept = [key for key in was if key in args]
        if args and list(args)[: len(kept)] == kept:  # one edit a key, so comments stay
            fine: list[Edit] = [self._remove((*path, key)) for key in was if key not in args]
            fine += [
                self._set((*path, key), value)
                for key, value in args.items()
                if key not in was or repr(was[key]) != repr(value)
            ]
        else:
            fine = [self._set(path, args)]
        place.layers[at][name] = written
        more, said = self.sweep_beside(item, name, swept(name, written).values or [])
        self._sweep_write(place, place.layers, fine, label + said, more)

    def _sweep_set(
        self,
        item: str | None,
        place: SweepPlace,
        name: str,
        written: Any,
        label: str,
        values: list[Any] | None,
    ) -> None:
        at = layer_of(place.layers, name)
        if repr(place.layers[at][name]) == repr(written):
            return
        place.layers[at][name] = written
        fine = [self._set((*place.path, "sweeps", at, name), written)]
        more, said = self.sweep_beside(item, name, values or [])
        self._sweep_write(place, place.layers, fine, label + said, more)
