"""The part editor: a part's specs, pins, buses and settings, edited as a datasheet.

Every change goes to the tab's :class:`~testerkit.editing.Workspace`; nothing is written
until Save. The page is built once and then kept up to date: a list or the panel is built
anew only when what it holds changes, so a field being typed in is left alone.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import quote

from nicegui import background_tasks, run, ui

from testerkit import store
from testerkit.config_errors import ConfigError
from testerkit.editing import (
    EditorProblem,
    FileSave,
    PartialSaveError,
    SaveBlockedError,
    Workspace,
)
from testerkit.models.enums import MeasurementFunction
from testerkit.models.names_and_units import project_condition_names, project_names_and_units
from testerkit.schema_export import FileType
from testerkit.store import scan_parts
from testerkit.ui import editor
from testerkit.ui.editor import session
from testerkit.ui.editor.controls import Field
from testerkit.ui.editor.dialogs import yaml_html
from testerkit.ui.editor.marks import Window, condition_chart_svg, limit_strip_svg
from testerkit.ui.pages.parts import editor_data as data
from testerkit.ui.pages.parts import readings
from testerkit.ui.shared.components import config_error_card, push_url_state

_WAIT = "Saving. Nothing can be changed until it is done."
_UNITS = "V mV uV kV A mA uA ohm kohm Mohm W mW dBm Hz kHz MHz s ms us degC % F uF nF H".split()
_ROLES = ("data", "clock", "chip_select", "strobe", "tx", "rx")
_PROTOCOLS = ("i2c", "spi", "uart", "parallel", "custom")
_PIN_TYPES = {"signal": "Signal", "power": "Power", "ground": "Ground", "reference": "Reference"}
_DIRECTIONS = {"output": "Output", "input": "Input", "bidir": "Both"}
_CELLS = ("low", "middle", "high", "tolerance")
_CELL_NAMES = {"low": "Low", "middle": "Middle", "high": "High", "tolerance": "±"}
_SETTINGS = (
    ("name", "Name"),
    ("part_number", "Part number"),
    ("revision", "Revision"),
    ("datasheet", "Datasheet"),
    ("schematic", "Schematic"),
    ("driver", "Driver"),
    ("description", "Description"),
)

# Enter goes to the same cell of the next row; pasted columns are handed to the page.
_KEYS = """<script>
document.addEventListener("keydown", (event) => {
  if (event.key !== "Enter") return;
  const cell = event.target.closest?.(".tk-list .tk-kr [data-col]");
  if (!cell) return;
  let row = cell.closest(".tk-kr").nextElementSibling;
  row?.querySelector('[data-col="' + cell.dataset.col + '"] input')?.focus();
});
</script>"""
_NAME_IT = "requestAnimationFrame(() => document.querySelector('.tk-tn input')?.select())"
_ROW_CLICK = "(e) => { if (!e.target.closest('button, input, .q-field')) emit(); }"
_PASTE = (
    "(e) => { const t = e.clipboardData.getData('text').replace(/[\\r\\n]+$/, '');"
    " if (/[\\t\\n]/.test(t)) { e.preventDefault(); emit(t); } }"
)


def _el(tag: str, classes: str = "", text: str | None = None) -> ui.element:
    element = ui.element(tag).classes(classes)
    if text is not None:
        with element:
            ui.label(text).classes("inline")
    return element


def _button(classes: str, on_click: Callable[[], Any]) -> ui.element:
    element = ui.element("button").classes(classes)
    element.props["type"] = "button"
    element.on("click", lambda _: on_click())
    return element


def _why(text: str) -> ui.label:
    return ui.label(text).classes("tk-why")


def _uses(found: list[str], none: str, heading: str = "") -> None:
    if heading:
        ui.label(heading).classes("tk-h3")
    if not found:
        _why(none)
        return
    with _el("ul", "tk-ul"):
        for text in found:
            with _el("li"):
                ui.label(text)


class PartEditorPage:
    def __init__(self, part_id: str, root: Path, tab: str, select: str) -> None:
        self.id, self.root = part_id, root
        self.tab = "pins" if tab == "pins" else "specs"
        self.selected = select
        self.ws: Workspace
        self.opened = False
        self.part: data.Part
        self.project: data.Project
        self.recorded: dict[str, tuple[str, list[readings.Reading]]] = {}
        self._asked_for: tuple[str, frozenset[str]] | None = None
        self._placed: dict[str, dict[int, list[float]]] = {}
        self.problems: list[EditorProblem] = []
        self.rows: dict[str, ui.element] = {}
        self._list_key: Any = None
        self._panel_key: Any = None
        self._list_sync: list[Callable[[], None]] = []
        self._panel_sync: list[Callable[[], None]] = []
        self._spec_rows: dict[tuple[str, int], data.SpecRow] = {}
        self._pin_rows: dict[str, data.PinRow] = {}
        self._saving = False
        self.on_disk: set[str] = set()
        """The ids of the part files there are."""

    # -- the page -------------------------------------------------------------

    def build(self, files: list[str]) -> None:
        ui.add_body_html(_KEYS)
        self.frame = editor.EditorFrame(
            title="Parts",
            files=files,
            file=self.id,
            hint="Type in any cell. Paste low, middle, high from a datasheet.",
            phone_hint="Tap a row to change it.",
            tab=self.tab,
            on_file=self._open,
            on_settings=self._settings,
            on_new=self._new,
            on_undo=self.undo,
            on_redo=self.redo,
            on_save=self.save,
            on_tab=self._tab,
            on_problems=self._list_problems,
        )

    def cannot_open(self, broken: list[Any]) -> None:
        """Say why this part is not shown, and what to do."""
        with self.frame.list, _el("div", "tk-empty"):
            if broken:
                config_error_card(
                    [
                        p.model_copy(
                            update={"file": self._short(p.file), "problem": self._short(p.problem)}
                        )
                        for p in broken
                    ]
                )
                ui.label("Correct the file in a text editor, then reload this page.")
            else:
                with _el("h3"):
                    ui.label(f"There is no part {self.id}.")
                ui.label("Pick one from the file list above, or make a new one.")
            ui.link("← Back to Parts", "/parts")

    def start(self, *, created: bool) -> None:
        self.checks = session.Problems(
            self.ws, self.frame.element, self._checked, self._check_failed
        )
        self._read()
        self.opened = True
        if not self.selected:
            self.selected = self._first(self.tab)
        self.render()
        if created:
            self.frame.note.changed("New part. Name the file, then add specs and pins")
            self.frame.panel.open()
            ui.run_javascript(_NAME_IT)  # the cursor in the file's name
        if self.ws.changed():
            self.checks.check()
            if self._moved():
                self._conflict()

    def files(self) -> list[str]:
        """The parts to pick from, with the unsaved new names and without the old ones."""
        changes = [f for f in self.ws.changed() if f.kind == "part"]
        gone = {f.id for f in changes if f.change == "deleted"}
        made = {f.id for f in changes if f.change != "deleted"}
        return sorted((self.on_disk - gone) | made | {self.id})

    def _short(self, text: str) -> str:
        """A message with its paths as seen from the project."""
        return text.replace(f"{self.root.resolve()}{os.sep}", "")

    def _read(self) -> None:
        self.part = data.Part(self.ws, self.id)
        self.project = data.Project(self.ws)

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
        return readings.converted(values, recorded, row.unit)

    # -- changing -------------------------------------------------------------

    def apply(self, change: Callable[[data.Editor], Any]) -> Any:
        """Make one change; say what it did, or why not."""
        with self.frame.element:  # what was clicked may be rebuilt on the way
            if self._saving:
                self.frame.note.refused(_WAIT)
                self.render()
                return None
            editing = data.Editor(self.part)
            try:
                result = change(editing)
            except data.Refused as refused:
                self.frame.note.refused(str(refused))
                result = None
            except ConfigError as exc:
                self.frame.note.refused(self._short(f"{exc.problem}. {exc.fix or ''}".strip()))
                result = None
            else:
                if editing.said:
                    self.frame.note.changed(editing.said)
            self._changed()
            return result

    def _changed(self) -> None:
        self._read()
        self.frame.set_files(self.files(), self.id)
        self.render()
        session.mark_unsaved(bool(self.ws.changed()))
        self.checks.check()

    def undo(self) -> None:
        if self.opened and not self._saving:
            files = self.ws.step_files()
            self._step(self.ws.undo(), files, "Took back a change to")

    def redo(self) -> None:
        if self.opened and not self._saving:
            files = self.ws.step_files(redo=True)
            self._step(self.ws.redo(), files, "Made again a change to")

    def _step(self, label: str | None, files: list[tuple[FileType, str]], said: str) -> None:
        with self.frame.element:  # what was clicked may be rebuilt on the way
            if label is None:
                return
            if self._exists():
                others = [f for f in files if f != ("part", self.id)]
                if others:
                    paths = [store.definition_path(k, i, self.root)[0] for k, i in others]
                    names = ", ".join(self._short(str(p.resolve())) for p in paths)
                    self.frame.note.changed(f"{said} {names}", undo=False)
                else:
                    self.frame.note.clear()
                self._changed()
                return
            session.mark_unsaved(bool(self.ws.changed()))
            found = self.ws.current_id("part", self.id)  # the step renamed this very file
            ui.navigate.to(f"/parts/{quote(found)}/edit?select=settings" if found else "/parts")

    def _exists(self) -> bool:
        try:
            self.ws.content("part", self.id)
        except ConfigError:
            return False
        return True

    # -- drawing --------------------------------------------------------------

    def render(self) -> None:
        self._placed = {}
        self._want_readings()
        self._spec_rows = {(r.name, r.index): r for r in self.part.spec_rows()}
        self._pin_rows = {r.name: r for r in self.part.pin_rows(self.project)}
        specs = len(self.part.entries("characteristics"))
        base = self.part.own.get("base")
        self.frame.set_tabs(
            [
                editor.Tab(key="specs", label="Specs", count=specs),
                editor.Tab(key="pins", label="Pins", count=len(self._pin_rows)),
            ],
            self.tab,
            note=self.part.problem or (f"builds on {base}" if base else ""),
        )
        self.frame.set_description(str(self.part.all.get("description") or ""))
        self._render_list()
        self._render_panel()
        self._render_state()

    def _render_state(self) -> None:
        changed = bool(self.ws.changed())
        new = [p for p in self.problems if not p.existed_before]
        self.frame.set_state(
            can_undo=self.ws.can_undo and not self._saving,
            can_redo=self.ws.can_redo and not self._saving,
            can_save=changed and not new and not self._saving,
            save_hint="Finish what is left first" if new else "Nothing changed",
            left=len(new),
        )

    def _render_list(self) -> None:
        if self.tab == "specs":
            key: Any = ("specs", tuple((r.name, r.index) for r in self._spec_rows.values()))
        else:
            buses = self.part.entries("signal_groups")
            key = ("pins", tuple(self._pin_rows), tuple((n, str(g)) for n, g in buses.items()))
        if key != self._list_key:
            self._list_key = key
            self._list_sync, self.rows = [], {}
            self.frame.list.clear()
            with self.frame.list:
                self._spec_table() if self.tab == "specs" else self._pin_table()
        for sync in self._list_sync:
            sync()
        for name, row in self.rows.items():
            picked = name == self.selected
            row.classes(add="tk-on") if picked else row.classes(remove="tk-on")

    def _row(self, key: str, classes: str) -> ui.element:
        row = _el("div", f"tk-kr {classes}".strip())
        row.on("click", lambda _: self._pick(key), js_handler=_ROW_CLICK)
        self.rows[key] = row
        return row

    def _spec_table(self) -> None:
        with _el("div", "tk-kt tk-specs"):
            with _el("div", "tk-kh"):
                for text, classes in (
                    ("Spec", ""),
                    ("Allowed, and past readings", "tk-barc"),
                    ("Low", "tk-r tk-hp"),
                    ("Middle", "tk-r tk-hp"),
                    ("High", "tk-r tk-hp"),
                    ("±", "tk-r tk-hp"),
                    ("Unit", "tk-un"),
                ):
                    _el("span", classes, text)
            for name, index in self._spec_rows:
                self._spec_row(name, index)
        with _button("tk-addrow", self._add_spec):
            ui.label("+ Add a spec")

    def _spec_row(self, name: str, index: int) -> None:
        key = f"c|{name}|{index}"
        opener = lambda: self._pick(key)  # noqa: E731
        with self._row(key, "tk-sub" if index else "") as row:
            with _button("tk-nm", opener):
                if index:
                    when = ui.label().classes("tk-wh tk-one")
                    pin = None
                else:
                    with _el("b", "tk-one"):
                        ui.label(name)
                    pin = ui.label().classes("tk-pinc")
                    when = ui.label().classes("tk-wh tk-one")
            with _el("span", "tk-barc"):
                strip = ui.html("", sanitize=False).classes("tk-strip")
            fields: dict[str, Field] = {}
            for column in _CELLS:
                with _el("span", "tk-cel tk-hp") as holder:
                    holder.props["data-col"] = column
                    field = editor.text_field(
                        f"{name} {_CELL_NAMES[column]}" + (f" row {index + 1}" if index else ""),
                        "",
                        lambda text, c=column: self._value(name, index, c, text),
                        cell=True,
                    )
                    field.element.classes("tk-right")
                    field.element.props["inputmode"] = "decimal"
                    field.element.on("focus", lambda _: self.select(key))
                    field.element.on(
                        "paste",
                        lambda e: self.apply(lambda ed: ed.paste(name, index, str(e.args))),
                        js_handler=_PASTE,
                    )
                    fields[column] = field
            unit = _el("span", "tk-un")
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
                "middle": found.middle,
                "high": found.high,
                "tolerance": found.tolerance,
            }
            for column, field in fields.items():
                field.set_value(data.plain(cells[column]))
            fields["middle"].set_needed(found.middle is None)
            strip.content = self._strip(found)
            unit_label.text = data.unit_text(found.unit)
            unused.set_visibility(not index and not self.project.spec_steps(name))
            phone.text = self._range_text(found)

        self._list_sync.append(sync)

    def _strip(self, row: data.SpecRow) -> str:
        values = self._readings(row)
        middle = data.number_of(row.middle)
        base = (row.first_low, row.first_high)
        if row.low is not None:
            return limit_strip_svg(
                row.low, row.high, values, base=base if base[0] is not None else None
            )
        if middle is not None:  # no tolerance: the part does not say how it is judged
            return limit_strip_svg(None, None, values, middle=middle)
        return ""

    def _range_text(self, row: data.SpecRow) -> str:
        unit = data.unit_text(row.unit)
        if row.low is not None:
            return f"{data.plain(row.low)} to {data.plain(row.high)} {unit}"
        return f"{data.plain(row.middle) or '?'} {unit}"

    def _value(self, name: str, index: int, column: str, text: str) -> None:
        self.apply(lambda ed: ed.value(name, index, column, text))

    def _pin_table(self) -> None:
        with _el("div", "tk-kt tk-pins"):
            with _el("div", "tk-kh"):
                for text, classes in (
                    ("Pin", ""),
                    ("Location", ""),
                    ("Net", ""),
                    ("Type", "tk-hp"),
                    ("Specs here", "tk-hp"),
                    ("Wired to", "tk-wired"),
                ):
                    _el("span", classes, text)
            for name in self._pin_rows:
                self._pin_row(name)
        with _button("tk-addrow", self._add_pin):
            ui.label("+ Add a pin")
        with _el("div", "tk-ksec"):
            with _el("h3"):
                ui.label("Buses")
            ui.label("pins that work together").classes("tk-mute")
        with _el("div", "tk-buses"):
            for name, group in self.part.entries("signal_groups").items():
                key = f"g|{name}"
                with _button("tk-bus", lambda key=key: self._pick(key)) as bus:
                    self.rows[key] = bus
                    with _el("b"):
                        ui.label(name)
                    frequency = data.as_map(group.get("parameters")).get("frequency")
                    said = str(group.get("protocol") or "")
                    if frequency:
                        said += f", {data.plain(frequency)} Hz"
                    ui.label(said).classes("tk-mute inline ml-1")
                    with _el("span", "tk-bl"):
                        for signal in data.as_list(group.get("signals")):
                            signal = data.as_map(signal)
                            with _el("span"):
                                ui.label(str(signal.get("pin") or "")).classes("inline")
                                with _el("i", "ml-1"):
                                    ui.label(str(signal.get("role") or ""))
            with _button("tk-bus tk-add", self._add_bus):
                ui.label("+ Add a bus")

    def _pin_row(self, name: str) -> None:
        key = f"p|{name}"
        with self._row(key, "") as row:
            with _button("tk-nm", lambda: self._pick(key)):
                dot = _el("i", "tk-pt")
                with _el("b", "tk-one"):
                    ui.label(name)
            fields: dict[str, Field] = {}
            for column, label in (("designator", "Location"), ("net", "Net")):
                with _el("span", "tk-cel") as holder:
                    holder.props["data-col"] = column
                    field = editor.text_field(
                        f"{name} {label}",
                        "",
                        lambda text, c=column: self.apply(
                            lambda ed: ed.field("pins", name, c, text.strip())
                        ),
                        cell=True,
                    )
                    field.element.on("focus", lambda _: self.select(key))
                    fields[column] = field
            with _el("span", "tk-cel tk-hp"):
                kind = editor.choice(
                    f"{name} type",
                    self._pin_rows[name].type,
                    list(_PIN_TYPES),
                    lambda value: self._pin_type(name, value),
                    cell=True,
                )
            with _el("span", "tk-one tk-hp"):
                specs = ui.label().classes("inline")
            with _el("span", "tk-one tk-wired"):
                wired = ui.label().classes("inline")

        def sync() -> None:
            found = self._pin_rows[name]
            row.classes(add="tk-inh") if found.inherited else row.classes(remove="tk-inh")
            dot.classes(replace=f"tk-pt tk-{found.type}")
            fields["designator"].set_value(found.designator)
            fields["designator"].set_needed(not found.designator)
            fields["net"].set_value(found.net)
            _set_choice(kind, found.type)
            said = ", ".join(found.specs) or found.bus
            specs.text = said or "none"
            specs.classes(replace="inline" + ("" if said else " tk-faint"))
            wired.text = ", ".join(found.wired) or "not wired"
            wired.classes(replace="inline" + ("" if found.wired else " tk-faint"))

        self._list_sync.append(sync)

    def _pin_type(self, name: str, value: str) -> None:
        if value != self._pin_rows[name].type:
            self.apply(lambda ed: ed.field("pins", name, "type", value))

    # -- picking ---------------------------------------------------------------

    def _first(self, tab: str) -> str:
        if tab == "pins":
            pins = list(self.part.entries("pins"))
            return f"p|{pins[0]}" if pins else "settings"
        specs = list(self.part.entries("characteristics"))
        return f"c|{specs[0]}|0" if specs else "settings"

    def select(self, key: str) -> None:
        """Show this item in the panel."""
        if self.opened and key != self.selected:
            self.selected = key
            self._render_list()
            self._render_panel()

    def _pick(self, key: str) -> None:
        """A tap on a row: on a phone the panel opens over the list, or closes again."""
        with self.frame.element:  # what was clicked may be rebuilt on the way
            if key == self.selected and self.frame.panel.is_open:
                self.frame.panel.close()
                return
            self.select(key)
            self.frame.panel.open()

    def _tab(self, key: str) -> None:
        if not self.opened:
            return
        self.tab = key
        self.selected = self._first(key)
        push_url_state(f"/parts/{self.id}/edit", {"tab": key if key != "specs" else ""})
        self._render_list()
        self._render_panel()

    def _settings(self) -> None:
        if not self.opened:
            return
        self.select("settings")
        self.frame.panel.open()

    def _open(self, part_id: str) -> None:
        if part_id != self.id:
            ui.navigate.to(f"/parts/{quote(part_id)}/edit")

    def _new(self) -> None:
        if not self._saving:
            new_part(self.ws, self.root)

    def _add_spec(self) -> None:
        name = self.apply(lambda ed: ed.add_spec())
        if name:
            self.frame.panel.active = "spec"
            self._pick(f"c|{name}|0")

    def _add_pin(self) -> None:
        name = self.apply(lambda ed: ed.add_pin())
        if name:
            self._pick(f"p|{name}")

    def _add_bus(self) -> None:
        name = self.apply(lambda ed: ed.add_bus())
        if name:
            self._pick(f"g|{name}")

    # -- the panel -------------------------------------------------------------

    def _selection(self) -> tuple[str, str, int]:
        """The picked item as (kind, name, row); one that is gone gives way to the first."""
        kind, _, rest = self.selected.partition("|")
        name, _, row = rest.partition("|")
        index = int(row) if row.isdigit() else 0
        if kind == "c" and (name, 0) in self._spec_rows:
            return kind, name, index if (name, index) in self._spec_rows else 0
        if kind == "p" and name in self._pin_rows:
            return kind, name, 0
        if kind == "g" and name in self.part.entries("signal_groups"):
            return kind, name, 0
        if kind != "settings":
            self.selected = self._first(self.tab)
            if self.selected != "settings":
                return self._selection()
        return "settings", "", 0

    def _render_panel(self) -> None:
        kind, name, index = self._selection()
        pins = tuple(self.part.entries("pins"))
        if kind == "c":
            rows = data.bands(self.part.entries("characteristics")[name])
            when = tuple(
                tuple((k, _shape(v)) for k, v in data.as_map(r.get("when")).items()) for r in rows
            )
            uses = self._spec_uses(name)
            key: Any = (kind, name, index, pins, when, str(uses))
        elif kind == "p":
            key = (kind, name, str(self._pin_uses(name)))
        elif kind == "g":
            signals = data.as_list(self.part.entries("signal_groups")[name].get("signals"))
            key = (kind, name, len(signals), pins)
        else:
            inherited = tuple(k for k, _ in _SETTINGS if self._inherited_value(k))
            key = (kind, self.part.own.get("base"), tuple(self.part.left_out()), inherited)
        if key != self._panel_key:
            self._panel_key = key
            self._panel_sync = []
            {"c": self._spec_panel, "p": self._pin_panel, "g": self._bus_panel}.get(
                kind, self._settings_panel
            )(name, index)
        for sync in self._panel_sync:
            sync()

    def _yaml_tab(self, body: ui.element, mapping: str, name: str) -> None:
        with body:
            view = ui.html("", sanitize=False).classes("tk-diff tk-yaml")

        def sync() -> None:
            text = self.ws.text("part", self.id)
            view.content = yaml_html(text, data.entry_lines(text, mapping, name))

        self._panel_sync.append(sync)

    def _show(
        self,
        title: str,
        tabs: list[tuple[str, str]],
        icon: str,
        on_rename: Callable[[str], Any] | None,
        sub: str = "",
    ) -> dict[str, ui.element]:
        return self.frame.panel.show(
            title,
            [editor.PanelTab(key=k, label=v, scrolls=k == "yaml") for k, v in tabs]
            + [editor.PanelTab(key="yaml", label="YAML", scrolls=True)],
            icon=icon,
            sub=sub,
            on_rename=on_rename,
        )

    def _delete_button(self, label: str, on_click: Callable[[], Any]) -> None:
        assert self.frame.panel.actions is not None
        with self.frame.panel.actions:
            editor.button(icon="del", label=label, on_click=on_click, ghost=True, small=True)

    def _rename(self, mapping: str, prefix: str, old: str, text: str, suffix: str = "") -> None:
        new = self.apply(lambda ed: ed.rename(self.project, mapping, old, text))
        if new and new != old:
            self.select(f"{prefix}|{new}{suffix}")
        else:
            self._panel_key = None  # put the old name back in the title
            self._render_panel()

    def _rename_file(self, text: str) -> None:
        with self.frame.element:  # what was clicked may be rebuilt on the way
            try:
                if self._saving:
                    raise data.Refused(_WAIT)
                new = data.Editor(self.part).rename_file(self.project, text)
            except data.Refused as refused:
                self.frame.note.refused(str(refused))
                new = self.id
            if new != self.id:
                session.mark_unsaved(bool(self.ws.changed()))
                ui.navigate.to(f"/parts/{quote(new)}/edit?select=settings")
                return
            self._panel_key = None  # put the old name back in the title
            self._render_panel()

    def _delete(self, mapping: str, name: str) -> None:
        self.apply(lambda ed: ed.delete(self.project, mapping, name))

    def _spec_uses(self, name: str) -> tuple[list[str], str, list[str]]:
        spec = self.part.entries("characteristics")[name]
        pin = str(spec.get("pin") or "")
        net = self.part.entries("pins").get(pin, {}).get("net")
        wires = self.project.wires(self.id, pin, net) if pin else []
        return [str(u) for u in self.project.spec_steps(name)], pin, [str(u) for u in wires]

    def _spec_panel(self, name: str, index: int) -> None:
        row = self._spec_rows[(name, index)]
        bodies = self._show(
            name,
            [("spec", "Spec"), ("cond", "Conditions"), ("used", "Used by")],
            "part",
            lambda text: self._rename("characteristics", "c", name, text, "|0"),
            sub=row.when if index else "",
        )
        if index:
            self._delete_button(
                "Delete this row", lambda: self.apply(lambda ed: ed.delete_row(name, index))
            )
        else:
            self._delete_button("Delete", lambda: self._delete("characteristics", name))

        def spec() -> dict[str, Any]:
            return self.part.entries("characteristics")[name]

        def text(key: str) -> str:
            return data.plain(spec().get(key))

        def pick(key: str, value: str) -> None:
            if value != text(key):
                self.apply(lambda ed: ed.field("characteristics", name, key, value))

        with bodies["spec"]:
            fields = {}
            with _el("div", "tk-row2"):
                for column in _CELLS:
                    fields[column] = editor.text_field(
                        _CELL_NAMES[column],
                        "",
                        lambda t, c=column: self._value(name, index, c, t),
                        placeholder="2%" if column == "tolerance" else "",
                    )
            hint = _why("")
            with _el("div", "tk-row2"):
                function = editor.choice(
                    "What it is",
                    text("function"),
                    [f.value for f in MeasurementFunction],
                    lambda v: pick("function", v),
                )
                units = list(dict.fromkeys([*_UNITS, *project_names_and_units().units]))
                unit = editor.choice("Unit", text("unit"), units, lambda v: pick("unit", v))
            direction = editor.segmented(
                "At the part this is an",
                text("direction"),
                _DIRECTIONS,
                lambda v: pick("direction", v),
            )
            with _el("div", "tk-row2"):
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
            cells = [found.low, found.middle, found.high, found.tolerance]
            for field, value in zip(fields.values(), cells, strict=True):
                field.set_value(data.plain(value))
            fields["middle"].set_needed(found.middle is None)
            hint.set_visibility(found.low is None and found.middle is not None)
            band = data.bands(spec())[index]
            if not band.get("accuracy"):
                hint.text = (
                    f"No tolerance here. A step can still use it as “at most "
                    f"{data.plain(found.middle)} {data.unit_text(found.unit)}”, or bring its own "
                    "tolerance."
                )
            elif isinstance(found.middle, str):
                hint.text = (
                    f"“{found.middle}” is text to a run, so it judges nothing. "
                    "Write the middle as a plain number."
                )
            else:
                hint.text = "This tolerance cannot be read, so no range is drawn."
            _set_choice(function, text("function"))
            _set_choice(unit, text("unit"))
            direction.set_value(text("direction"))
            _set_choice(pin, text("pin"))
            interface = any(spec().get(k) for k in ("pin", "pins", "net", "signal_group"))
            pin.classes(remove="tk-need") if interface else pin.classes(add="tk-need")
            ref.set_value(text("datasheet_ref"))

        self._panel_sync.append(sync)
        with bodies["cond"]:
            self._conditions(name, index)
        with bodies["used"]:
            steps, at, wires = self._spec_uses(name)
            _uses(steps, "No step uses this spec yet. Pick it as a limit in a step: “from part”.")
            _uses(wires, "Its pin is not wired in any fixture.", "Wired by")
        self._yaml_tab(bodies["yaml"], "characteristics", name)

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
        self._panel_sync.append(lambda: _set_content(chart, self._chart(name)))
        for number, row in enumerate(rows):
            when = data.as_map(row.get("when"))
            with _el("div", "tk-crow tk-on" if number == index else "tk-crow"):
                with _el("div", "tk-ln1"):
                    with _el("b"):
                        ui.label(
                            "Everywhere else" if not number and not when else f"Row {number + 1}"
                        )
                    said = ui.label().classes("tk-mute")
                for key, value in when.items():
                    self._condition(name, number, str(key), value, names, change)
                if number or when or len(rows) == 1:  # not the "Everywhere else" row
                    more = [n for n in names if n not in when]
                    with _el("div", "tk-add2"):
                        editor.choice(
                            "Add a condition",
                            "",
                            {"": "+ Condition"} | {n: n for n in more},
                            lambda v, n=number: change(n, "", "name", v) if v else None,
                        )

            def sync(said: ui.label = said, number: int = number) -> None:
                found = self._spec_rows[(name, number)]
                said.text = self._range_text(found) if found.low is not None or found.middle else ""

            self._panel_sync.append(sync)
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

        self._panel_sync.append(sync_problems)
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

        with _el("div", "tk-wq"):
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

        self._panel_sync.append(sync)

    def _chart(self, name: str) -> str:
        spec = self.part.entries("characteristics")[name]
        rows = data.bands(spec)
        axis = next((k for r in rows for k in data.as_map(r.get("when"))), None)
        if axis is None:
            return ""
        windows, axis_unit = [], ""
        for row in rows:
            low, high = data.window(row)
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
            unit=data.unit_text(spec.get("unit")),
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

    def _pin_panel(self, name: str, index: int) -> None:
        bodies = self._show(
            name,
            [("pin", "Pin"), ("used", "Used by")],
            "part",
            lambda text: self._rename("pins", "p", name, text),
        )
        self._delete_button("Delete", lambda: self._delete("pins", name))

        def text(key: str) -> str:
            found = data.plain(self.part.entries("pins")[name].get(key))
            return found or ("signal" if key == "type" else "")

        def typed(key: str, value: str) -> None:
            self.apply(lambda ed: ed.field("pins", name, key, value.strip()))

        with bodies["pin"]:
            fields = {}
            with _el("div", "tk-row2"):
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

        self._panel_sync.append(sync)
        with bodies["used"]:
            specs, wires = self._pin_uses(name)
            _uses(specs, "No spec is at this pin.", "Specs")
            _uses(wires, "Not wired in any fixture.", "Wires")
        self._yaml_tab(bodies["yaml"], "pins", name)

    def _bus_panel(self, name: str, index: int) -> None:
        bodies = self._show(
            name,
            [("bus", "Bus")],
            "part",
            lambda text: self._rename("signal_groups", "g", name, text),
        )
        self._delete_button("Delete", lambda: self._delete("signal_groups", name))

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
            with _el("div", "tk-row2"):
                kind = editor.choice(
                    "Protocol", str(group().get("protocol") or ""), list(_PROTOCOLS), protocol
                )
                rate = editor.text_field("Frequency, Hz", "", frequency)
            pins = list(self.part.entries("pins"))
            for number in range(len(data.as_list(group().get("signals")))):
                with _el("div", "tk-wq tk-signal"):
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
            _set_choice(kind, str(group().get("protocol") or ""))
            rate.set_value(data.plain(data.as_map(group().get("parameters")).get("frequency")))

        self._panel_sync.append(sync)
        self._yaml_tab(bodies["yaml"], "signal_groups", name)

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

    def _settings_panel(self, _name: str, _index: int) -> None:
        bodies = self._show(self.id, [("set", "Settings")], "part", self._rename_file)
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
                with _el("div", "tk-f"):
                    ui.label(f"Left out from {base or '?'}").classes("tk-lb")
                    with ui.row().classes("gap-1"):
                        for mapping, entry in gone:
                            editor.button(
                                f"{entry} ↺",
                                lambda m=mapping, e=entry: self.apply(lambda ed: ed.restore(m, e)),
                                small=True,
                            )
            for start in range(0, len(_SETTINGS), 2):
                with _el("div", "tk-row2"):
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

        self._panel_sync.append(sync)
        with bodies["yaml"]:
            view = ui.html("", sanitize=False).classes("tk-diff tk-yaml")
        self._panel_sync.append(
            lambda: _set_content(view, yaml_html(self.ws.text("part", self.id)))
        )

    # -- problems and saving ---------------------------------------------------

    def _checked(self, problems: list[EditorProblem]) -> None:
        self.problems = problems
        for sync in self._panel_sync:
            sync()
        self._render_state()

    def _check_failed(self, reason: str) -> None:
        self.frame.note.refused(f"The changes could not be checked: {reason}")

    def _list_problems(self) -> None:
        def shown(problem: EditorProblem) -> editor.Problem:
            mapping, name, _ = _place(problem)
            text = f"{name}: {problem.problem}" if mapping else problem.problem
            folder = Path(problem.file).parts[0]
            kinds = {"parts": "part", "fixtures": "fixture", "stations": "station"}
            kinds |= {"instruments": "instrument", "assets": "asset"}
            return editor.Problem(text=text, file=Path(problem.file).stem, kind=kinds.get(folder))

        new = [p for p in self.problems if not p.existed_before]
        old = [p for p in self.problems if p.existed_before]
        items = [shown(p) for p in new]
        before = [shown(p) for p in old]
        listed = dict(zip(map(id, [*items, *before]), [*new, *old], strict=True))
        editor.problem_list(items, lambda p: self._go_to(listed[id(p)]), before=before)

    def _go_to(self, problem: EditorProblem) -> None:
        with self.frame.element:  # what was clicked may be rebuilt on the way
            path = Path(problem.file)
            if path.parts[0] != "parts":
                fix = f" {problem.fix}" if problem.fix else ""
                self.frame.note.changed(f"In {problem.file}: {problem.problem}.{fix}", undo=False)
                return
            mapping, name, row = _place(problem)
            key = {"characteristics": f"c|{name}|{row}", "pins": f"p|{name}"}.get(
                mapping, f"g|{name}" if mapping else "settings"
            )
            if path.stem != self.id:
                ui.navigate.to(f"/parts/{quote(path.stem)}/edit?select={quote(key)}")
                return
            tab = "pins" if mapping in ("pins", "signal_groups") else "specs"
            if tab != self.tab:
                self.tab = tab
                self.render()
            self.selected = ""
            self._pick(key)

    def _moved(self) -> list[Path]:
        """The files changed on disk since their unsaved changes were started."""
        moved = []
        for change in self.ws.preview():
            source = change.renamed_from if isinstance(change, FileSave) else None
            found = store.read_definition_bytes(source or change.path)
            now = None if found is None else store.version_of(found)
            if now != change.version or (source and change.path.exists()):
                moved.append(source or change.path)
        return moved

    def _conflict(self, reason: str = "") -> None:
        names = ", ".join(str(p.relative_to(self.root)) for p in self._moved())
        said = self._short(reason or f"{names} changed on disk after you started editing.")
        with ui.dialog().classes("tk-dialog") as dialog, ui.card().classes("tk-card"):
            with _el("h2"):
                ui.label("Saving is refused")
            ui.label(
                f"{said} To go on, drop all unsaved changes and read the files again, "
                "then make your changes once more."
            ).classes("tk-path")
            with _el("div", "tk-actions"):
                editor.button("Keep editing", dialog.close)
                editor.button("Drop my changes and read again", self._discard, primary=True)
        dialog.open()

    def _discard(self) -> None:
        self.ws.discard()
        session.mark_unsaved(False)
        ui.navigate.to(f"/parts/{quote(self.id)}/edit")

    def _diffs(self) -> list[editor.FileDiff]:
        """What a save would write, as the dialog shows it."""
        files = []
        for change in self.ws.preview():
            name = self._short(str(change.path))
            if isinstance(change, FileSave) and change.renamed_from:
                name = f"{self._short(str(change.renamed_from))} → {name}"
            files.append(editor.FileDiff(path=name, diff=change.diff))
        return files

    def save(self) -> None:
        if not self.opened or self._saving:
            return
        with self.frame.element:
            files = self._diffs()
            if not files:
                self.frame.note.refused("Nothing changed, so there is nothing to save.")
            elif any(not p.existed_before for p in self.problems):
                self._list_problems()
            else:
                editor.save_dialog(files, lambda: self._write(files))

    def _block(self, saving: bool) -> None:
        """No field takes anything while a save runs."""
        self._saving = saving
        element = self.frame.element
        element.props(add="inert") if saving else element.props(remove="inert")

    async def _write(self, shown: list[editor.FileDiff]) -> None:
        with self.frame.element:  # what was clicked may be rebuilt on the way
            if self._saving:
                return
            files = self._diffs()
            if files != shown:  # changed since the dialog opened: show it and ask again
                if files:
                    editor.save_dialog(files, lambda: self._write(files), changed=True)
                else:
                    self.frame.note.refused("Nothing changed, so there is nothing to save.")
                return
            self._block(True)
            self._render_state()
            try:
                written = await run.io_bound(self.ws.save)
            except store.StaleVersionError as exc:
                self._conflict(f"{Path(str(exc.file)).name}: {exc.problem}.")
            except SaveBlockedError as exc:
                self.problems = exc.problems
                self._list_problems()
            except PartialSaveError as exc:
                self.frame.note.refused(self._short(exc.problem))
            except ConfigError as exc:
                file = Path(str(exc.file)).name if exc.file else ""
                said = f"{file}: {exc.problem}. {exc.fix or ''}".strip(": ")
                self.frame.note.refused(self._short(said))
            else:
                count = len(written or [])
                self.problems = [p for p in self.problems if p.existed_before]
                session.mark_unsaved(bool(self.ws.changed()))
                self.frame.note.changed(
                    f"Saved {count} file{'' if count == 1 else 's'}", undo=False
                )
                self.on_disk = _part_ids(self.root)
                self._read()
                self.frame.set_files(self.files(), self.id)
            finally:
                self._block(False)
            self.render()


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


def _set_choice(select: ui.select, value: str) -> None:
    """Show ``value``, also one the list does not have."""
    if select.value != value:
        if value not in select.options:
            select.options = {value: value} | dict(select.options)
            select.update()
        select.value = value


def _set_content(element: ui.html, content: str) -> None:
    element.content = content


def _part_ids(root: Path) -> set[str]:
    scan = scan_parts(project_root=root)
    return {p.id for p in scan.items} | {p.id for p in scan.problems if p.id}


def new_part(workspace: Workspace, root: Path) -> None:
    """A new, unsaved part, opened in the editor."""
    taken = {p.id for p in scan_parts(project_root=root).items}
    taken |= {f.id for f in workspace.changed() if f.kind == "part"}
    number = 1
    while True:
        name = "new_part" if number == 1 else f"new_part_{number}"
        number += 1
        if name in taken:
            continue
        try:
            workspace.new("part", name, {"name": "New part"})
        except ConfigError:
            continue
        break
    session.mark_unsaved(True)
    ui.navigate.to(f"/parts/{quote(name)}/edit?select=settings&new=1")


@ui.page("/parts/{part_id}/edit")
async def part_editor_page(part_id: str, tab: str = "", select: str = "", new: str = ""):
    root = Path.cwd()
    scan = scan_parts(project_root=root)
    ids = sorted({p.id for p in scan.items} | {p.id for p in scan.problems if p.id})
    page = PartEditorPage(part_id, root, tab, select)
    page.on_disk = set(ids)
    page.build(
        sorted({*ids, part_id})
    )  # before connecting: the page's scripts only run when they come with it
    await ui.context.client.connected()
    page.ws = workspace = session.workspace(root)
    fresh = not workspace.changed()
    if fresh:
        workspace.discard()  # nothing to keep: read the files as they are now
    if workspace.changed():
        found = workspace.current_id("part", part_id)
        if found and found != part_id:  # renamed, not saved yet: go where it is now
            ui.navigate.to(f"/parts/{quote(found)}/edit")
            return
    unsaved = {f.id for f in workspace.changed() if f.kind == "part" and f.change != "deleted"}
    page.frame.set_files(page.files(), part_id)
    broken = [p for p in scan.problems if p.id == part_id]
    if part_id not in unsaved and (broken or part_id not in ids):
        page.cannot_open(broken)
    else:
        try:
            page.start(created=bool(new))
        except ConfigError as exc:
            said = f"{exc.problem}. Correct the file, then reload this page."
            page.frame.note.refused(page._short(said))
    if fresh and await session.lost_changes():
        page.frame.note.refused(session.LOST)
