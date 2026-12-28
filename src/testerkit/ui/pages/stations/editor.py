"""The station editor: a station's instruments as cards, and the stations side by side.

Every change goes to the tab's :class:`~testerkit.editing.Workspace`; nothing is written
until Save. What all editors share is :class:`~testerkit.ui.editor.page.EditorPage`. No
instrument is contacted from this page.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from html import escape
from pathlib import Path
from typing import Any
from urllib.parse import quote
from zoneinfo import available_timezones

from nicegui import ui

from testerkit.api.runner import served_project_root
from testerkit.editing import EditorProblem, Workspace
from testerkit.models.asset import StationAsset
from testerkit.models.enums import InstrumentType
from testerkit.store import (
    definition_files,
    scan_assets,
    scan_stations,
    station_address_error,
)
from testerkit.ui import editor
from testerkit.ui.editor import session
from testerkit.ui.editor.calibration import calibration
from testerkit.ui.editor.controls import Field
from testerkit.ui.editor.elements import el, hit, set_choice, used_by, why
from testerkit.ui.editor.page import EditorPage, open_page
from testerkit.ui.editor.project import folder_contents
from testerkit.ui.editor.references import builds_on
from testerkit.ui.editor.values import plain
from testerkit.ui.pages.stations import editor_data as data

_SETTINGS = (
    ("name", "Name"),
    ("location", "Location"),
    ("hostname", "Computer name"),
    ("timezone", "Time zone"),
    ("manufacturer", "Maker"),
    ("model", "Model"),
    ("revision", "Revision"),
    ("description", "Description"),
)


def _elapsed(last: date | None, due: date | None, today: date) -> int:
    """How much of the calibration period has gone, in percent; 0 when it is not known."""
    if due is None:
        return 0
    if due < today:
        return 100
    if last is None or due <= last:
        return 0
    return round(min(max((today - last).days / (due - last).days, 0), 1) * 100)


class StationEditorPage(EditorPage):
    kind = "station"
    folder = "stations"
    route = "/stations"
    title = "Stations"
    hint = "Pick an instrument to set it up."
    phone_hint = "Tap an instrument to set it up."
    new_stem = "new_station"
    new_content = {"name": "New station"}
    new_note = "New station. Name the file, then add its instruments"

    def __init__(self, id: str, root: Path, tab: str, select: str) -> None:
        super().__init__(id, root, "compare" if tab == "compare" else "instruments", select)
        self.station: data.Station
        self.project: data.Project
        self.cards: list[data.Card] = []
        self.today: date = datetime.now(UTC).date()

    # -- what every editor states ----------------------------------------------

    def file_notes(self) -> list[str]:
        """The addresses this station's copies lack, as saved: ``validate``'s own check."""
        assets = scan_assets(project_root=self.root, skip_broken_definitions=True).items
        errors = [
            station_address_error(asset, project_root=self.root)
            for asset in assets
            if isinstance(asset, StationAsset) and asset.station == self.id
        ]
        return [
            f"assets/{error.file.name}: {error.problem}. {error.fix}"
            for error in errors
            if error and error.file
        ]

    def disk_ids(self) -> set[str]:
        files = definition_files(self.root / "stations", project_root=self.root)
        return {path.stem for path in files}

    def broken(self) -> list[Any]:
        scan = scan_stations(project_root=self.root)
        # a role whose definition is gone is repaired here, by picking another one
        return [
            p
            for p in scan.problems
            if p.id == self.id and not p.problem.startswith("there is no instrument definition")
        ]

    def read(self) -> None:
        self.station = data.Station(self.ws, self.id)
        self.project = data.Project(self.ws, self.id)
        self.cards = [
            self.project.card(self.id, role, config, self.station.inherited(role))
            for role, config in self.station.roles.items()
        ]

    def tabs(self) -> list[editor.Tab]:
        return [
            editor.Tab(key="instruments", label="Instruments", count=len(self.station.roles)),
            editor.Tab(key="compare", label="Compare stations"),
        ]

    def tabs_note(self) -> str:
        base = self.station.own.get("base")
        return self.station.problem or (f"builds on {base}" if base else "")

    def description(self) -> str:
        return str(self.station.all.get("description") or "")

    def first(self, tab: str) -> str:
        roles = list(self.station.roles)
        return f"r|{roles[0]}" if roles else "settings"

    def selection(self) -> str:
        kind, _, name = self.selected.partition("|")
        if (kind == "r" and name not in self.station.roles) or kind not in ("r", "settings"):
            self.selected = self.first(self.tab)
        return self.selected

    def list_key(self) -> Any:
        if self.tab == "instruments":
            return ("instruments", tuple(self.cards))
        return ("compare", tuple(self._columns()))

    def draw_list(self) -> None:
        self._cards() if self.tab == "instruments" else self._compare()

    def editor(self) -> data.Editor:
        return data.Editor(self.station)

    def named_by(self, id: str) -> list[str]:
        self.project.readable("names this file")
        return self.project.named_by()

    def place(self, problem: EditorProblem) -> tuple[str, str, str]:
        steps = (problem.field or "").split(".")
        if len(steps) > 1 and steps[0] == "instruments" and steps[1] in self.station.roles:
            return "instruments", f"r|{steps[1]}", steps[1]
        return self.tab, "settings", ""

    # -- the lists -------------------------------------------------------------

    def _cards(self) -> None:
        with el("div", "tk-roles"):
            for card in self.cards:
                self._card(card)
            with hit("tk-role tk-add", self._add_role):
                ui.label("+ Add an instrument")

    def _card(self, card: data.Card) -> None:
        key = f"r|{card.role}"
        with self.row(key, "tk-role tk-inh" if card.inherited else "tk-role"):
            with el("div", "tk-rh"):
                with hit("tk-nm", lambda: self.pick(key)):
                    with el("b"):
                        ui.label(card.role)
                el("span", "tk-mute tk-what", card.what)
                if card.mock:
                    editor.chip("simulated", "act")
                if card.inherited:
                    editor.chip(f"from {self.station.own.get('base')}")
            said = card.address or "no address"
            tone = "tk-warn" if card.needs_address else "tk-mute"
            el("div", f"tk-mono tk-address {'' if card.address else tone}", said)
            self._calibration_bar(card)
            if card.channels:
                with el("div", "tk-chs"):
                    for channel, pins in card.channels:
                        with el("span", "tk-used" if pins else ""):
                            with el("b"):
                                ui.label(channel)
                            if pins:
                                ui.label(pins).classes("inline")

    def _calibration_bar(self, card: data.Card) -> None:
        tone, words = calibration(card.due, self.today)
        if not card.asset:
            words = f"no asset file for {card.serial}" if card.serial else "no serial number"
        gone = _elapsed(card.last, card.due, self.today)
        with el("div", "tk-cbar"):
            ui.html(
                f'<i class="tk-kbar {escape(tone)}" aria-hidden="true">'
                f'<u style="width:{gone}%"></u></i>',
                sanitize=False,
                tag="span",
            )
            el("span", f"tk-{tone or 'mute'}", words)

    def _columns(self) -> list[tuple[str, str, str, tuple[tuple[str, Any], ...]]]:
        """Each station as a column of the comparison: id, name, base and its role cells."""
        found = []
        contents = folder_contents(self.ws, "stations")
        for name in sorted(contents):
            if name == self.id:
                station = self.station
            else:
                station = data.Station(self.ws, name)
            cells = []
            for role, config in station.roles.items():
                card = self.project.card(name, role, config, station.inherited(role))
                model = card.what.split(",")[0] or "?"
                tone, words = calibration(card.due, self.today)
                late = words if card.due and (card.due - self.today).days < 30 else ""
                cells.append((role, (model, card.serial or "no serial", tone, late)))
            title = str(station.all.get("name") or name)
            found.append((name, title, str(station.own.get("base") or ""), tuple(cells)))
        return found

    def _compare(self) -> None:
        columns = self._columns()
        roles = list(dict.fromkeys(role for c in columns for role, _ in c[3]))
        with el("div", "tk-compare"):
            with el("table"):
                with el("tr"):
                    el("th")
                    for name, title, base, _ in columns:
                        with el("th", "tk-here" if name == self.id else ""):
                            with hit("tk-nm", lambda n=name: self._open(n)):
                                ui.label(title)
                            if base:
                                el("span", "tk-mute", f"on {base}")
                for role in roles:
                    with el("tr"):
                        el("th", "", role)
                        for name, _, _, cells in columns:
                            cell = dict(cells).get(role)
                            with el("td", "tk-here" if name == self.id else "") as place:
                                if name == self.id and cell is not None:
                                    self.rows[f"r|{role}"] = place  # marked when picked
                                if cell is None:
                                    el("span", "tk-faint", "none")
                                    continue
                                model, serial, tone, late = cell
                                with hit("tk-cellpick", lambda n=name, r=role: self._go(n, r)):
                                    with el("b"):
                                        ui.label(model)
                                    with el("span", "tk-mute"):
                                        ui.label(serial).classes("inline")
                                        if late:
                                            el("span", f"tk-{tone} ml-1", late)

    def _go(self, station: str, role: str) -> None:
        if station == self.id:
            self.pick(f"r|{role}")
            return
        ui.navigate.to(f"{self.url(station)}?tab=compare&select={quote(f'r|{role}')}")

    def _add_role(self) -> None:
        self.apply(lambda ed: ed.add_role())
        if self.station.roles:
            self.pick(f"r|{list(self.station.roles)[-1]}")

    # -- the panel -------------------------------------------------------------

    def panel_key(self, key: str) -> Any:
        kind, _, role = key.partition("|")
        if kind == "r":
            config = self.station.roles[role]
            definition = str(config.get("definition") or "")
            return (
                definition,
                tuple(self.project.definitions),
                tuple(self.project.serials(definition)),
                tuple(r.method for r in data.readings(config)),
                tuple(self.project.wired(role)),
                self.station.overrides(role),
                asset.id if (asset := self.project.asset_of(config)) else "",
            )
        return (
            str(self.station.own.get("base") or ""),
            tuple(self.station.left_out()),
            tuple(sorted(folder_contents(self.ws, "stations"))),
        )

    def draw_panel(self, key: str) -> None:
        kind, _, role = key.partition("|")
        self._role_panel(role) if kind == "r" else self._settings_panel()

    def _role_panel(self, role: str) -> None:
        bodies = self.show(
            role,
            [("set", "Settings"), ("mock", "Simulated readings"), ("used", "Used by")],
            "station",
            lambda text: self._rename_role(role, text),
        )
        if self.station.overrides(role):
            assert self.frame.panel.actions is not None
            with self.frame.panel.actions:
                editor.button(
                    f"↺ {self.station.own.get('base')}",
                    lambda: self.apply(lambda ed: ed.back_to_base(role)),
                    ghost=True,
                    small=True,
                )
        self.delete_button("Delete", lambda: self._delete_role(role))
        with bodies["set"]:
            self._role_settings(role)
        with bodies["mock"]:
            self._readings(role)
        with bodies["used"]:
            used_by(self.project.wired(role), "No fixture uses this instrument.", "Wires")
        self.yaml_view(bodies["yaml"])

    def _config(self, role: str) -> dict[str, Any]:
        return self.station.roles.get(role, {})

    def _set_role(self, role: str, key: str, value: Any) -> None:
        self.apply(lambda ed: ed.role(role, key, value))

    def _type_of(self, definition: str) -> str:
        found = self.project.instruments.get(definition)
        return found.type if found else ""

    def _role_settings(self, role: str) -> None:
        config = self._config(role)
        definition = str(config.get("definition") or "")

        def pick(value: str) -> None:
            if value != str(self._config(role).get("definition") or ""):
                self.apply(lambda ed: ed.definition(role, value, self._type_of(definition)))

        picker = editor.choice(
            "Instrument",
            definition,
            {"": "not in the list"}
            | {name: self.project.label(name) for name in sorted(self.project.definitions)},
            pick,
        )
        kind: ui.select | None = None
        if not definition:
            kind = editor.choice(
                "Type",
                str(config.get("type") or ""),
                {"": "needed", **{t.value: t.value for t in InstrumentType}},
                lambda v: (
                    self._set_role(role, "type", v)
                    if v != str(self._config(role).get("type") or "")
                    else None
                ),
            )
        address = editor.text_field(
            "Address",
            "",
            lambda t: self._set_role(role, "resource_name", t.strip()),
            placeholder="TCPIP::…::INSTR",
        )
        address.element.classes("tk-mono")
        found = self.project.instruments.get(definition)
        inherited = found.driver if found and found.driver else ""
        with el("div", "tk-row2"):
            serial = editor.text_field(
                "Serial number",
                "",
                lambda t: self._set_role(role, "serial_number", t.strip()),
            )
            label = (
                "Driver"
                if config.get("driver") or not inherited
                else (f"Driver (from {definition})")
            )
            driver = editor.text_field(
                label,
                "",
                lambda t: self._set_role(role, "driver", t.strip()),
                placeholder=inherited,
            )
        serials = self.project.serials(definition) if definition else []
        if serials:
            self._serial_list(role, serial, serials)
        asset = self.project.asset_of(config)
        if asset is not None:
            _, words = calibration(asset.cal_due, self.today)
            ui.link(f"Calibration: {words} ›", f"/assets/edit?select={quote(asset.id)}").classes(
                "tk-link"
            )
        use = editor.segmented(
            "Use it",
            "sim" if config.get("mock") else "real",
            {"real": "For real", "sim": "Always simulated"},
            lambda v: self.apply(lambda ed: ed.simulate(role, v == "sim")),
        )

        def sync() -> None:
            now = self._config(role)
            set_choice(picker, str(now.get("definition") or ""))
            if kind is not None:
                value = str(now.get("type") or "")
                set_choice(kind, value)
                kind.classes(remove="tk-need") if value else kind.classes(add="tk-need")
            address.set_value(str(now.get("resource_name") or ""))
            address.set_needed(not self.project.openable(now))
            serial.set_value(str(now.get("serial_number") or ""))
            driver.set_value(str(now.get("driver") or ""))
            use.set_value("sim" if now.get("mock") else "real")

        self.on_panel(sync)

    def _serial_list(self, role: str, field: Field, serials: list[str]) -> None:
        """A list in the serial number field, of the assets this instrument can be."""
        with field.element.add_slot("append"):
            opener = editor.button(
                icon="down", label="Serial numbers of the assets", ghost=True, small=True
            )
            with opener, ui.menu().classes("tk-menu"):
                for serial in serials:
                    ui.menu_item(serial, lambda s=serial: self._set_role(role, "serial_number", s))

    def _readings(self, role: str) -> None:
        why("What it answers when a run is simulated.")
        rows: list[tuple[Field, Field, Field]] = []
        stated = data.readings(self._config(role))
        for reading in stated:
            method = reading.method
            with el("div", "tk-mock"):
                name = editor.text_field(
                    f"{method} method",
                    method,
                    lambda t, m=method: self.apply(lambda ed: ed.rename_reading(role, m, t)),
                    cell=True,
                )
                name.element.classes("tk-mono", remove="tk-cell")
                if reading.editable:
                    value = editor.text_field(
                        f"{method} value",
                        reading.value,
                        lambda t, m=method: self._reading(role, m, "value", t),
                        cell=True,
                    )
                    spread = editor.text_field(
                        f"{method} spread",
                        reading.spread,
                        lambda t, m=method: self._reading(role, m, "spread", t),
                        placeholder="± spread",
                        cell=True,
                    )
                    for field in (value, spread):
                        field.element.classes(remove="tk-cell")
                    rows.append((name, value, spread))
                else:
                    el("span", "tk-ro tk-mute", "set in the file")
                editor.button(
                    icon="x",
                    label=f"Remove {method}",
                    on_click=lambda m=method: self.apply(lambda ed: ed.delete_reading(role, m)),
                    ghost=True,
                )
        editor.button("+ Reading", lambda: self.apply(lambda ed: ed.add_reading(role)), small=True)

        def sync() -> None:
            current = {r.method: r for r in data.readings(self._config(role))}
            editable = [r.method for r in stated if r.editable]
            for method, (_, value, spread) in zip(editable, rows, strict=True):
                if method in current:
                    value.set_value(current[method].value)
                    spread.set_value(current[method].spread)

        self.on_panel(sync)

    def _reading(self, role: str, method: str, part: str, text: str) -> None:
        now = next(r for r in data.readings(self._config(role)) if r.method == method)
        value = text if part == "value" else now.value
        spread = text if part == "spread" else now.spread
        self.apply(lambda ed: ed.reading(role, method, value, spread))

    def _users(self, role: str) -> list[str]:
        self.project.readable(f"uses {role}")
        return self.project.role_users(role)

    def _delete_role(self, role: str) -> None:
        self.apply(lambda ed: ed.delete_role(role, self._users(role)))
        if role not in self.station.roles:
            self.frame.panel.close()

    def _rename_role(self, role: str, text: str) -> None:
        new = self.apply(
            lambda ed: ed.rename_role(role, text, self._users(role)),
            lambda new: f"r|{new}" if new != role else "",
        )
        if not new or new == role:
            with self.frame.element:
                self.redraw_panel()

    def _settings_panel(self) -> None:
        bodies = self.show(self.id, [("set", "Settings")], "station", self.rename_file)
        base = str(self.station.own.get("base") or "")
        fields: dict[str, Field] = {}
        zone: ui.select | None = None
        with bodies["set"]:
            contents = folder_contents(self.ws, "stations")
            choices = builds_on(self.id, contents)
            if choices or base:
                editor.choice(
                    "Builds on",
                    base,
                    {"": "nothing", **{c: c for c in choices}},
                    lambda v: (
                        self.apply(lambda ed: ed.build_on(v))
                        if v != str(self.station.own.get("base") or "")
                        else None
                    ),
                )
            gone = self.station.left_out()
            if gone:
                with el("div", "tk-f"):
                    ui.label(f"Left out from {base or '?'}").classes("tk-lb")
                    with el("div", "tk-toggles"):
                        for role in gone:
                            editor.button(
                                f"{role} ↺",
                                lambda r=role: self.apply(lambda ed: ed.restore("instruments", r)),
                                small=True,
                            )
            for start in range(0, len(_SETTINGS), 2):
                with el("div", "tk-row2"):
                    for key, label in _SETTINGS[start : start + 2]:
                        from_base = base and key not in self.station.own
                        from_base = from_base and self.station.all.get(key)
                        said = f"{label} (from {base})" if from_base else label
                        if key == "timezone":
                            zone = editor.choice(
                                said,
                                str(self.station.all.get(key) or ""),
                                {"": "not set", **{z: z for z in sorted(available_timezones())}},
                                lambda v: (
                                    self.apply(lambda ed: ed.setting("timezone", v))
                                    if v != str(self.station.all.get("timezone") or "")
                                    else None
                                ),
                            )
                            zone.props("use-input input-debounce=0")
                            continue
                        fields[key] = editor.text_field(
                            said,
                            "",
                            lambda t, k=key: self.apply(lambda ed: ed.setting(k, t)),
                        )
        self.yaml_view(bodies["yaml"])

        def sync() -> None:
            stated = self.station.all
            for key, field in fields.items():
                field.set_value(plain(stated.get(key)))
            if zone is not None:
                set_choice(zone, str(stated.get("timezone") or ""))

        self.on_panel(sync)


def new_station(workspace: Workspace, root: Path) -> None:
    """A new, unsaved station, opened in the editor."""
    page = StationEditorPage("", root, "", "")
    page.ws = workspace
    page.new_file()


def open_new_station() -> None:
    new_station(session.workspace(served_project_root()), served_project_root())


@ui.page("/stations/{station_id}/edit")
async def station_editor_page(station_id: str, tab: str = "", select: str = "", new: str = ""):
    page = StationEditorPage(station_id, served_project_root(), tab, select)
    await open_page(page, created=bool(new))
