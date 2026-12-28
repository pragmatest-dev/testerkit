"""The instrument definition editor: what a model measures and supplies, and its channels.

Every change goes to the tab's :class:`~testerkit.editing.Workspace`; nothing is written
until Save. What all editors share is :class:`~testerkit.ui.editor.page.EditorPage`.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from nicegui import ui

from testerkit.api.runner import served_project_root
from testerkit.editing import EditorProblem, Workspace
from testerkit.models.enums import (
    ConnectorType,
    GroundTopology,
    InstrumentType,
    MeasurementFunction,
    TerminalRole,
)
from testerkit.store import definition_files, scan_catalog_entries
from testerkit.ui import editor
from testerkit.ui.editor.controls import Field
from testerkit.ui.editor.elements import el, hit, set_choice, used_by, why
from testerkit.ui.editor.marks import Mark, range_ruler_html
from testerkit.ui.editor.page import EditorPage, open_page
from testerkit.ui.editor.values import UNITS, as_list, as_map, number, plain, unit_text
from testerkit.ui.pages.instruments import editor_data as data

_DIRECTION_CHOICES = {
    "input": "measures it",
    "output": "supplies it",
    "bidir": "does both",
    "transform": "changes it",
}
_SETTINGS = (
    ("name", "Name"),
    ("manufacturer", "Maker"),
    ("model", "Model"),
    ("type", "Type"),
    ("driver", "Driver"),
    ("datasheet", "Datasheet"),
    ("description", "Description"),
)
_REQUIRED = ("manufacturer", "model", "type")
_ACCURACY = (("pct_reading", "% of reading"), ("pct_range", "% of range"), ("absolute", "Fixed"))


class InstrumentEditorPage(EditorPage):
    kind = "instrument"
    folder = "instruments"
    route = "/instruments"
    title = "Instruments"
    hint = "Type in any cell. Marks show what your parts need."
    phone_hint = "Tap a row to change it."
    new_stem = "new_instrument"
    new_content = {"name": "New instrument"}
    new_note = "New instrument. Name the file, then say what it is in Settings"

    def __init__(self, id: str, root: Path, tab: str, select: str) -> None:
        super().__init__(id, root, "channels" if tab == "channels" else "ranges", select)
        self.instrument: data.Instrument
        self.project: data.Project

    # -- what every editor states ----------------------------------------------

    def disk_ids(self) -> set[str]:
        files = definition_files(self.root / "instruments", project_root=self.root)
        return {path.stem for path in files}

    def broken(self) -> list[Any]:
        scan = scan_catalog_entries(project_root=self.root)
        return [p for p in scan.problems if p.id == self.id]

    def read(self) -> None:
        self.instrument = data.Instrument(self.ws, self.id)
        self.project = data.Project(self.ws, self.id)

    def tabs(self) -> list[editor.Tab]:
        return [
            editor.Tab(key="ranges", label="Ranges", count=len(self.instrument.capabilities)),
            editor.Tab(key="channels", label="Channels", count=len(self.instrument.channels)),
        ]

    def tabs_note(self) -> str:
        base = self.instrument.own.get("base")
        return self.instrument.problem or (f"builds on {base}" if base else "")

    def description(self) -> str:
        return str(self.instrument.all.get("description") or "")

    def first(self, tab: str) -> str:
        if tab == "channels":
            names = list(self.instrument.channels)
            return f"h|{names[0]}" if names else "settings"
        return "k|0" if self.instrument.capabilities else "settings"

    def selection(self) -> str:
        kind, _, name = self.selected.partition("|")
        if kind == "k":
            there = name.isdigit() and int(name) < len(self.instrument.capabilities)
        else:
            there = name in self.instrument.channels if kind == "h" else kind == "settings"
        if not there:
            self.selected = self.first(self.tab)
        return self.selected

    def list_key(self) -> Any:
        if self.tab == "ranges":
            return ("ranges", len(self.instrument.capabilities))
        return ("channels", tuple(self.instrument.channels))

    def draw_list(self) -> None:
        self._ranges() if self.tab == "ranges" else self._channels()

    def editor(self) -> data.Editor:
        return data.Editor(self.instrument)

    def named_by(self, id: str) -> list[str]:
        self.project.readable("names this file")
        return self.project.named_by()

    def place(self, problem: EditorProblem) -> tuple[str, str, str]:
        steps = (problem.field or "").replace("[", ".").replace("]", "").split(".")
        if len(steps) > 1 and steps[0] == "channels":
            return "channels", f"h|{steps[1]}", steps[1]
        if len(steps) > 1 and steps[0] == "capabilities" and steps[1].isdigit():
            index = int(steps[1])
            if index < len(self.instrument.capabilities):
                name = data.spaced(self.instrument.capabilities[index].get("function"))
                return "ranges", f"k|{index}", name
        return self.tab, "settings", ""

    # -- the lists -------------------------------------------------------------

    def _ranges(self) -> None:
        with el("div", "tk-kt tk-ranges"):
            if self.instrument.capabilities:
                with el("div", "tk-kh"):
                    for text, classes in (
                        ("What", ""),
                        ("Range, and what your parts need", "tk-barc"),
                        ("From", "tk-r"),
                        ("To", "tk-r"),
                        ("Unit", "tk-un"),
                        ("Accuracy", "tk-r tk-acc"),
                    ):
                        el("span", classes, text)
                for index in range(len(self.instrument.capabilities)):
                    self._range_row(index)
        if not self.instrument.capabilities:
            with el("div", "tk-empty"):
                ui.label("It measures and supplies nothing yet.")
        self.add_line(
            "+ Add something it measures or supplies",
            lambda: self._add(lambda ed: ed.add_capability(self.project.signals)),
        )
        if self.instrument.capabilities:
            with el("div", "tk-legend"):
                for classes, text in (
                    ("tk-mkn", "a value one of your parts needs"),
                    ("tk-mkn tk-bad", "out of this range"),
                ):
                    with el("span"):
                        el("i", classes)
                        ui.label(text).classes("inline")

    def _add(self, change: Callable[[data.Editor], Any]) -> None:
        self.apply(change)
        kind = "k" if self.tab == "ranges" else "h"
        names = (
            range(len(self.instrument.capabilities))
            if kind == "k"
            else list(self.instrument.channels)
        )
        if names:
            self.pick(f"{kind}|{names[-1]}")

    def _range_row(self, index: int) -> None:
        key = f"k|{index}"
        with self.row(key) as row:
            with hit("tk-nm", lambda: self.pick(key)):
                with el("b"):
                    what = ui.label()
                direction = ui.label().classes("tk-pinc")
            with el("span", "tk-barc"):
                ruler = ui.html("", sanitize=False).classes("w-full")
            fields: dict[str, Field] = {}
            for column, label in (("low", "From"), ("high", "To")):
                with el("span", "tk-cel tk-hp") as holder:
                    holder.props["data-col"] = column
                    field = editor.text_field(
                        f"{label}, row {index + 1}",
                        "",
                        lambda text, c=column: self._number(index, c, text),
                        cell=True,
                    )
                    field.element.classes("tk-right")
                    field.element.props["inputmode"] = "decimal"
                    self.cell(key, field)
                    fields[column] = field
            unit = ui.label().classes("tk-un")
            accuracy = ui.label().classes("tk-acc tk-r")
            phone = ui.label().classes("tk-ph")

        def sync() -> None:
            found = self.instrument.capabilities[index]
            row.classes(add="tk-inh") if self.instrument.inherited("capabilities") else row.classes(
                remove="tk-inh"
            )
            what.text = data.spaced(found.get("function"))
            direction.text = data.DIRECTIONS.get(str(found.get("direction")), "")
            _, signal = data.primary(found)
            reach = as_map(signal.get("range"))
            ruler.content = self._ruler(found, reach)
            for column, field in fields.items():
                field.set_value(data.engineering(reach.get(column)))
            unit.text = unit_text(reach.get("unit"))
            words = data.accuracy_words(signal.get("accuracy"), reach.get("unit"))
            accuracy.text = words or "not given"
            accuracy.classes(remove="tk-faint") if words else accuracy.classes(add="tk-faint")
            low, high = reach.get("low"), reach.get("high")
            phone.text = (
                f"{data.with_unit(low, reach.get('unit')) or 'any'} to "
                f"{data.with_unit(high, reach.get('unit')) or 'any'}"
                if reach
                else ""
            )

        self.on_list(sync)

    def _ruler(self, capability: dict[str, Any], reach: dict[str, Any]) -> str:
        unit = reach.get("unit")
        high = data.to_base(reach.get("high"), unit)
        low = data.to_base(reach.get("low"), unit)
        base = high[1] if high else (low[1] if low else "")
        marks = [
            Mark(value=value, label=f"{name}: {data.with_unit(value, found)}")
            for name, value, found in self.project.needs(capability)
            if value == value and (not base or found == base)
        ]
        ends = [m.value for m in marks] + [high[0] if high else 1.0]
        return range_ruler_html(
            low[0] if low else None,
            high[0] if high else None,
            scale=data.scale(base, high[0] if high else max(ends)),
            marks=marks,
        )

    def _number(self, index: int, key: str, text: str) -> None:
        self.apply(lambda ed: ed.range_value(index, key, data.from_engineering(text)))

    def _channels(self) -> None:
        with el("div", "tk-kt tk-channels"):
            if self.instrument.channels:
                with el("div", "tk-kh"):
                    for text, classes in (
                        ("Channel", ""),
                        ("Terminals", ""),
                        ("Connector", ""),
                        ("Ground", ""),
                    ):
                        el("span", classes, text)
                for name in self.instrument.channels:
                    self._channel_row(name)
        if not self.instrument.channels:
            with el("div", "tk-empty"):
                ui.label("It states no channels.")
        self.add_line("+ Add a channel", lambda: self._add(lambda ed: ed.add_channel()))

    def _channel_row(self, name: str) -> None:
        key = f"h|{name}"
        with self.row(key) as row:
            with hit("tk-nm", lambda: self.pick(key)):
                with el("b"):
                    ui.label(name)
                label = ui.label().classes("tk-mute")
            terminals = el("span", "tk-terms")
            with el("span", "tk-cel tk-hp"):
                connector = self._connector(name, cell=True)
            with el("span", "tk-cel tk-hp"):
                ground = self._ground(name, cell=True)

        def sync() -> None:
            found = self.instrument.channels[name]
            row.classes(add="tk-inh") if self.instrument.inherited(
                "channels", name
            ) else row.classes(remove="tk-inh")
            label.text = str(found.get("label") or "")
            terminals.clear()
            with terminals:
                for terminal in as_list(found.get("terminals")):
                    editor.chip(str(terminal))
            set_choice(connector, str(found.get("connector") or ""))
            set_choice(ground, str(found.get("ground") or GroundTopology.SHARED))

        self.on_list(sync)

    def _channel_value(self, name: str, key: str) -> str:
        found = self.instrument.channels.get(name, {}).get(key)
        if key == "ground":
            return str(found or GroundTopology.SHARED)
        return str(found or "")

    def _channel_set(self, name: str, key: str, value: str) -> None:
        if value != self._channel_value(name, key):
            self.apply(lambda ed: ed.channel(name, key, value))

    def _connector(self, name: str, *, cell: bool = False) -> ui.select:
        return editor.choice(
            f"{name} connector" if cell else "Connector",
            self._channel_value(name, "connector"),
            {"": "not set", **{c.value: c.value for c in ConnectorType}},
            lambda v: self._channel_set(name, "connector", v),
            cell=cell,
        )

    def _ground(self, name: str, *, cell: bool = False) -> ui.select:
        return editor.choice(
            f"{name} ground" if cell else "Ground",
            self._channel_value(name, "ground"),
            [g.value for g in GroundTopology],
            lambda v: self._channel_set(name, "ground", v),
            cell=cell,
        )

    # -- the panel -------------------------------------------------------------

    def panel_key(self, key: str) -> Any:
        kind, _, name = key.partition("|")
        if kind == "k":
            found = self.instrument.capabilities[int(name)]
            signal = data.primary(found)[0]
            return (signal, tuple(self._needed_by(found)))
        if kind == "h":
            return tuple(self.project.channel_wires(name))
        return (
            tuple(self.project.builds_on()),
            str(self.instrument.own.get("base") or ""),
            tuple(self.instrument.left_out()),
            tuple(self.project.stations_using()),
        )

    def draw_panel(self, key: str) -> None:
        kind, _, name = key.partition("|")
        if kind == "k":
            self._capability_panel(int(name))
        elif kind == "h":
            self._channel_panel(name)
        else:
            self._settings_panel()

    def _needed_by(self, capability: dict[str, Any]) -> list[str]:
        """The part specs that ask for this, each once."""
        return list(dict.fromkeys(name for name, _, _ in self.project.needs(capability)))

    def _signal(self, index: int) -> tuple[dict[str, Any], dict[str, Any]]:
        signal = data.primary(self.instrument.capabilities[index])[1]
        return signal, as_map(signal.get("range"))

    def _capability_panel(self, index: int) -> None:
        found = self.instrument.capabilities[index]
        bodies = self.show(
            data.spaced(found.get("function")),
            [("range", "Range"), ("acc", "Accuracy"), ("used", "Used by")],
            "instrument",
            None,
        )
        self.delete_button("Delete", lambda: self._delete_capability(index))

        def capability() -> dict[str, Any]:
            return self.instrument.capabilities[index]

        with bodies["range"]:
            with el("div", "tk-row2"):
                function = editor.choice(
                    "What",
                    str(capability().get("function") or ""),
                    [f.value for f in MeasurementFunction],
                    lambda v: (
                        self.apply(lambda ed: ed.function(index, v, self.project.signals))
                        if v != capability().get("function")
                        else None
                    ),
                )
                direction = editor.choice(
                    "It",
                    str(capability().get("direction") or ""),
                    _DIRECTION_CHOICES,
                    lambda v: (
                        self.apply(lambda ed: ed.direction(index, v))
                        if v != capability().get("direction")
                        else None
                    ),
                )
            with el("div", "tk-row2"):
                low = editor.text_field("From", "", lambda t: self._number(index, "low", t))
                high = editor.text_field("To", "", lambda t: self._number(index, "high", t))
                unit = editor.choice(
                    "Unit",
                    str(self._signal(index)[1].get("unit") or ""),
                    list(UNITS),
                    lambda v: (
                        self.apply(lambda ed: ed.range_value(index, "unit", v))
                        if v != str(self._signal(index)[1].get("unit") or "")
                        else None
                    ),
                )
        with bodies["acc"]:
            fields: dict[str, Field] = {}
            with el("div", "tk-row2"):
                for column, label in _ACCURACY:
                    read = data.from_engineering if column == "absolute" else number
                    fields[column] = editor.text_field(
                        label,
                        "",
                        lambda t, c=column, read=read: self.apply(
                            lambda ed: ed.accuracy(index, c, read(t))
                        ),
                    )
            table = el("div", "tk-accuracy")
        with bodies["used"]:
            used_by(
                self._needed_by(capability()),
                "No part needs this.",
                "Part specs",
            )
        self.yaml_view(bodies["yaml"])

        def sync() -> None:
            signal, reach = self._signal(index)
            set_choice(function, str(capability().get("function") or ""))
            set_choice(direction, str(capability().get("direction") or ""))
            set_choice(unit, str(reach.get("unit") or ""))
            low.set_value(data.engineering(reach.get("low")))
            high.set_value(data.engineering(reach.get("high")))
            for column, field in fields.items():
                field.set_value(plain(as_map(signal.get("accuracy")).get(column)))
            fields["absolute"].set_label(f"Fixed, {unit_text(data.fixed_unit(signal))}")
            table.clear()
            with table:
                rows, missing = data.accuracy_table(signal)
                if not rows:
                    why(missing or "Leave it empty if the datasheet does not say.")
                    return
                for at, off in (("At", "Off by up to"), *rows):
                    el("span", "tk-mute" if at == "At" else "", at)
                    el("span", "tk-mute" if at == "At" else "", off)

        self.on_panel(sync)

    def _delete_capability(self, index: int) -> None:
        self.new_item()
        self.apply(lambda ed: ed.delete_capability(index))
        self.frame.panel.close()

    def _channel_panel(self, name: str) -> None:
        bodies = self.show(
            name,
            [("ch", "Channel"), ("used", "Used by")],
            "instrument",
            lambda text: self._rename_channel(name, text),
        )
        self.delete_button("Delete", lambda: self._delete_channel(name))
        with bodies["ch"]:
            label = editor.text_field(
                "Label",
                "",
                lambda t: self.apply(lambda ed: ed.channel(name, "label", t.strip())),
                placeholder="Front panel",
            )
            with el("div", "tk-f"):
                ui.label("Terminals").classes("tk-lb")
                toggles: dict[str, ui.button] = {}
                with el("div", "tk-toggles"):
                    for terminal in TerminalRole:
                        toggles[terminal.value] = editor.button(
                            terminal.value,
                            lambda t=terminal.value: self._toggle(name, t),
                            small=True,
                        )
            with el("div", "tk-row2"):
                connector = self._connector(name)
                ground = self._ground(name)
        with bodies["used"]:
            used_by(self.project.channel_wires(name), "Nothing is wired to it.", "Wires")
        self.yaml_view(bodies["yaml"])

        def sync() -> None:
            found = self.instrument.channels[name]
            label.set_value(str(found.get("label") or ""))
            stated = as_list(found.get("terminals"))
            for terminal, toggle in toggles.items():
                on = terminal in stated
                toggle.classes(add="tk-on") if on else toggle.classes(remove="tk-on")
                toggle.props["aria-pressed"] = "true" if on else "false"
                toggle.update()
            set_choice(connector, str(found.get("connector") or ""))
            set_choice(ground, str(found.get("ground") or GroundTopology.SHARED))

        self.on_panel(sync)

    def _toggle(self, name: str, terminal: str) -> None:
        stated = [str(t) for t in as_list(self.instrument.channels[name].get("terminals"))]
        order = [t.value for t in TerminalRole]
        now = [t for t in order if (t in stated) != (t == terminal)]
        self.apply(lambda ed: ed.channel(name, "terminals", now))

    def _users(self, name: str) -> list[str]:
        self.project.readable(f"uses {name}")
        return self.project.channel_users(name)

    def _delete_channel(self, name: str) -> None:
        self.apply(lambda ed: ed.delete_channel(name, self._users(name)))
        if name not in self.instrument.channels:
            self.frame.panel.close()

    def _rename_channel(self, name: str, text: str) -> None:
        new = self.apply(
            lambda ed: ed.rename_channel(name, text, self._users(name)),
            lambda new: f"h|{new}" if new != name else "",
        )
        if not new or new == name:
            with self.frame.element:
                self.redraw_panel()

    def _settings_panel(self) -> None:
        bodies = self.show(self.id, [("set", "Settings")], "instrument", self.rename_file)
        base = str(self.instrument.own.get("base") or "")
        fields: dict[str, Field] = {}
        kind: ui.select | None = None
        with bodies["set"]:
            choices = self.project.builds_on()
            if choices or base:
                editor.choice(
                    "Builds on",
                    base,
                    {"": "nothing", **{c: c for c in choices}},
                    lambda v: (
                        self.apply(lambda ed: ed.build_on(v))
                        if v != str(self.instrument.own.get("base") or "")
                        else None
                    ),
                )
            gone = self.instrument.left_out()
            if gone:
                with el("div", "tk-f"):
                    ui.label(f"Left out from {base or '?'}").classes("tk-lb")
                    with el("div", "tk-toggles"):
                        for mapping, name in gone:
                            editor.button(
                                f"{name} ↺",
                                lambda m=mapping, n=name: self.apply(lambda ed: ed.restore(m, n)),
                                small=True,
                            )
            for start in range(0, len(_SETTINGS), 2):
                with el("div", "tk-row2"):
                    for key, label in _SETTINGS[start : start + 2]:
                        inherited = base and key not in self.instrument.own
                        inherited = inherited and self.instrument.all.get(key)
                        said = f"{label} (from {base})" if inherited else label
                        if key == "type":
                            kind = editor.choice(
                                said,
                                str(self.instrument.all.get("type") or ""),
                                {"": "needed", **{t.value: t.value for t in InstrumentType}},
                                lambda v: (
                                    self.apply(lambda ed: ed.setting("type", v))
                                    if v != str(self.instrument.all.get("type") or "")
                                    else None
                                ),
                            )
                            continue
                        fields[key] = editor.text_field(
                            said,
                            "",
                            lambda t, k=key: self.apply(lambda ed: ed.setting(k, t)),
                        )
            used_by(self.project.stations_using(), "No station has one.", "Stations")
        self.yaml_view(bodies["yaml"])

        def sync() -> None:
            stated = self.instrument.all
            for key, field in fields.items():
                field.set_value(plain(stated.get(key)))
                field.set_needed(key in _REQUIRED and key not in stated)
            if kind is not None:
                value = str(stated.get("type") or "")
                set_choice(kind, value)
                kind.classes(remove="tk-need") if value else kind.classes(add="tk-need")

        self.on_panel(sync)


def new_instrument(workspace: Workspace, root: Path) -> None:
    """A new, unsaved definition, opened in the editor."""
    page = InstrumentEditorPage("", root, "", "")
    page.ws = workspace
    page.new_file()


@ui.page("/instruments/{instrument_id}/edit")
async def instrument_editor_page(
    instrument_id: str, tab: str = "", select: str = "", new: str = ""
):
    page = InstrumentEditorPage(instrument_id, served_project_root(), tab, select)
    await open_page(page, created=bool(new))
