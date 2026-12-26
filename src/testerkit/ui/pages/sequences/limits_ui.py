"""The limits of the sequence editor as drawn: the cells of the list and the Limits tab."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from nicegui import background_tasks, run, ui

from testerkit.ui.editor.controls import Field, choice, text_field
from testerkit.ui.editor.elements import el, hit, why
from testerkit.ui.editor.marks import limit_strip
from testerkit.ui.editor.page import EditorPage
from testerkit.ui.editor.values import UNITS
from testerkit.ui.pages.sequences import editor_data as data
from testerkit.ui.pages.sequences import limits

_COLUMNS = ("low", "high", "unit")
_ADD = "+ measurement"
# The row's own click would close the panel again on a phone.
_HERE_ONLY = "(e) => { e.stopPropagation(); emit(); }"


class LimitsPage(EditorPage):
    """What the sequence editor's page does with limits."""

    sequence: data.Sequence
    id: str
    root: Path
    folded: set[str]

    def __init__(self, id: str, root: Path, tab: str, select: str) -> None:
        super().__init__(id, root, tab, select)
        self.unwritten = data.Unwritten()
        self.recorded: dict[str, set[str]] = {}
        """Past results' names, by step."""
        self._asked: set[tuple[str, str]] = set()

    def _notes(self, name: str, *, at_fields: bool = True) -> None:
        raise NotImplementedError

    def _change(self, change: Callable[[data.Editor], Any]) -> bool:
        """Make a change; ``False`` when it was refused, so the field takes its text back."""

        def made(editing: data.Editor) -> bool:
            change(editing)
            return True

        return bool(self.apply(made))

    def _value(self, step: str, name: str, side: str, text: str) -> bool:
        return self._change(lambda e: e.limit_value(step, name, side, text))

    # -- past results ----------------------------------------------------------

    def _want_recorded(self) -> None:
        """Ask past results for the names of the picked step, and of each step with a name
        its test does not have. The page never waits for them."""
        picked = self.selection().partition("|")[2]
        for name, row in self.sequence.rows.items():
            unknown = any(m.unknown for m in row.measures)
            if row.kind != "test" or not (name == picked or unknown):
                continue
            if (name, row.runs) not in self._asked:
                self._asked.add((name, row.runs))
                background_tasks.create(self._load_recorded(name, row.runs), name="step-names")

    async def _load_recorded(self, step: str, runs: str) -> None:
        found = await run.io_bound(limits.past_names, self.root, runs, step, self.id)
        if found and not self.frame.element.is_deleted:
            self.recorded[step] = found
            with self.frame.element:
                self.read()
                self.render()

    # -- the list --------------------------------------------------------------

    def _measure_cells(self, step: str, key: str, index: int) -> None:
        """The cells of one measurement: its name, low, high and unit."""
        measure = self.sequence.rows[step].measures[index]
        shown, name = measure.in_force, measure.name

        def now() -> data.Measure:
            return self.sequence.rows[step].measures[index].in_force

        with el("span", "tk-hp tk-col tk-cel") as holder:
            holder.props["data-col"] = "name"
            named = text_field(
                f"{step} {name} measurement",
                name,
                lambda text: self._change(lambda e: e.rename_measure(step, name, text)),
                cell=True,
            )
            self.cell(key, named)
        cells: dict[str, Field] = {}
        holders: list[ui.element] = []
        text = said = None
        if shown.typed:
            for column in _COLUMNS:
                with el("span", "tk-hp tk-col tk-cel") as holder:
                    holder.props["data-col"] = column
                    field = text_field(
                        f"{step} {name} {column}",
                        "",
                        lambda value, c=column: self._value(step, name, c, value),
                        cell=True,
                        suggest=UNITS if column == "unit" else (),
                    )
                    if column != "unit":
                        field.element.classes("tk-right")
                        field.element.props["inputmode"] = "decimal"
                    self.cell(
                        key,
                        field,
                        lambda value, c=column: self._change(
                            lambda e: e.limit_paste(step, name, c, value, tuple(self.folded))
                        ),
                    )
                    cells[column] = field
                holders.append(holder)
        elif shown.worded:
            text = el("span", "tk-hp tk-col tk-span tk-one")
            text.mark(f"{step} {name} text")
            with text:
                said = ui.label()
        else:
            for column in _COLUMNS:
                holders.append(
                    el("span", f"tk-hp tk-col tk-one {'tk-un' if column == 'unit' else 'tk-r'}")
                )
                holders[-1].mark(f"{step} {name} {column}")
                with holders[-1]:
                    ui.label()
        if shown.source == "profile":  # nothing here is typed in: the Limits tab says why
            for drawn in [*holders, *([text] if text is not None else [])]:
                drawn.on("click", lambda _: self._open_limits(key), js_handler=_HERE_ONLY)

        def sync() -> None:
            own = self.sequence.rows[step].measures[index]
            m = now()
            _renameable(named, own.own or own.pending)
            named.set_value(m.name)
            _title(named.element, m.line)
            style = f"tk-from-{m.shade}" if m.shade else ""
            values = {"low": m.low, "high": m.high, "unit": m.unit}
            for column, holder in zip(_COLUMNS, holders):
                _style(holder, style)
                _title(holder, m.line)
                if column in cells:
                    field = cells[column]
                    field.set_value(values[column])
                    none = column != "unit" and m.side("") == "none"
                    field.set_placeholder("none" if none else "")
                    field.set_needed(m.bad and column != "unit")
                else:
                    value = values[column]
                    holder.default_slot.children[0].set_text(  # type: ignore[attr-defined]
                        value if column == "unit" else m.side(value)
                    )
            if text is not None and said is not None:
                _style(text, style)
                _title(text, m.line)
                said.set_text(m.text.removesuffix(f", set by profile {m.profile}"))

        self.on_list(sync)

    def _open_limits(self, key: str) -> None:
        with self.frame.element:  # what was clicked may be rebuilt on the way
            self.select(key)
            self.frame.panel.select("lim")
            self.frame.panel.open()

    def _no_measure_cells(self, step: str, key: str) -> None:
        """The cells of a test that records nothing the files show: its name can be typed."""
        with el("span", "tk-hp tk-col tk-cel") as holder:
            holder.props["data-col"] = "name"
            field = text_field(
                f"{step} measurement",
                "",
                lambda text: bool(text.strip())
                and self._change(lambda e: e.add_measure(step, text)),
                placeholder=_ADD,
                cell=True,
            )
            self.cell(key, field)
        el("span", "tk-hp tk-col tk-span")

    # -- the Limits tab --------------------------------------------------------

    def _limits_panel(self, row: data.Row) -> None:
        step = row.name
        self._notes(step)
        if not row.measures:
            why("The test names no measurement. Add one by its name.")
        for measure in row.measures:
            self._measure_block(step, measure)
        listed = {m.name for m in row.measures}
        with el("div", "tk-arg-add"):
            text_field(
                "Add a measurement",
                "",
                lambda text: self._add_measure(step, text),
                placeholder="+ Add a measurement",
                bare=True,
                suggest=sorted(self.recorded.get(step, set()) - listed),
            )

    def _add_measure(self, step: str, text: str) -> bool:
        """Add the measurement typed. The field is emptied either way."""
        if text.strip():
            with self.frame.element:  # what was typed in is rebuilt on the way
                self._change(lambda e: e.add_measure(step, text))
        return False

    def _measure_block(self, step: str, m: data.Measure) -> None:
        with el("div", "tk-limit"):
            with el("div", "tk-ln1"):
                el("b", "", m.name)
                if m.waiting:
                    el("span", "tk-mute tk-waiting", "not written yet")
                if m.form not in ("call", "text") or m.shown_form != m.form:
                    self._form_choice(step, m)
            if m.shown_form == "part":
                self._part_fields(step, m)
            elif m.shown_form == "range":
                self._range_fields(step, m)
            elif m.shown_form == "nom":
                self._nominal_fields(step, m)
            elif m.shown_form == "text":
                for line in m.written:
                    why(line).classes("tk-mono")
            self._past_block(step, m)
            for note in m.notes:
                line = why(note)
                if note == m.unknown:
                    line.classes("tk-warn")
            if m.source in ("test", "sequence") and not (m.own or m.pending or m.profiled):
                _shade(why(m.line), m)
            self._layers(step, m)

    def _past_block(self, step: str, m: data.Measure) -> None:
        """The strip under a limit."""
        shown = m.in_force
        if shown.low or shown.high:
            limit_strip(number_of(shown.low), number_of(shown.high))

    def _form_choice(self, step: str, m: data.Measure) -> None:
        offered = {"": "In the test" if m.unread else "No limit"} if not m.shown_form else {}
        offered |= {
            form: said
            for form, said in limits.FORMS.items()
            if form != "part" or self.sequence.project.specs
        }
        chosen = choice(
            f"How {m.name} is judged",
            m.shown_form,
            offered,
            lambda form: self._change(lambda e: e.limit_form(step, m.name, form)),
            bare=True,
        )
        if m.shown_form == "part":
            chosen.classes("tk-from-part")

    def _part_fields(self, step: str, m: data.Measure) -> None:
        specs = list(self.sequence.project.specs)
        choice(
            f"Spec of {m.name}",
            m.spec,
            specs,
            lambda spec: self._change(lambda e: e.limit_spec(step, m.name, spec)),
            bare=True,
        )
        if m.beside:
            why(f"Beside the spec, in the file: {m.beside}")
        for line in m.by_part:
            why(line).classes("tk-from-part")

    def _field(
        self,
        label: str,
        m: data.Measure,
        value: str,
        commit: Callable[[str], bool],
        *,
        suggest: Sequence[str] | None = None,
    ) -> Field:
        field = text_field(label, value, commit, suggest=suggest or ())
        # one name for each field of the panel, for the focus to come back to
        field.element.props["aria-label"] = f"{m.name}: {label}"
        if suggest is None:
            field.element.props["inputmode"] = "decimal"
        return field

    def _unit_field(self, step: str, m: data.Measure) -> None:
        self._field(
            "Unit",
            m,
            m.unit,
            lambda text: self._value(step, m.name, "unit", text),
            suggest=UNITS,
        )

    def _range_fields(self, step: str, m: data.Measure) -> None:
        values = {"low": m.low, "high": m.high} if m.form == "range" or m.typed else {}
        with el("div", "tk-row2"):
            for side, label in (("low", "Low"), ("high", "High")):
                field = self._field(
                    label,
                    m,
                    values.get(side, ""),
                    lambda text, s=side: self._value(step, m.name, s, text),
                )
                field.set_placeholder(m.side("") if values else "")
                field.set_needed(m.bad)
            self._unit_field(step, m)

    def _nominal_fields(self, step: str, m: data.Measure) -> None:
        def commit(key: str) -> Callable[[str], bool]:
            return lambda text: self._change(lambda e: e.limit_nominal(step, m.name, key, text))

        waiting = (step, m.name) in self.unwritten.nominals
        with el("div", "tk-row2"):
            nominal = self._field("Nominal", m, m.nominal, commit("nominal"))
            nominal.set_needed(waiting and not m.nominal)
            if not m.tolerance_abs:
                tolerance = self._field("± %", m, m.tolerance, commit("tolerance_pct"))
                tolerance.set_needed(waiting and not m.tolerance)
            self._unit_field(step, m)
        if m.tolerance_abs:
            why(f"± {m.tolerance_abs} {m.unit}".strip() + ", written as `tolerance_abs`")
        if waiting:
            why("Nothing is written until the nominal and the tolerance are both filled in.")

    def _layers(self, step: str, m: data.Measure) -> None:
        """What states the limit, the one in force on top, and the way back."""
        over = m.profiled
        if not (m.own or m.pending or over):
            return
        with el("div", "tk-layers"):
            if over:
                el("span", "tk-mute", f"set by profile {over.profile}")
                said = over.text.removesuffix(f", set by profile {over.profile}")
                _shade(el("b", "tk-one tk-under", said), over)
                if not (m.own or m.pending):
                    if m.source:  # what it replaces
                        layers = {"part": "part", "test": "test code"}
                        layer = layers.get(m.source, "whole sequence")
                        el("span", "tk-mute", layer)
                        el("s", "tk-mute tk-one tk-under", m.line.partition(": ")[2])
                    return
            el("span", "tk-mute", "this step" if m.own else "")
            words = m.line.partition(": ")[2] if m.own else ""
            _shade(el("s" if over else "b", "tk-one", words), m)
            gone = m.pending or (not m.restores and bool(m.unknown))
            with hit("tk-lk", lambda: self._change(lambda e: e.limit_reset(step, m.name))) as back:
                ui.label("× remove" if gone else "↺")
            back.props["aria-label"] = f"{m.name}: {'remove' if gone else 'take back'}"
            for line, from_part in zip(m.below, m.below_part):
                layer, _, words = line.partition(": ")
                el("span", "tk-mute", layer)
                shade = "tk-from-part" if from_part else "tk-mute"
                el("s", f"{shade} tk-one tk-under", words)


def _shade(element: ui.element, m: data.Measure) -> None:
    """Blue for what comes from the part."""
    if m.shade == "part":
        element.classes("tk-from-part", remove="tk-mute")


def number_of(text: str) -> float | None:
    return float(text) if text else None


def _renameable(field: Field, renameable: bool) -> None:
    """A name from the test is shown in the cell, and not typed over."""
    element = field.element
    if ("readonly" not in element.props) == renameable:
        return
    if renameable:
        del element.props["readonly"]
        del element.props["tabindex"]
    else:
        element.props["readonly"] = True
        element.props["tabindex"] = "-1"
    element.update()


def _title(element: ui.element, text: str) -> None:
    if element.props.get("title") != text:
        element.props["title"] = text
        element.update()


def _style(element: ui.element, style: str) -> None:
    for name in ("tk-from-part", "tk-from-test", "tk-from-sequence", "tk-from-profile"):
        if name != style and name in element.classes:
            element.classes(remove=name)
    if style and style not in element.classes:
        element.classes(style)
