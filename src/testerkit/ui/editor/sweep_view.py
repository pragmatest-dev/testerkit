"""The Sweep tab of an editor: the loops from the outermost in, and how the values of the
picked name are given. What it changes goes to :class:`~testerkit.ui.editor.sweeps.SweepEdits`.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from nicegui import ui
from pydantic import BaseModel, ConfigDict

from testerkit.ui.editor.controls import Field, button, segmented, text_field
from testerkit.ui.editor.elements import el, hit, why
from testerkit.ui.editor.marks import run_wave_svg, value_axis_svg
from testerkit.ui.editor.sweeps import WAYS, SweepEdits, Swept, value_text
from testerkit.ui.editor.values import count_text

_SHOWN = 30
# a pasted column or row goes into the one field, with commas, and is taken at once
_PASTE_JOINED = (
    "(e) => { const t = e.clipboardData.getData('text').replace(/[\\r\\n]+$/, '');"
    " if (!/[\\t\\n]/.test(t)) return; e.preventDefault(); const i = e.target;"
    " emit(i.value.slice(0, i.selectionStart) + t.replace(/\\r?\\n|\\t/g, ', ')"
    " + i.value.slice(i.selectionEnd)); }"
)


class SweepShown(BaseModel):
    """What the tab of one item draws."""

    model_config = ConfigDict(frozen=True)

    loops: list[list[Swept]]
    picked: str = ""
    free: list[str] = []
    """The names that can be swept and are not."""
    empty: str
    """What a sweep of this item does."""
    nothing: str
    """What to say when there is no name to sweep."""


class SweepTab:
    """The tab, drawn once. ``head``, ``counts`` and ``outer_text`` are asked again by
    :meth:`sync`, since only a check knows them."""

    def __init__(
        self,
        shown: SweepShown,
        *,
        item: str | None,
        act: Callable[[Callable[[SweepEdits], None]], Any],
        pick: Callable[[str], None],
        add: Callable[[str], None],
        remove: Callable[[str], None],
        head: Callable[[], tuple[str, str, bool]],
        counts: Callable[[], list[str | None]],
        outer_text: Callable[[int], str],
        refused: Callable[[str], Any],
        was: Callable[[], None] | None = None,
    ) -> None:
        self.shown, self.act, self.pick, self.item = shown, act, pick, item
        self._was = was  # what to draw beside the count, also when there is no loop
        self.add, self.remove, self.refused = add, remove, refused
        self._head, self._counts, self._outer_text = head, counts, outer_text
        self._cells: list[list[tuple[ui.element, ui.label]]] = []
        self._headline: ui.element | None = None
        self._together: ui.element | None = None
        self._said: ui.label | None = None
        loops = shown.loops
        if not loops:
            if was is not None:
                self._headline = el("div", "tk-swt")
            why(f"{'Pick a parameter. ' if shown.free else ''}{shown.empty}")
            if shown.free:
                self._add_line("Sweep")
            else:
                why(shown.nothing)
            return
        self._headline = el("div", "tk-swt")
        self._loops()
        if shown.free:
            self._add_line("Add a loop")
        self._detail()

    # -- what the check knows ---------------------------------------------------

    def sync(self) -> None:
        if self._headline is None:
            return
        if not self.shown.loops:
            self._headline.clear()
            with self._headline:
                if self._was is not None:
                    self._was()
            return
        big, small, warn = self._head()
        self._headline.clear()
        with self._headline:
            if warn:
                el("b", "tk-needed", big)
            else:
                el("b", "tk-big", big)
                el("span", "tk-mute", small)
                el("span", "tk-mute tk-runorder", "run order →")
            if self._was is not None:
                self._was()
        for index, (cells, counted) in enumerate(zip(self._cells, self._counts())):
            lengths = {len(s.values) for s in self.shown.loops[index] if s.values is not None}
            for (cell, label), name in zip(cells, self.shown.loops[index]):
                own = "?" if name.values is None else str(len(name.values))
                bad = not name.values or len(lengths) > 1
                label.set_text(own if bad or counted is None else counted)
                cell.classes(add="tk-needed") if bad else cell.classes(remove="tk-needed")
        if self._said is not None:
            index, swept = self._picked()
            if swept.way and swept.values is None and not swept.problem:
                self._said.set_text(self._outer_text(index))

    # -- the loops --------------------------------------------------------------

    def _picked(self) -> tuple[int, Swept]:
        for index, loop in enumerate(self.shown.loops):
            for swept in loop:
                if swept.name == self.shown.picked:
                    return index, swept
        return 0, self.shown.loops[0][0]

    def _loops(self) -> None:
        loops = self.shown.loops
        lengths = [max(len(s.values or []) for s in loop) for loop in loops]
        complete = all(s.values for loop in loops for s in loop) and all(
            len({len(s.values or []) for s in loop}) == 1 for loop in loops
        )
        total = math.prod(lengths)
        with el("div", "tk-loops") as table:
            table.props["role"] = "list"
            for index, loop in enumerate(loops):
                together = " tk-together" if len(loop) > 1 else ""
                with el("div", f"tk-loop{together}") as line:
                    line.props["role"] = "listitem"
                    el("span", "tk-lno", str(index + 1)).props["title"] = f"Loop {index + 1}"
                    cells = []
                    with el("div", "tk-lrs"):
                        for at, swept in enumerate(loop):
                            word = "with" if at else "for each"
                            picked = swept.name == self.shown.picked
                            classes = "tk-lr tk-on" if picked else "tk-lr"
                            with hit(classes, lambda n=swept.name: self.pick(n)) as row:
                                with el("span", "tk-one tk-lrn") as named:
                                    named.style(f"padding-left:{index * 9 + (14 if at else 0)}px")
                                    el("i", "", word)
                                    el("b", "", swept.name)
                                self._picture(swept, lengths, index, total, complete)
                                with el("span", "tk-ct") as cell:
                                    label = ui.label("")
                            row.props["aria-pressed"] = "true" if picked else "false"
                            cells.append((cell, label))
                    self._cells.append(cells)

    def _picture(
        self, swept: Swept, lengths: list[int], index: int, total: int, complete: bool
    ) -> None:
        values = swept.values or []
        if not complete:
            el("span", "tk-mute tk-one", ", ".join(value_text(v) for v in values[:_SHOWN]))
            return
        numbers = [float(v) if _number(v) else float(at) for at, v in enumerate(values)]
        log = swept.way == "logarithmic"
        ui.html(
            run_wave_svg(numbers, hold=math.prod(lengths[index + 1 :]), total=total, log=log),
            sanitize=False,
            tag="span",
        )

    def _add_line(self, title: str) -> None:
        with el("div", "tk-addloop"):
            el("span", "tk-mute", title)
            for name in self.shown.free:
                with hit("tk-tg", lambda n=name: self.add(n)) as one:
                    ui.label(f"+ {name}")
                one.props["aria-label"] = f"Sweep {name}"

    # -- the picked name --------------------------------------------------------

    def _detail(self) -> None:
        index, swept = self._picked()
        name, loops = swept.name, self.shown.loops
        with el("div", "tk-det"):
            with el("div", "tk-ln1"):
                el("b", "", name)
                with el("span", "tk-lvl"):
                    if len(loops) > 1:
                        self._order(index, len(loops))
                    button(
                        icon="del",
                        label=f"Stop sweeping {name}",
                        on_click=lambda: self.remove(name),
                        ghost=True,
                        small=True,
                    )
            segmented(
                f"How the values of {name} are given",
                swept.way,
                WAYS,
                lambda way: self.act(lambda e: e.sweep_way(self.item, name, way)),
                bare=True,
            )
            with el("div", "tk-pg"):
                self._fields(swept)
            self._problem(swept)
            self._values(swept)
            self._together_of(index, swept)

    def _order(self, index: int, count: int) -> None:
        end = ", slowest" if index == 0 else ", fastest" if index == count - 1 else ""
        el("span", "tk-mute", f"Loop {index + 1}{end}")
        for by, icon, label, off in (
            (-1, "up", "Move this loop out", index == 0),
            (1, "down", "Move this loop in", index == count - 1),
        ):
            arrow = button(
                icon=icon,
                label=label,
                on_click=lambda _, by=by: self.act(lambda e: e.sweep_move(self.item, index, by)),
                ghost=True,
                small=True,
            )
            arrow.set_enabled(not off)

    def _field(
        self,
        swept: Swept,
        label: str,
        text: str,
        commit: Callable[[str], Any],
        *,
        placeholder: str = "",
        number: bool = True,
    ) -> Field:
        field = text_field(
            f"{swept.name}: {label}",
            text,
            commit,
            placeholder=placeholder,
            bare=True,
            needed=not text,
        )
        if number:
            field.element.props["inputmode"] = "decimal"
        return field

    def _fields(self, swept: Swept) -> None:
        name = swept.name

        def value(key: str) -> Callable[[str], Any]:
            return lambda text: self.act(lambda e: e.sweep_value(self.item, name, key, text))

        def one(label: str, key: str) -> None:
            with el("div", "tk-gf"):
                el("span", "tk-lb", label)
                self._field(swept, label, swept.args.get(key, ""), value(key))

        if swept.way == "list":
            with el("div", "tk-gf"):
                el("span", "tk-lb", "Values, in the order they run")
                field = self._field(
                    swept,
                    "values",
                    swept.text,
                    lambda text: self.act(lambda e: e.sweep_list(self.item, name, text)),
                    placeholder="9, 12, 24",
                    number=False,
                )
                field.element.on(
                    "paste", lambda e: field.take(str(e.args)), js_handler=_PASTE_JOINED
                )
        elif swept.way == "linear":
            one("Start", "start")
            one("Stop", "stop")
            by = "step" if "step" in swept.args else "count"
            with el("div", "tk-gf"):
                with el("span", "tk-lb tk-by"):
                    for key, label in (("step", "Step"), ("count", "Count")):
                        with hit(
                            "",
                            lambda k=key: self.act(lambda e: e.sweep_by(self.item, name, k)),
                        ) as pick:
                            ui.label(label)
                        pick.props["aria-pressed"] = "true" if key == by else "false"
                        pick.props["aria-label"] = f"{name}: by {label.lower()}"
                self._field(swept, by.capitalize(), swept.args.get(by, ""), value(by))
        elif swept.way == "logarithmic":
            one("Start", "start")
            one("Stop", "stop")
            one("Count", "count")
        elif swept.way == "repeat":
            with el("div", "tk-gf"):
                el("span", "tk-lb", "Value")
                self._field(
                    swept, "Value", swept.args.get("value", ""), value("value"), number=False
                )
            one("Times", "count")
        else:
            why(f"Set in the file: {swept.text}").classes("tk-mono")

    def _problem(self, swept: Swept) -> None:
        if not swept.problem:
            return
        with el("div", "tk-fix"):
            el("span", "tk-needed", f"{swept.problem}.")
            for key, number in swept.fixes:
                with hit(
                    "tk-tg",
                    lambda k=key, n=number: self.act(
                        lambda e: e.sweep_value(self.item, swept.name, k, n)
                    ),
                ) as fix:
                    ui.label(f"{key} {number}")
                fix.props["aria-label"] = f"Use {key} {number}"

    def _values(self, swept: Swept) -> None:
        values = swept.values
        if swept.problem:
            return
        if not values:
            if values is None and swept.way:
                self._said = ui.label("").classes("tk-why tk-one")  # only a check knows them
            return
        if swept.way != "repeat" and all(_number(v) for v in values):
            ui.html(
                value_axis_svg(values, log=swept.way == "logarithmic"), sanitize=False, tag="div"
            ).classes("tk-axisbox")
        said = ", ".join(value_text(v) for v in values[:_SHOWN])
        why(f"{_lead(swept, values)}: {said}").classes("tk-one")

    def _together_of(self, index: int, swept: Swept) -> None:
        loops = self.shown.loops
        others = [s for s in loops[index] if s.name != swept.name]
        if len(loops) < 2 and not others:
            return

        def change(loop: int | None) -> None:
            self.act(lambda e: e.sweep_join(self.item, swept.name, loop))

        with el("div", "tk-changes"):
            el("span", "tk-mute", f"{swept.name} changes")
            choices: list[tuple[str, int | None, bool]] = [("separately", None, not others)]
            for at, loop in enumerate(loops):
                names = [s.name for s in loop if s.name != swept.name]
                if names:
                    choices.append((f"with {', '.join(names)}", at, at == index))
            for text, loop, on in choices:
                classes = "tk-tg tk-on" if on else "tk-tg"
                with hit(classes, lambda target=loop: change(target)) as one:
                    ui.label(text)
                one.props["aria-pressed"] = "true" if on else "false"
        values = swept.values
        if not values:
            return
        if others:
            if all(s.values and len(s.values) == len(values) for s in others):
                rows = (
                    f"{value_text(v)} with {', '.join(value_text(s.values[i]) for s in others)}"  # type: ignore[index]
                    for i, v in enumerate(values[:8])
                )
                why(f"Together: {' · '.join(rows)}").classes("tk-one")
            return
        rest = math.prod(
            max(len(s.values or []) for s in loop) for at, loop in enumerate(loops) if at != index
        )
        if rest:
            why(
                f"{count_text(len(values), 'value')} × {count_text(rest, 'vector')} "
                "of the other loops"
            )


def _number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _lead(swept: Swept, values: list[Any]) -> str:
    """What the line of values starts with."""
    count = len(values)
    if swept.way == "repeat":
        return f"The same value {count} times"
    numbers = count > 1 and all(_number(v) for v in values)
    if swept.way == "linear" and "step" not in swept.args and numbers:
        return f"step {value_text(float(abs(values[1] - values[0])))}"
    if swept.way == "logarithmic" and numbers:
        ratio = (values[-1] / values[0]) ** (1 / (count - 1))
        return f"× {value_text(float(ratio))} each time"
    return count_text(count, "value")
