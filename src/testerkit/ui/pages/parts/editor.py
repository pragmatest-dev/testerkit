"""The part editor: a part's specs, pins, buses and settings, edited as a datasheet.

Every change goes to the tab's :class:`~testerkit.editing.Workspace`; nothing is written
until Save. What all editors share is :class:`~testerkit.ui.editor.page.EditorPage`.
"""

from __future__ import annotations

import html
from collections.abc import Callable
from pathlib import Path
from typing import Any

from nicegui import background_tasks, run, ui

from testerkit.api.runner import served_project_root
from testerkit.editing import EditorProblem, Workspace
from testerkit.models.enums import MeasurementFunction
from testerkit.models.names_and_units import project_condition_names, project_names_and_units
from testerkit.store import scan_parts
from testerkit.ui import editor
from testerkit.ui.editor import session
from testerkit.ui.editor.controls import Field
from testerkit.ui.editor.elements import el, hit, set_choice, set_content, used_by
from testerkit.ui.editor.marks import Window, condition_chart_svg, limit_strip_svg
from testerkit.ui.editor.page import EditorPage, open_page
from testerkit.ui.editor.readings import converted
from testerkit.ui.editor.values import UNITS
from testerkit.ui.pages.parts import editor_data as data
from testerkit.ui.pages.parts import readings

_ROLES = ("data", "clock", "chip_select", "strobe", "tx", "rx")
_PROTOCOLS = ("i2c", "spi", "uart", "parallel", "custom")
_PIN_TYPES = {"signal": "Signal", "power": "Power", "ground": "Ground", "reference": "Reference"}
_DIRECTIONS = {"output": "Output", "input": "Input", "bidir": "Both"}
_CELLS = ("low", "nominal", "high", "tolerance")
_CELL_NAMES = {"low": "Low", "nominal": "Nominal", "high": "High", "tolerance": "±"}
_SETTINGS = (
    ("name", "Name"),
    ("part_number", "Part number"),
    ("revision", "Revision"),
    ("datasheet", "Datasheet"),
    ("schematic", "Schematic"),
    ("driver", "Driver"),
    ("description", "Description"),
)


def _empty(row: data.SpecRow) -> bool:
    """Whether the row states no value at all."""
    return all(value is None for value in (row.low, row.nominal, row.high, row.typical))


class PartEditorPage(EditorPage):
    kind = "part"
    folder = "parts"
    route = "/parts"
    title = "Parts"
    hint = "Type in any cell. Paste low, nominal, high from a datasheet."
    phone_hint = "Tap a row to change it."
    new_stem = "new_part"
    new_content = {"name": "New part"}
    new_note = "New part. Name the file, then add specs and pins"

    def __init__(self, part_id: str, root: Path, tab: str, select: str) -> None:
        super().__init__(part_id, root, "pins" if tab == "pins" else "specs", select)
        self.part: data.Part
        self.project: data.Project
        self.recorded: dict[str, tuple[str, list[readings.Reading]]] = {}
        self._asked_for: tuple[str, frozenset[str]] | None = None
        self._placed: dict[str, dict[int, list[float]]] = {}
        self._spec_rows: dict[tuple[str, int], data.SpecRow] = {}
        self._pin_rows: dict[str, data.PinRow] = {}

    # -- what every editor states ----------------------------------------------

    def disk_ids(self) -> set[str]:
        scan = scan_parts(project_root=self.root)
        return {p.id for p in scan.items} | {p.id for p in scan.problems if p.id}

    def broken(self) -> list[Any]:
        return [p for p in scan_parts(project_root=self.root).problems if p.id == self.id]

    def read(self) -> None:
        self.part = data.Part(self.ws, self.id)
        self.project = data.Project(self.ws)
        self._placed = {}
        self._spec_rows = {(r.name, r.index): r for r in self.part.spec_rows()}
        self._pin_rows = {r.name: r for r in self.part.pin_rows(self.project)}

    def tabs(self) -> list[editor.Tab]:
        specs = len(self.part.entries("characteristics"))
        return [
            editor.Tab(key="specs", label="Specs", count=specs),
            editor.Tab(key="pins", label="Pins", count=len(self._pin_rows)),
        ]

    def tabs_note(self) -> str:
        base = self.part.own.get("base")
        return self.part.problem or (f"builds on {base}" if base else "")

    def description(self) -> str:
        return str(self.part.all.get("description") or "")

    def first(self, tab: str) -> str:
        if tab == "pins":
            pins = list(self.part.entries("pins"))
            return f"p|{pins[0]}" if pins else "settings"
        specs = list(self.part.entries("characteristics"))
        return f"c|{specs[0]}|0" if specs else "settings"

    def list_key(self) -> Any:
        if self.tab == "specs":
            return ("specs", tuple(self._spec_rows))
        buses = self.part.entries("signal_groups")
        return ("pins", tuple(self._pin_rows), tuple((n, str(g)) for n, g in buses.items()))

    def draw_list(self) -> None:
        self._spec_table() if self.tab == "specs" else self._pin_table()

    def editor(self) -> data.Editor:
        return data.Editor(self.part)

    def named_by(self, id: str) -> list[str]:
        return self.project.names_part(id)

    def place(self, problem: EditorProblem) -> tuple[str, str, str]:
        mapping, name, row = _place(problem)
        if not mapping:
            return "specs", "settings", ""
        key = {"characteristics": f"c|{name}|{row}", "pins": f"p|{name}"}.get(mapping, f"g|{name}")
        return ("specs" if mapping == "characteristics" else "pins"), key, name

    def ready(self) -> None:
        self._want_readings()

    def render(self) -> None:
        self._placed = {}
        self._want_readings()
        super().render()

    # -- past readings ---------------------------------------------------------

    def _want_readings(self) -> None:
        """Read the past readings, again when the part number or a condition name changed."""
        number = str(self.part.all.get("part_number") or self.id)
        names = frozenset().union(
            *(data.condition_names(s) for s in self.part.entries("characteristics").values())
        )
        if (number, names) == self._asked_for:
            return
        if self._asked_for is not None and number != self._asked_for[0]:
            self.recorded = {}
        self._asked_for = (number, names)
        background_tasks.create(self._load_readings(number, names), name="part-readings")

    async def _load_readings(self, number: str, names: frozenset[str]) -> None:
        claims = [
            p.id
            for p in scan_parts(project_root=self.root).items
            if (p.part_number or "").lower() == number.lower() and p.id != self.id
        ]
        if claims:  # two parts share the number: their readings cannot be told apart
            return
        try:
            found = await run.io_bound(readings.past_readings, number, names)
        except Exception:  # no history is a strip without readings, not a broken editor
            session.logger.exception("reading past measurements failed")
            return
        if self._asked_for == (number, names) and not self.frame.element.is_deleted:
            self.recorded = found or {}
            with self.frame.element:
                self.render()

    def _readings(self, row: data.SpecRow) -> list[float]:
        """The newest readings a run would have taken from this row, in its unit."""
        recorded, found = self.recorded.get(row.name, ("", []))
        if row.name not in self._placed:
            spec = self.part.entries("characteristics")[row.name]
            self._placed[row.name] = data.readings_by_row(spec, found)
        values = self._placed[row.name].get(row.index, [])[-readings.SHOWN :]
        return converted(values, recorded, row.unit)

    # -- the lists -------------------------------------------------------------

    def _spec_table(self) -> None:
        with el("div", "tk-kt tk-specs"):
            with el("div", "tk-kh"):
                for text, classes in (
                    ("Spec", ""),
                    ("Allowed, and past readings", "tk-barc"),
                    ("Low", "tk-r tk-hp"),
                    ("Nominal", "tk-r tk-hp"),
                    ("High", "tk-r tk-hp"),
                    ("±", "tk-r tk-hp"),
                    ("Unit", "tk-un"),
                ):
                    el("span", classes, text)
            for name, index in self._spec_rows:
                self._spec_row(name, index)
        self.add_line("+ Add a spec", self._add_spec)

    def _spec_row(self, name: str, index: int) -> None:
        key = f"c|{name}|{index}"
        opener = lambda: self.pick(key)  # noqa: E731
        with self.row(key, "tk-sub" if index else "") as row:
            with hit("tk-nm", opener):
                if index:
                    when = ui.label().classes("tk-wh tk-one")
                    pin = None
                else:
                    with el("b", "tk-one"):
                        ui.label(name)
                    pin = ui.label().classes("tk-pinc")
                    when = ui.label().classes("tk-wh tk-one")
            with el("span", "tk-barc"):
                strip = ui.html("", sanitize=False).classes("tk-strip")
            fields: dict[str, Field] = {}
            for column in _CELLS:
                with el("span", "tk-cel tk-hp") as holder:
                    holder.props["data-col"] = column
                    field = editor.text_field(
                        f"{name} {_CELL_NAMES[column]}" + (f" row {index + 1}" if index else ""),
                        "",
                        lambda text, c=column: self._value(name, index, c, text),
                        cell=True,
                    )
                    field.element.classes("tk-right")
                    field.element.props["inputmode"] = "decimal"
                    self.cell(
                        key,
                        field,
                        lambda text: self.apply(lambda ed: ed.paste(name, index, text)),
                    )
                    fields[column] = field
            unit = el("span", "tk-un")
            with unit:
                unit_label = ui.label().classes("inline")
                unused = ui.label("•").classes("tk-nou")
                unused.props["title"] = "No step uses this spec"
            phone = ui.label().classes("tk-ph")

        def sync() -> None:
            found = self._spec_rows[(name, index)]
            row.classes(add="tk-inh") if found.inherited else row.classes(remove="tk-inh")
            if pin is not None:
                pin.text = found.pin or "no pin"
            when.text = found.when or ("pick a condition" if index else "")
            when.set_visibility(bool(index or found.conditional))
            cells = {
                "low": found.low,
                "nominal": found.nominal,
                "high": found.high,
                "tolerance": found.tolerance,
            }
            for column, field in fields.items():
                field.set_value(data.plain(cells[column]))
            fields["nominal"].set_needed(_empty(found))
            strip.content = self._strip(found)
            unit_label.text = data.unit_text(found.unit)
            unused.set_visibility(not index and not self.project.spec_steps(name))
            phone.text = self._range_text(found)

        self.on_list(sync)

    def _strip(self, row: data.SpecRow) -> str:
        if row.foreign:  # nothing is drawn against a limit no run can judge
            return f'<span class="tk-nd">{html.escape(row.foreign.split(".")[0])}</span>'
        values = self._readings(row)
        nominal = data.number_of(row.nominal)
        base = (row.first_low, row.first_high)
        if row.low is not None or row.high is not None:
            return limit_strip_svg(
                row.low, row.high, values, base=base if base != (None, None) else None
            )
        if nominal is not None:  # no tolerance: the part does not say how it is judged
            return limit_strip_svg(None, None, values, middle=nominal)
        return ""

    def _range_text(self, row: data.SpecRow) -> str:
        unit = data.unit_text(row.unit)
        if row.low is not None and row.high is not None:
            return f"{data.plain(row.low)} to {data.plain(row.high)} {unit}"
        if row.low is not None:
            return f"from {data.plain(row.low)} {unit}"
        if row.high is not None:
            return f"up to {data.plain(row.high)} {unit}"
        return f"{data.plain(row.nominal) or '?'} {unit}"

    def _value(self, name: str, index: int, column: str, text: str) -> None:
        self.apply(lambda ed: ed.value(name, index, column, text))

    def _pin_table(self) -> None:
        with el("div", "tk-kt tk-pins"):
            with el("div", "tk-kh"):
                for text, classes in (
                    ("Pin", ""),
                    ("Location", ""),
                    ("Net", ""),
                    ("Type", "tk-hp"),
                    ("Specs here", "tk-hp"),
                    ("Wired to", "tk-wired"),
                ):
                    el("span", classes, text)
            for name in self._pin_rows:
                self._pin_row(name)
        self.add_line("+ Add a pin", self._add_pin)
        with el("div", "tk-ksec"):
            with el("h3"):
                ui.label("Buses")
            ui.label("pins that work together").classes("tk-mute")
        with el("div", "tk-buses"):
            for name, group in self.part.entries("signal_groups").items():
                key = f"g|{name}"
                with hit("tk-bus", lambda key=key: self.pick(key)) as bus:
                    self.rows[key] = bus
                    with el("b"):
                        ui.label(name)
                    frequency = data.as_map(group.get("parameters")).get("frequency")
                    said = str(group.get("protocol") or "")
                    if frequency:
                        said += f", {data.plain(frequency)} Hz"
                    ui.label(said).classes("tk-mute inline ml-1")
                    with el("span", "tk-bl"):
                        for signal in data.as_list(group.get("signals")):
                            signal = data.as_map(signal)
                            with el("span"):
                                ui.label(str(signal.get("pin") or "")).classes("inline")
                                with el("i", "ml-1"):
                                    ui.label(str(signal.get("role") or ""))
            with hit("tk-bus tk-add", self._add_bus):
                ui.label("+ Add a bus")

    def _pin_row(self, name: str) -> None:
        key = f"p|{name}"
        with self.row(key, "") as row:
            with hit("tk-nm", lambda: self.pick(key)):
                dot = el("i", "tk-pt")
                with el("b", "tk-one"):
                    ui.label(name)
            fields: dict[str, Field] = {}
            for column, label in (("designator", "Location"), ("net", "Net")):
                with el("span", "tk-cel") as holder:
                    holder.props["data-col"] = column
                    field = editor.text_field(
                        f"{name} {label}",
                        "",
                        lambda text, c=column: self.apply(
                            lambda ed: ed.field("pins", name, c, text.strip())
                        ),
                        cell=True,
                    )
                    self.cell(key, field)
                    fields[column] = field
            with el("span", "tk-cel tk-hp"):
                kind = editor.choice(
                    f"{name} type",
                    self._pin_rows[name].type,
                    list(_PIN_TYPES),
                    lambda value: self._pin_type(name, value),
                    cell=True,
                )
            with el("span", "tk-one tk-hp"):
                specs = ui.label().classes("inline")
            with el("span", "tk-one tk-wired"):
                wired = ui.label().classes("inline")

        def sync() -> None:
            found = self._pin_rows[name]
            row.classes(add="tk-inh") if found.inherited else row.classes(remove="tk-inh")
            dot.classes(replace=f"tk-pt tk-{found.type}")
            fields["designator"].set_value(found.designator)
            fields["designator"].set_needed(not found.designator)
            fields["net"].set_value(found.net)
            set_choice(kind, found.type)
            said = ", ".join(found.specs) or found.bus
            specs.text = said or "none"
            specs.classes(replace="inline" + ("" if said else " tk-faint"))
            wired.text = ", ".join(found.wired) or "not wired"
            wired.classes(replace="inline" + ("" if found.wired else " tk-faint"))

        self.on_list(sync)

    def _pin_type(self, name: str, value: str) -> None:
        if value != self._pin_rows[name].type:
            self.apply(lambda ed: ed.field("pins", name, "type", value))

    def _add_spec(self) -> None:
        name = self.apply(lambda ed: ed.add_spec())
        if name:
            self.frame.panel.active = "spec"
            self.pick(f"c|{name}|0")

    def _add_pin(self) -> None:
        name = self.apply(lambda ed: ed.add_pin())
        if name:
            self.pick(f"p|{name}")

    def _add_bus(self) -> None:
        name = self.apply(lambda ed: ed.add_bus())
        if name:
            self.pick(f"g|{name}")

    # -- the panel -------------------------------------------------------------

    def _picked(self, key: str) -> tuple[str, str, int]:
        """A key as (kind, name, row)."""
        kind, _, rest = key.partition("|")
        name, _, row = rest.partition("|")
        return kind, name, int(row) if row.isdigit() else 0

    def selection(self) -> str:
        """The picked item; one that is gone gives way to the first."""
        kind, name, index = self._picked(self.selected)
        if kind == "c" and (name, 0) in self._spec_rows:
            return f"c|{name}|{index if (name, index) in self._spec_rows else 0}"
        if kind == "p" and name in self._pin_rows:
            return self.selected
        if kind == "g" and name in self.part.entries("signal_groups"):
            return self.selected
        if kind != "settings":
            self.selected = self.first(self.tab)
            return self.selection()
        return "settings"

    def panel_key(self, key: str) -> Any:
        kind, name, _ = self._picked(key)
        pins = tuple(self.part.entries("pins"))
        if kind == "c":
            rows = data.bands(self.part.entries("characteristics")[name])
            when = tuple(
                tuple((k, _shape(v)) for k, v in data.as_map(r.get("when")).items()) for r in rows
            )
            return pins, when, str(self._spec_uses(name))
        if kind == "p":
            return str(self._pin_uses(name))
        if kind == "g":
            signals = data.as_list(self.part.entries("signal_groups")[name].get("signals"))
            return len(signals), pins
        inherited = tuple(k for k, _ in _SETTINGS if self._inherited_value(k))
        return self.part.own.get("base"), tuple(self.part.left_out()), inherited

    def draw_panel(self, key: str) -> None:
        kind, name, index = self._picked(key)
        if kind == "c":
            self._spec_panel(name, index)
        elif kind == "p":
            self._pin_panel(name)
        elif kind == "g":
            self._bus_panel(name)
        else:
            self._settings_panel()

    def _rename(self, mapping: str, prefix: str, old: str, text: str, suffix: str = "") -> None:
        new = self.apply(
            lambda ed: ed.rename(self.project, mapping, old, text),
            lambda new: f"{prefix}|{new}{suffix}" if new != old else "",
        )
        if not new or new == old:
            self.redraw_panel()  # put the old name back in the title

    def _delete(self, mapping: str, name: str) -> None:
        self.new_item()
        self.apply(lambda ed: ed.delete(self.project, mapping, name))

    def _delete_row(self, name: str, index: int) -> None:
        self.new_item()
        self.apply(lambda ed: ed.delete_row(name, index))

    def _spec_uses(self, name: str) -> tuple[list[str], str, list[str]]:
        spec = self.part.entries("characteristics")[name]
        pin = str(spec.get("pin") or "")
        net = self.part.entries("pins").get(pin, {}).get("net")
        wires = self.project.wires(self.id, pin, net) if pin else []
        return [str(u) for u in self.project.spec_steps(name)], pin, [str(u) for u in wires]

    def _spec_panel(self, name: str, index: int) -> None:
        row = self._spec_rows[(name, index)]
        bodies = self.show(
            name,
            [("spec", "Spec"), ("cond", "Conditions"), ("used", "Used by")],
            "part",
            lambda text: self._rename("characteristics", "c", name, text, "|0"),
            sub=row.when if index else "",
        )
        if index:
            self.delete_button("Delete this row", lambda: self._delete_row(name, index))
        else:
            self.delete_button("Delete", lambda: self._delete("characteristics", name))

        def spec() -> dict[str, Any]:
            return self.part.entries("characteristics")[name]

        def text(key: str) -> str:
            return data.plain(spec().get(key))

        def pick(key: str, value: str) -> None:
            if value != text(key):
                self.apply(lambda ed: ed.field("characteristics", name, key, value))

        with bodies["spec"]:
            fields = {}
            with el("div", "tk-row2"):
                for column in _CELLS:
                    fields[column] = editor.text_field(
                        _CELL_NAMES[column],
                        "",
                        lambda t, c=column: self._value(name, index, c, t),
                        placeholder="2%" if column == "tolerance" else "",
                    )
            hint = ui.label("").classes("tk-why")
            with el("div", "tk-row2"):
                function = editor.choice(
                    "What it is",
                    text("function"),
                    [f.value for f in MeasurementFunction],
                    lambda v: pick("function", v),
                )
                units = list(dict.fromkeys([*UNITS, *project_names_and_units().units]))
                unit = editor.choice("Unit", text("unit"), units, lambda v: pick("unit", v))
            direction = editor.segmented(
                "At the part this is an",
                text("direction"),
                _DIRECTIONS,
                lambda v: pick("direction", v),
            )
            with el("div", "tk-row2"):
                options = {"": "none"} | {p: p for p in self.part.entries("pins")}
                pin = editor.choice("Pin", text("pin"), options, lambda v: pick("pin", v))
                ref = editor.text_field(
                    "In the datasheet",
                    "",
                    lambda t: self.apply(
                        lambda ed: ed.field("characteristics", name, "datasheet_ref", t.strip())
                    ),
                    placeholder="Table 4",
                )

        def sync() -> None:
            found = self._spec_rows[(name, index)]
            cells = [found.low, found.nominal, found.high, found.tolerance]
            said = f", {data.unit_text(found.unit)}" if found.foreign else ""
            for (column, field), value in zip(fields.items(), cells, strict=True):
                field.set_value(data.plain(value))
                if column != "tolerance":  # the panel's unit is the spec's, not this row's
                    field.set_label(_CELL_NAMES[column] + said)
            fields["nominal"].set_needed(_empty(found))
            hint.set_visibility(
                bool(found.foreign)
                or (found.low is None and found.high is None and found.nominal is not None)
            )
            band = data.bands(spec())[index]
            if found.foreign:
                hint.text = found.foreign
            elif not band.get("accuracy"):
                hint.text = (
                    "No tolerance here, so this row judges nothing by itself. A step can bring "
                    "its own tolerance, or type Low or High."
                )
            elif isinstance(found.nominal, str):
                hint.text = (
                    f"“{found.nominal}” is text to a run, so it judges nothing. "
                    "Write the nominal as a plain number."
                )
            else:
                hint.text = "This tolerance cannot be read, so no range is drawn."
            set_choice(function, text("function"))
            set_choice(unit, text("unit"))
            direction.set_value(text("direction"))
            set_choice(pin, text("pin"))
            interface = any(spec().get(k) for k in ("pin", "pins", "net", "signal_group"))
            pin.classes(remove="tk-need") if interface else pin.classes(add="tk-need")
            ref.set_value(text("datasheet_ref"))

        self.on_panel(sync)
        with bodies["cond"]:
            self._conditions(name, index)
        with bodies["used"]:
            steps, at, wires = self._spec_uses(name)
            used_by(steps, "No step uses this spec yet. Pick it as a limit in a step: “from part”.")
            used_by(wires, "Its pin is not wired in any fixture.", "Wired by")
        self.yaml_view(bodies["yaml"], lambda t: data.entry_lines(t, "characteristics", name))

    def _conditions(self, name: str, index: int) -> None:
        rows = data.bands(self.part.entries("characteristics")[name])
        names = ["temperature", "load", "vin", *project_condition_names()]
        for spec in self.part.entries("characteristics").values():
            for row in data.bands(spec):
                names += data.as_map(row.get("when"))
        names = list(dict.fromkeys(names))

        def change(number: int, key: str, column: str, value: str) -> None:
            self.apply(lambda ed: ed.condition(name, number, key, column, value))

        chart = ui.html("", sanitize=False).classes("tk-chart")
        self.on_panel(lambda: set_content(chart, self._chart(name)))
        for number, row in enumerate(rows):
            when = data.as_map(row.get("when"))
            with el("div", "tk-crow tk-on" if number == index else "tk-crow"):
                with el("div", "tk-ln1"):
                    with el("b"):
                        ui.label(
                            "Everywhere else" if not number and not when else f"Row {number + 1}"
                        )
                    said = ui.label().classes("tk-mute")
                for key, value in when.items():
                    self._condition(name, number, str(key), value, names, change)
                if number or when or len(rows) == 1:  # not the "Everywhere else" row
                    more = [n for n in names if n not in when]
                    with el("div", "tk-add2"):
                        editor.choice(
                            "Add a condition",
                            "",
                            {"": "+ Condition"} | {n: n for n in more},
                            lambda v, n=number: change(n, "", "name", v) if v else None,
                        )

            def sync(said: ui.label = said, number: int = number) -> None:
                found = self._spec_rows[(name, number)]
                said.text = "" if _empty(found) else self._range_text(found)

            self.on_panel(sync)
        wrong = ui.label().classes("tk-nd")

        def sync_problems() -> None:
            found = [
                p.problem
                for p in self.problems
                if (p.field or "").startswith(f"characteristics.{name}.bands")
                and Path(p.file).stem == self.id
            ]
            wrong.text = " ".join(found)
            wrong.set_visibility(bool(found))

        self.on_panel(sync_problems)
        editor.button("+ Row for other conditions", lambda: self._add_row(name), small=True)

    def _condition(
        self,
        name: str,
        number: int,
        key: str,
        value: Any,
        names: list[str],
        change: Callable[[int, str, str, str], None],
    ) -> None:
        def held() -> Any:
            rows = data.bands(self.part.entries("characteristics")[name])
            return data.as_map(rows[number].get("when")).get(key)

        with el("div", "tk-wq"):
            editor.choice(
                f"Condition {key}",
                key,
                {"": "remove"} | {n: n for n in names},
                lambda v: change(number, key, "name", v) if v != key else None,
            )
            if _shape(value) != "range":
                ui.label(data.when_text({key: value}).removeprefix(f"{key} ")).classes("tk-ro")
                return
            low = editor.text_field(
                f"{key} from", "", lambda t: change(number, key, "low", t), placeholder="from"
            )
            high = editor.text_field(
                f"{key} to", "", lambda t: change(number, key, "high", t), placeholder="to"
            )
            unit = ui.label()

        def sync() -> None:
            spec = data.as_map(held())
            low.set_value(data.plain(spec.get("low", spec.get("value"))))
            high.set_value(data.plain(spec.get("high", spec.get("value"))))
            unit.text = data.unit_text(spec.get("unit"))

        self.on_panel(sync)

    def _chart(self, name: str) -> str:
        spec = self.part.entries("characteristics")[name]
        rows = data.bands(spec)
        axis = next((k for r in rows for k in data.as_map(r.get("when"))), None)
        if axis is None:
            return ""
        windows, axis_unit = [], ""
        unit = data.row_unit(rows[0], str(spec.get("unit") or ""))  # one unit for the chart
        for row in rows:
            low, high = data.window(row, unit)
            if low is None or high is None:
                continue
            when = data.as_map(data.as_map(row.get("when")).get(axis))
            axis_unit = axis_unit or data.unit_text(when.get("unit"))
            windows.append(
                Window(
                    start=data.number_of(when.get("low", when.get("value"))),
                    end=data.number_of(when.get("high", when.get("value"))),
                    low=low,
                    high=high,
                )
            )
        if not windows:
            return ""
        return condition_chart_svg(
            windows,
            unit=data.unit_text(unit),
            axis_unit=axis_unit,
            label=f"Allowed range along {axis}",
        )

    def _add_row(self, name: str) -> None:
        number = self.apply(lambda ed: ed.add_row(name))
        if number is not None:
            self.frame.panel.active = "cond"
            self.select(f"c|{name}|{number}")

    def _pin_uses(self, name: str) -> tuple[list[str], list[str]]:
        net = self.part.entries("pins")[name].get("net")
        wires = self.project.wires(self.id, name, net)
        return self.part.specs_at(name), [str(u) for u in wires]

    def _pin_panel(self, name: str) -> None:
        bodies = self.show(
            name,
            [("pin", "Pin"), ("used", "Used by")],
            "part",
            lambda text: self._rename("pins", "p", name, text),
        )
        self.delete_button("Delete", lambda: self._delete("pins", name))

        def text(key: str) -> str:
            found = data.plain(self.part.entries("pins")[name].get(key))
            return found or ("signal" if key == "type" else "")

        def typed(key: str, value: str) -> None:
            self.apply(lambda ed: ed.field("pins", name, key, value.strip()))

        with bodies["pin"]:
            fields = {}
            with el("div", "tk-row2"):
                fields["designator"] = editor.text_field(
                    "Location on the board",
                    "",
                    lambda t: typed("designator", t),
                    placeholder="J1.1",
                )
                fields["net"] = editor.text_field(
                    "Net", "", lambda t: typed("net", t), placeholder="3V3"
                )
            kind = editor.segmented(
                "Type",
                text("type"),
                _PIN_TYPES,
                lambda v: typed("type", v),
            )
            fields["description"] = editor.text_field(
                "Description", "", lambda t: typed("description", t)
            )

        def sync() -> None:
            for key, field in fields.items():
                field.set_value(text(key))
            fields["designator"].set_needed(not text("designator"))
            kind.set_value(text("type"))

        self.on_panel(sync)
        with bodies["used"]:
            specs, wires = self._pin_uses(name)
            used_by(specs, "No spec is at this pin.", "Specs")
            used_by(wires, "Not wired in any fixture.", "Wires")
        self.yaml_view(bodies["yaml"], lambda t: data.entry_lines(t, "pins", name))

    def _bus_panel(self, name: str) -> None:
        bodies = self.show(
            name,
            [("bus", "Bus")],
            "part",
            lambda text: self._rename("signal_groups", "g", name, text),
        )
        self.delete_button("Delete", lambda: self._delete("signal_groups", name))

        def group() -> dict[str, Any]:
            return self.part.entries("signal_groups")[name]

        def signal(number: int, key: str) -> str:
            return str(data.as_map(group()["signals"][number]).get(key) or "")

        def pick(number: int, key: str, value: str) -> None:
            if value != signal(number, key):
                self.apply(lambda ed: ed.signal(name, number, key, value))

        def frequency(text: str) -> None:
            self.apply(lambda ed: ed.frequency(name, data.number(text)))

        def protocol(value: str) -> None:
            if value != str(group().get("protocol") or ""):
                self.apply(lambda ed: ed.field("signal_groups", name, "protocol", value))

        with bodies["bus"]:
            with el("div", "tk-row2"):
                kind = editor.choice(
                    "Protocol", str(group().get("protocol") or ""), list(_PROTOCOLS), protocol
                )
                rate = editor.text_field("Frequency, Hz", "", frequency)
            pins = list(self.part.entries("pins"))
            for number in range(len(data.as_list(group().get("signals")))):
                with el("div", "tk-wq tk-signal"):
                    editor.choice(
                        f"Signal {number + 1} pin",
                        signal(number, "pin"),
                        pins,
                        lambda v, n=number: pick(n, "pin", v),
                    )
                    editor.choice(
                        f"Signal {number + 1} role",
                        signal(number, "role"),
                        list(_ROLES),
                        lambda v, n=number: pick(n, "role", v),
                    )
                    editor.button(
                        icon="x",
                        label=f"Remove signal {number + 1}",
                        on_click=lambda n=number: self.apply(lambda ed: ed.remove_signal(name, n)),
                        ghost=True,
                    )
            editor.button(
                "+ Add a pin",
                lambda: self.apply(lambda ed: ed.add_signal(name)),
                small=True,
            )

        def sync() -> None:
            set_choice(kind, str(group().get("protocol") or ""))
            rate.set_value(data.plain(data.as_map(group().get("parameters")).get("frequency")))

        self.on_panel(sync)
        self.yaml_view(bodies["yaml"], lambda t: data.entry_lines(t, "signal_groups", name))

    def _inherited_value(self, key: str) -> bool:
        return bool(
            self.part.own.get("base") and key not in self.part.own and self.part.all.get(key)
        )

    def _builds_on(self) -> dict[str, str]:
        """The parts this one can build on without going in a circle."""
        parts = self.project.parts

        def leads_back(other: str) -> bool:
            seen: set[str] = set()
            while other and other not in seen:
                if other == self.id:
                    return True
                seen.add(other)
                other = str(parts.get(other, {}).get("base") or "")
            return False

        return {"": "nothing"} | {p: p for p in sorted(parts) if not leads_back(p)}

    def _settings_panel(self) -> None:
        bodies = self.show(self.id, [("set", "Settings")], "part", self.rename_file)
        base = str(self.part.own.get("base") or "")
        fields = {}
        with bodies["set"]:
            choices = self._builds_on()
            if len(choices) > 1:
                editor.choice(
                    "Builds on",
                    base,
                    choices,
                    lambda v: (
                        self.apply(lambda ed: ed.build_on(v))
                        if v != str(self.part.own.get("base") or "")
                        else None
                    ),
                )
            gone = self.part.left_out()
            if gone:
                with el("div", "tk-f"):
                    ui.label(f"Left out from {base or '?'}").classes("tk-lb")
                    with ui.row().classes("gap-1"):
                        for mapping, entry in gone:
                            editor.button(
                                f"{entry} ↺",
                                lambda m=mapping, e=entry: self.apply(lambda ed: ed.restore(m, e)),
                                small=True,
                            )
            for start in range(0, len(_SETTINGS), 2):
                with el("div", "tk-row2"):
                    for key, label in _SETTINGS[start : start + 2]:
                        said = f"{label} (from {base})" if self._inherited_value(key) else label
                        fields[key] = editor.text_field(
                            said,
                            "",
                            lambda t, k=key: self.apply(lambda ed: ed.setting(k, t)),
                        )

        def sync() -> None:
            for key, field in fields.items():
                field.set_value(data.plain(self.part.all.get(key)))

        self.on_panel(sync)
        self.yaml_view(bodies["yaml"])


def _shape(value: Any) -> str:
    """Whether a condition is edited as a from and to, or only shown."""
    if isinstance(value, dict) and "values" not in value:
        return "range"
    return "other"


def _place(problem: EditorProblem) -> tuple[str, str, int]:
    """The entry a problem is about: its map, its name and its condition row."""
    steps = (problem.field or "").replace("[", ".").replace("]", "").split(".")
    if len(steps) < 2 or steps[0] not in data.MAPS:
        return "", "", 0
    row = 0
    if "bands" in steps[2:]:
        after = steps[steps.index("bands") + 1 :]
        row = int(after[0]) if after and after[0].isdigit() else 0
    return steps[0], steps[1], row


def new_part(workspace: Workspace, root: Path) -> None:
    """A new, unsaved part, opened in the editor."""
    page = PartEditorPage("", root, "", "")
    page.ws = workspace
    page.new_file()


@ui.page("/parts/{part_id}/edit")
async def part_editor_page(part_id: str, tab: str = "", select: str = "", new: str = ""):
    await open_page(PartEditorPage(part_id, served_project_root(), tab, select), created=bool(new))
