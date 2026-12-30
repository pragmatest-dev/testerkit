"""The fixture editor: the part's pins, the instruments' channels and the wires between them.

A wire is made by picking a pin and then a terminal. Every change goes to the tab's
:class:`~testerkit.editing.Workspace`; nothing is written until Save. What all editors
share is :class:`~testerkit.ui.editor.page.EditorPage`. No instrument is contacted from
this page.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from nicegui import ui

from testerkit.api.runner import served_project_root
from testerkit.config_errors import ConfigError
from testerkit.editing import EditorProblem, Workspace
from testerkit.models.enums import MeasurementFunction
from testerkit.store import definition_files, scan_fixtures
from testerkit.ui import editor
from testerkit.ui.editor import session
from testerkit.ui.editor.controls import Field
from testerkit.ui.editor.elements import el, hit, set_choice, used_by, why
from testerkit.ui.editor.page import EditorPage, open_page
from testerkit.ui.editor.project import folder_contents
from testerkit.ui.editor.references import builds_on, wire_key
from testerkit.ui.editor.values import plain
from testerkit.ui.pages.fixtures import editor_data as data
from testerkit.ui.pages.fixtures import wiring_drawing as wiring
from testerkit.ui.pages.parts.editor_data import Project as PartUsers
from testerkit.ui.pages.parts.editor_data import entry_lines

_SETTINGS = (
    ("name", "Name"),
    ("description", "Description"),
    ("uut_resource_name", "Unit address"),
    ("manufacturer", "Maker"),
    ("model", "Model"),
    ("revision", "Revision"),
)
_PICK = "Pick a pin on the left first, then the terminal it goes to."
# the left and right edge of a switch box, out of 100; editor.css places the box the same
_WIDE = (38.0, 62.0)
_NARROW = (26.0, 74.0)


class FixtureEditorPage(EditorPage):
    kind = "fixture"
    folder = "fixtures"
    route = "/fixtures"
    title = "Fixtures"
    hint = "Pick a pin, then the terminal it goes to."
    phone_hint = "Pick a pin, then the terminal it goes to."
    new_stem = "new_fixture"
    new_content = {"name": "New fixture"}
    new_note = "New fixture. Name the file, then list its parts and stations"

    def __init__(self, id: str, root: Path, tab: str, select: str) -> None:
        super().__init__(id, root, tab if re.fullmatch(r"s\d+", tab) else "all", select)
        self.fixture: data.Fixture
        self.project: data.Project
        self.pins: list[data.Pinned] = []
        self.roles: list[data.Role] = []
        self.wires: dict[str, dict[str, Any]] = {}
        self.capabilities: list[Any] = []
        self.served: dict[str, list[tuple[str, str]]] = {}
        self.said_missing: list[str] = []
        self.by_pin: dict[str, list[str]] = {}
        self.notes: list[str] = []
        self.drawn_note = ""
        self.all_terminals = False

    # -- what every editor states ----------------------------------------------

    def disk_ids(self) -> set[str]:
        files = definition_files(self.root / "fixtures", project_root=self.root)
        return {path.stem for path in files}

    def broken(self) -> list[Any]:
        # a station that is gone is repaired here, by taking it off the list
        return [
            p
            for p in scan_fixtures(project_root=self.root).problems
            if p.id == self.id and "no station definition has that id" not in p.problem
        ]

    @property
    def site(self) -> int | None:
        """The site being looked at; ``None`` for the wires all sites share."""
        return None if self.tab == "all" else int(self.tab[1:])

    def read(self) -> None:
        self.fixture = data.Fixture(self.ws, self.id)
        self.project = data.Project(self.ws, self.id)
        if self.site is not None and self.site >= len(self.fixture.sites):
            self.tab = "all"
        self.pins = self.project.pins(self.fixture)
        self.roles = self.project.roles(self.fixture)
        self.wires = self.fixture.wires(self.site)
        self.capabilities = self.project.capabilities(self.fixture)
        served = self.project.served(self.fixture, self.site)
        self.served, self.said_missing, self.by_pin = served.specs, served.missing, served.pins
        self.notes = self.project.notes(self.fixture)
        self.drawn_note = self.project.drawn_note(self.fixture)

    def _tab(self, key: str) -> None:
        if self.opened:
            self.tab = key
            self.read()  # each site wires differently
        super()._tab(key)

    def tabs(self) -> list[editor.Tab]:
        sites = self.fixture.sites
        if not sites:
            return [editor.Tab(key="all", label="Wiring")]
        return [editor.Tab(key="all", label="All sites")] + [
            editor.Tab(
                key=f"s{i}",
                label=str(site.get("name") or f"Site {i}"),
                count=len(site.get("connections") or {}) or None,
            )
            for i, site in enumerate(sites)
        ]

    def tabs_note(self) -> str:
        base = self.fixture.own.get("base")
        return self.fixture.problem or (f"builds on {base}" if base else "")

    def description(self) -> str:
        return str(self.fixture.all.get("description") or "")

    def first(self, tab: str) -> str:
        names = list(self.fixture.wires(None if tab == "all" else int(tab[1:])))
        return f"w|{names[0]}" if names else "settings"

    def selection(self) -> str:
        kind, _, name = self.selected.partition("|")
        if kind == "w" and name not in self.wires:
            self.selected = self.first(self.tab)
        elif kind == "n" and name not in [p.name for p in self.pins]:
            self.selected = self.first(self.tab)
        elif kind not in ("w", "n", "settings"):
            self.selected = self.first(self.tab)
        return self.selected

    @property
    def pin(self) -> str:
        """The picked pin: its own, or the one of the picked wire."""
        kind, _, name = self.selected.partition("|")
        if kind == "n":
            return name
        wire = self.wires.get(name) if kind == "w" else None
        return wiring.wire_pin(wire, self.pins) if wire else ""

    def editor(self) -> data.Editor:
        return data.Editor(self.fixture, self.project)

    def named_by(self, id: str) -> list[str]:
        self.project.readable("names this file")
        return self.project.named_by()

    def place(self, problem: EditorProblem) -> tuple[str, str, str]:
        key = wire_key(problem.field or "")
        name = key.partition("|")[2]
        if name in self.fixture.wires():
            return "all", key, name
        return self.tab, "settings", ""

    def new_file(self) -> None:
        if self._saving:
            return
        self.new_content = _new_content(self.ws, self.fixture if self.opened else None)
        super().new_file()

    # -- the drawing -----------------------------------------------------------

    def _lost(self) -> str:
        """What heads a role the wires name and the drawn station lacks."""
        station = self.project.station_of(self.fixture)
        if station and station not in self.project.stations:
            return "not loaded"  # the line above names the file; this column is narrow
        return "not an instrument of this station"

    def _drawings(self) -> list[tuple[str, wiring.Drawing]]:
        """The wide drawing, and the narrow one that leaves out unused terminals until a pin
        is picked."""
        wide = wiring.drawing(
            self.pins, wiring.lines(self.roles, self.wires, lost=self._lost()), self.wires, _WIDE
        )
        only_used = not self.pin and not self.all_terminals
        narrow = wiring.drawing(
            self.pins,
            wiring.lines(self.roles, self.wires, only_used=only_used, lost=self._lost()),
            self.wires,
            _NARROW,
            line=1.0,
        )
        return [("tk-narrow", narrow), ("tk-desk", wide)]

    def _fits(self) -> dict[data.Terminal, data.Fit]:
        pin = self.pin
        if not pin:
            return {}
        ends = [
            line.terminal
            for line in wiring.lines(self.roles, self.wires, lost=self._lost())
            if line.terminal
        ]
        return {end: self.project.fit(self.fixture, self.capabilities, pin, end) for end in ends}

    def _warnings(self) -> list[str]:
        return wiring.short_warnings(self.wires, self.pins) + self.said_missing

    def build(self, files: list[str]) -> None:
        super().build(files)
        self.frame.element.classes("tk-wiring")

    def list_key(self) -> Any:
        self.selection()
        self._drawn = self._drawings(), self._fits(), self._warnings()
        return (
            self.tab,
            self.selected,
            self.all_terminals,
            tuple(self.pins),
            repr(self.wires),
            repr(self._drawn),
            tuple(self.notes),
            self.drawn_note,
            self._no_drawing(),
        )

    def _no_drawing(self) -> tuple[str, str]:
        """Why there is nothing to draw, with what to do, and the page that does it."""
        if not self.project.station_ids:
            return (
                "There is no station file, so there are no instruments to wire to. Make one "
                "under Stations.",
                "Stations",
            )
        if not self.pins:
            listed = self.fixture.listed("parts")
            if not self.project.part_ids:
                return "There is no part file, so there are no pins. Make one under Parts.", "Parts"
            if any(p not in self.project.parts for p in listed):
                return "There are no pins to draw.", "Parts"
            if listed:
                return "The listed parts have no pins. Add them on the part's page.", "Parts"
            said = "This fixture fits any part. List its parts under Settings to see their pins."
            return said, ""
        return "", ""

    def draw_list(self) -> None:
        drawings, fits, warnings = self._drawn
        site = self.site
        if site is not None:
            name = str(self.fixture.sites[site].get("name") or site)
            el(
                "p",
                "tk-say",
                f"Site {name} uses the shared wires. Change one and only the difference is "
                "saved for this site.",
            )
        for text in self.notes:
            el("p", "tk-say tk-warn", text)
        if self.drawn_note:
            el("p", "tk-say", self.drawn_note)
        nothing, page = self._no_drawing()
        if nothing:
            with el("div", "tk-empty"):
                ui.label(nothing)
                if page:
                    editor.button(page, lambda: ui.navigate.to(f"/{page.lower()}"))
                editor.button("Settings", self._settings)
        if self.pins:
            for layer, drawn in drawings:
                self._drawing(layer, drawn, fits)
        if not self.pin:
            label = "Hide free terminals" if self.all_terminals else "Show free terminals"
            editor.button(label, self._toggle_terminals, small=True).classes("tk-allt tk-phone")
        for text in warnings:
            el("p", "tk-say tk-warn", text)

    def _drawing(self, layer: str, drawn: wiring.Drawing, fits: dict) -> None:
        box = el("div", f"tk-wd {layer}")
        box.style(f"height:calc(var(--rh) * {drawn.height:g} + 4px)")
        with box:
            with el("div", "tk-pins") as column:
                column.style(f"padding-top:calc(var(--rh) * {drawn.pin_offset:g})")
                for pin in self.pins:
                    self._pin(pin, layer)
            with el("div", "tk-mid"):
                svg = el("svg", "tk-wires")
                svg.props(
                    f'viewBox="0 0 100 {drawn.height * 100:.0f}" preserveAspectRatio="none" '
                    'aria-hidden="true"'
                )
                svg.style(f"height:calc(var(--rh) * {drawn.height:g})")
                with svg:
                    self._paths(drawn)
                for switch in drawn.boxes:
                    self._switch(switch, drawn.line)
            with el("div", "tk-terms"):
                for line in drawn.lines:
                    self._line(line, fits, layer)

    def _pin(self, pin: data.Pinned, layer: str) -> None:
        # its own wires, and those a run takes for its specs by the net
        wired = [n for n, w in self.wires.items() if wiring.wire_pin(w, self.pins) == pin.name]
        wired += [n for n in self.by_pin.get(pin.name, []) if n not in wired and n in self.wires]
        key = f"w|{wired[0]}" if wired else f"n|{pin.name}"
        wanted = not wired and bool(self.project.specs(self.fixture, pin.name))
        classes = "tk-pinr" + (" tk-on" if self.pin == pin.name else "")
        with hit(classes + ("" if pin.known else " tk-unknown"), lambda: self.pick(key)) as row:
            el("span", "tk-loc tk-mute", pin.designator)
            with el("b", "tk-one"):
                ui.label(pin.name)
            el("i", "tk-jk" + (" tk-fill" if wired else "") + (" tk-want" if wanted else ""))
        said = ", ".join(wiring.wire_terminal(self.wires[n]).words for n in wired)
        row.props["aria-label"] = f"Pin {pin.name}, " + (
            f"wired to {said}" if wired else "not wired"
        )
        row.props["aria-pressed"] = "true" if self.pin == pin.name else "false"
        row.props["data-keep"] = f"{layer} pin {pin.name}"  # the same row after wiring
        if not pin.known:
            row.props["title"] = "No listed part has this pin"

    def _line(self, line: wiring.Line, fits: dict, layer: str) -> None:
        end = line.terminal
        if end is None:
            with el("div", "tk-trh"):
                with el("b"):
                    ui.label(line.head)
                el("span", "tk-mute tk-one", line.what)
            return
        pin = self.pin
        used = [n for n, w in self.wires.items() if wiring.wire_terminal(w) == end]
        mine = [n for n in used if not pin or wiring.wire_pin(self.wires[n], self.pins) == pin]
        fit = fits.get(end) or data.Fit()
        classes = ["tk-tr"]
        if mine and self.selected == f"w|{mine[0]}":
            classes.append("tk-on")
        if pin and not mine:
            classes.append("tk-can" if fit.ok else "tk-dimt")
        if not line.known:
            classes.append("tk-unknown")
        if mine:
            said, title = f"wire {mine[0]}", ""
        elif pin:
            said = f"wire {pin} here"
            title = f"Wire {pin} here" if fit.ok else f"{fit.why}. You can still wire it."
        else:
            said, title = "not wired", ""

        def click() -> None:
            if mine:
                self.pick(f"w|{mine[0]}")
            elif pin:
                self.wire(pin, end)
            else:
                self.frame.note.refused(_PICK)

        if used and not mine:
            others = ", ".join(wiring.wire_pin(self.wires[n], self.pins) for n in used)
            title = f"{title} Also wired to {others}.".strip()
        with hit(" ".join(classes), click) as row:
            el("i", "tk-jk" + (" tk-fill" if used else ""))
            with el("span", "tk-one"):
                with el("b"):
                    ui.label(end.channel)
                label = end.terminal if end.channel or end.terminal else "any channel"
                ui.label(f" {label}").classes("inline")
            if pin and not mine and fit.ok:
                el("em", "", "+")
        row.props["aria-label"] = f"{end.words}, {said}" + (f". {title}" if title else "")
        row.props["data-keep"] = f"{layer} end {end.words}"
        if title:
            row.props["title"] = title

    def _paths(self, drawn: wiring.Drawing) -> None:
        shorted = {n for pair in wiring.shorts(self.wires, self.pins) for n in pair}
        picked = self.selected.partition("|")[2] if self.selected.startswith("w|") else ""
        # the picked wire last, over the others
        for path in sorted(drawn.paths, key=lambda p: p.wire == picked):
            classes = ["tk-wire"]
            if path.wire == picked:
                classes.append("tk-on")
            elif self.pin and wiring.wire_pin(self.wires[path.wire], self.pins) == self.pin:
                classes.append("tk-near")
            if path.wire in shorted:
                classes.append("tk-bad")
            if self.site is not None:
                own = self.fixture.site_entry(self.site, path.wire)
                classes.append("tk-mine" if own else "tk-shared")
            hit_area = ui.element("path").classes("tk-hit")
            hit_area.props(f'd="{path.d}"')
            hit_area.on("click", lambda _, n=path.wire: self.pick(f"w|{n}"))
            line = ui.element("path").classes(" ".join(classes))
            line.props(f'd="{path.d}" data-wire="{path.wire}"')

    def _switch(self, box: wiring.Box, line: float) -> None:
        with el("div", "tk-swbx") as element:
            element.style(
                f"top:calc(var(--rh) * {box.top:g});height:calc(var(--rh) * {box.height:g} + 2px)"
            )
            with el("b"):
                ui.label(box.role)
            for name, channels in box.wires:
                on = "tk-on" if self.selected == f"w|{name}" else ""
                with hit(on, lambda n=name: self.pick(f"w|{n}")) as row:
                    ui.label(wiring.closes(channels))
                row.style(f"height:calc(var(--rh) * {line:g})")
                row.props["aria-label"] = f"{box.role} {channels or 'no channel'}, wire {name}"
                row.props["title"] = f"{name}: {channels or 'no channel yet'}"

    def _toggle_terminals(self) -> None:
        self.all_terminals = not self.all_terminals
        self.render_list()

    # -- wiring ------------------------------------------------------------------

    def wire(self, pin: str, end: data.Terminal) -> None:
        """A terminal picked with a pin: a new wire, or at a site the picked wire moved."""
        site = self.site
        picked = self.selected.partition("|")[2] if self.selected.startswith("w|") else ""
        with self.frame.element:
            if site is not None:
                if not picked:
                    self.frame.note.refused(
                        "Add wires under All sites. A site changes where they go."
                    )
                    return
                self.apply(lambda ed: ed.move_wire(picked, end, site))
                return
            project = self.project
            name = self.apply(lambda ed: ed.wire(project, pin, end), lambda n: f"w|{n}")
            if name:
                self.frame.panel.open()

    # -- the panel -------------------------------------------------------------

    def panel_key(self, key: str) -> Any:
        kind, _, name = key.partition("|")
        if kind == "w":
            wire = self.wires[name]
            route = wiring.route_of(wire)
            return (
                self.tab,
                wiring.wire_pin(wire, self.pins),
                wire.get("function"),
                wiring.wire_terminal(wire),
                route[0] if route else "",
                tuple(self._siblings(name)),
                tuple(self.roles),
                tuple(p.name for p in self.pins),
                tuple(sorted(self.fixture.site_entry(self.site, name)))
                if self.site is not None
                else (),
                tuple(self.served.get(name, ())),
                tuple(self._steps(name)),
            )
        if kind == "n":
            return (
                self.tab,
                repr(self.wires),
                tuple(self.roles),
                repr(self.project.specs(self.fixture, name)),
            )
        return (
            str(self.fixture.own.get("base") or ""),
            tuple(self.fixture.left_out()),
            tuple(self.fixture.listed("parts")),
            tuple(self.fixture.listed("stations")),
            len(self.fixture.sites),
            tuple(sorted(self.project.station_ids)),
            tuple(sorted(self.project.part_ids)),
            tuple(sorted(self.project.stations)),
            tuple(sorted(self.project.parts)),
            tuple(sorted(folder_contents(self.ws, "fixtures"))),
        )

    def draw_panel(self, key: str) -> None:
        kind, _, name = key.partition("|")
        if kind == "w":
            self._wire_panel(name)
        elif kind == "n":
            self._pin_panel(name)
        else:
            self._settings_panel()

    def _siblings(self, name: str) -> list[str]:
        pin = wiring.wire_pin(self.wires[name], self.pins)
        return [n for n, w in self.wires.items() if wiring.wire_pin(w, self.pins) == pin]

    def _steps(self, name: str) -> list[str]:
        users = PartUsers(self.ws)
        found = [str(u) for _, spec in self.served.get(name, []) for u in users.spec_steps(spec)]
        return list(dict.fromkeys(found + self.project.wire_users(name)))

    def _wire_panel(self, name: str) -> None:
        site = self.site
        bodies = self.show(
            name,
            [("wire", "Wire"), ("sw", "Switch"), ("used", "Used by")],
            "fixture",
            lambda text: self._rename_wire(name, text),
        )
        if site is None:
            pin = wiring.wire_pin(self.wires[name], self.pins)
            assert self.frame.panel.actions is not None
            with self.frame.panel.actions:
                more = editor.button(
                    "+ Wire", lambda: self.pick(f"n|{pin}"), ghost=True, small=True
                )
                more.props["title"] = "Another wire from this pin"
                more.set_visibility(pin in [p.name for p in self.pins])
            self.delete_button("Delete", lambda: self._delete_wire(name))
        with bodies["wire"]:
            self._wire_fields(name)
        with bodies["sw"]:
            self._route_fields(name)
        with bodies["used"]:
            specs = [spec for _, spec in self.served.get(name, [])]
            used_by(list(dict.fromkeys(specs)), "No spec is measured through this wire.", "Specs")
            none = f"No step uses it yet. {data.UNSEARCHED}"
            used_by(self._steps(name), none, "Steps")
        self.yaml_view(bodies["yaml"], lambda text: self._lines(text, name))

    def _lines(self, text: str, name: str) -> range:
        if self.site is None:
            return entry_lines(text, "connections", name)
        lines = text.splitlines()
        start = next((i for i, line in enumerate(lines) if line.startswith("sites:")), None)
        if start is None:
            return range(0)
        end = start + 1
        while end < len(lines) and (not lines[end].strip() or lines[end][0] in " -"):
            end += 1
        return range(start, end)

    def _picker(
        self,
        name: str,
        field: str,
        label: str,
        value: str,
        options: dict[str, str],
        change: Callable[[str], Any],
    ) -> None:
        """A dropdown of one wire field; at a site, with the way back to the shared one."""
        site = self.site
        with el("div", "tk-f"):
            picker = editor.choice(
                label, value, options, lambda v: change(v) if v != value else None
            )
            stated = site is not None and field in self.fixture.site_entry(site, name)
            if stated and name in self.fixture.entries("connections"):
                back = editor.button(
                    "↺ shared",
                    lambda: self.apply(lambda ed: ed.shared_again(name, field, site)),
                    ghost=True,
                    small=True,
                )
                back.props["aria-label"] = f"{label}: back to shared"
        self.on_panel(lambda: set_choice(picker, value))

    def _wire_fields(self, name: str) -> None:
        site = self.site
        wire = self.wires[name]
        siblings = self._siblings(name)
        if len(siblings) > 1:
            with el("div", "tk-toggles"):
                for other in siblings:
                    button = editor.button(other, lambda n=other: self.pick_wire(n), small=True)
                    button.props["aria-pressed"] = "true" if other == name else "false"
        chain = el("p", "tk-chain")
        with chain:
            said = ui.label("")
        self.on_panel(lambda: setattr(said, "text", wiring.words(self.wires[name], self.pins)))
        role_name = str(wire.get("instrument_role") or "")
        role = next((r for r in self.roles if r.name == role_name), None)
        channel = str(wire.get("instrument_channel") or "")
        terminal = str(wire.get("instrument_terminal") or "")
        channels = dict(role.channels) if role else {}
        typed = role is not None and not role.channels  # no definition says which it has
        functions = {"": "anything"} | {
            f.value: f.value.replace("_", " ") for f in MeasurementFunction
        }

        def set_field(field: str, value: str) -> None:
            self.apply(lambda ed: ed.set_wire(name, {field: value or None}, site))

        def set_instrument(value: str) -> None:
            picked = next((r for r in self.roles if r.name == value), None)
            if picked is not None:
                self.apply(lambda ed: ed.pick_instrument(name, picked, site))

        pin = wiring.wire_pin(wire, self.pins)
        with el("div", "tk-row2 tk-pinrow"):
            self._picker(
                name,
                "uut_pin",
                "Pin",
                pin,
                {p.name: p.name for p in self.pins if p.known},
                lambda v: set_field("uut_pin", v),
            )
            self._picker(
                name,
                "function",
                "Used for",
                str(wire.get("function") or ""),
                functions,
                lambda v: set_field("function", v),
            )
        with el("div", "tk-row2 tk-row3"):
            self._picker(
                name,
                "instrument_role",
                "Instrument",
                role_name,
                {r.name: r.name for r in self.roles if not r.switch},
                set_instrument,
            )
            if typed:
                self._typed(name, "instrument_channel", "Channel", set_field)
                self._typed(name, "instrument_terminal", "Terminal", set_field)
                return
            self._picker(
                name,
                "instrument_channel",
                "Channel",
                channel,
                {"": "none", **{c: c for c in channels}},
                lambda v: self.apply(lambda ed: ed.pick_channel(name, role, v, site)),
            )
            self._picker(
                name,
                "instrument_terminal",
                "Terminal",
                terminal,
                {"": "none", **{t: t for t in channels.get(channel, ())}},
                lambda v: set_field("instrument_terminal", v),
            )

    def _typed(self, name: str, field: str, label: str, change: Callable[[str, str], None]) -> None:
        """A channel or terminal to type, for an instrument with no definition."""
        box = editor.text_field(label, "", lambda text: change(field, text.strip()))
        self.on_panel(lambda: box.set_value(plain(self.wires[name].get(field))))

    def pick_wire(self, name: str) -> None:
        with self.frame.element:
            self.select(f"w|{name}")

    def _route_fields(self, name: str) -> None:
        site = self.site
        route = wiring.route_of(self.wires[name])
        switches = {r.name: r for r in self.roles if r.switch or r.routed or r.driver}

        def change(part: str, text: str) -> None:
            self.apply(lambda ed: ed.route(name, part, text, site))

        self._picker(
            name,
            "route",
            "Goes through",
            route[0] if route else "",
            {"": "nothing, wired directly", **{s: s for s in switches}},
            lambda v: change("switch_role", v),
        )
        if route is None:
            if not switches:
                station = self.project.station_of(self.fixture)
                why(f"{self.project.station_name(station)} has no switch.")
            return
        with el("div", "tk-row2"):
            closes = editor.text_field(
                "Close these channels",
                "",
                lambda t: change("channels", t),
                placeholder="ch1",
            )
            waits = editor.text_field(
                "Then wait, seconds", "", lambda t: change("settling_seconds", t)
            )
        why("TesterKit closes these before the reading and opens them after.")
        switch = switches.get(route[0])
        if switch and switch.channels:
            why(f"{switch.name} has {', '.join(c for c, _ in switch.channels)}.")

        def sync() -> None:
            now = self.wires[name].get("route") or {}
            channels = ", ".join(str(c) for c in now.get("channels") or [])
            closes.set_value(channels)
            closes.set_needed(not channels)
            waits.set_value(plain(now.get("settling_seconds", 0)))

        self.on_panel(sync)

    def _rename_wire(self, name: str, text: str) -> None:
        if self.site is not None:
            if text.strip() != name:
                self.frame.note.refused("Rename it under All sites.")
                self.redraw_panel()
            return
        new = self.apply(
            lambda ed: ed.rename_wire(name, text, self._users(name)),
            lambda new: f"w|{new}" if new != name else "",
        )
        if not new or new == name:
            with self.frame.element:
                self.redraw_panel()

    def _users(self, name: str) -> list[str]:
        self.project.readable(f"uses {name}")
        return self.project.wire_users(name)

    def _delete_wire(self, name: str) -> None:
        pin = self.pin
        self.apply(lambda ed: ed.delete_wire(name, self._users(name)))
        if name not in self.wires:
            self.selected = f"n|{pin}" if pin else self.selected  # where the wire was
            self.render_list()
            self.render_panel()

    def _pin_panel(self, pin: str) -> None:
        bodies = self.show(pin, [("wire", "Wire")], "fixture", None)
        wired = [n for n, w in self.wires.items() if wiring.wire_pin(w, self.pins) == pin]
        specs = [name for _, name, _ in self.project.specs(self.fixture, pin)]
        known = any(p.name == pin and p.known for p in self.pins)
        with bodies["wire"]:
            said = "Pick another terminal for this pin." if wired else "Not wired yet."
            if specs:
                said += f" It has {' and '.join(specs)}."
            ui.label(said)
            if not known:
                why("No listed part has this pin, so it cannot be wired.")
            elif self.site is not None:
                why("Add wires under All sites. A site changes where they go.")
            else:
                with el("h3", "tk-h3"):
                    ui.label("Pick a terminal, here or in the drawing")
                self._picks(pin)
        self.yaml_view(bodies["yaml"])

    def _picks(self, pin: str) -> None:
        """The free terminals that serve the pin, as buttons."""
        used = [wiring.wire_terminal(w) for w in self.wires.values() if not w.get("route")]
        picks = []
        for line in wiring.lines(self.roles, self.wires, lost=self._lost()):
            end = line.terminal
            if end is None or end in used or not line.known:
                continue
            fit = self.project.fit(self.fixture, self.capabilities, pin, end)
            if fit.ok and all((p[0].role, p[0].channel) != (end.role, end.channel) for p in picks):
                picks.append((end, fit))
        if not picks:
            why("No free terminal serves it. The drawing still lets you wire any of them.")
            return
        with el("div", "tk-toggles"):
            for end, fit in picks[:8]:
                use = f"  {fit.functions[0].replace('_', ' ')}" if fit.functions else ""
                editor.button(f"{end.words}{use}", lambda e=end: self.wire(pin, e), small=True)

    def _settings_panel(self) -> None:
        bodies = self.show(self.id, [("set", "Settings")], "fixture", self.rename_file)
        fixture = self.fixture
        base = str(fixture.own.get("base") or "")
        fields: dict[str, Field] = {}
        with bodies["set"]:
            contents = folder_contents(self.ws, "fixtures")
            choices = builds_on(self.id, contents)
            if choices or base:
                editor.choice(
                    "Builds on",
                    base,
                    {"": "nothing", **{c: c for c in choices}},
                    lambda v: (
                        self.apply(lambda ed: ed.build_on(v))
                        if v != str(self.fixture.own.get("base") or "")
                        else None
                    ),
                )
            self._left_out(base)
            for start in range(0, len(_SETTINGS), 2):
                with el("div", "tk-row2"):
                    for key, label in _SETTINGS[start : start + 2]:
                        inherited = base and key not in fixture.own and fixture.all.get(key)
                        fields[key] = editor.text_field(
                            f"{label} (from {base})" if inherited else label,
                            "",
                            lambda t, k=key: self.apply(lambda ed: ed.setting(k, t)),
                        )
            self._listed("parts", "For parts", self.project.part_ids, self.project.parts)
            self._listed("stations", "On stations", self.project.station_ids, self.project.stations)
            serial = editor.segmented(
                "Each copy has a serial number",
                "yes" if fixture.all.get("serialized") else "no",
                {"yes": "Yes", "no": "No"},
                lambda v: self.apply(lambda ed: ed.serialized(v == "yes")),
            )
            names = self._sites()
        self.yaml_view(bodies["yaml"])

        def sync() -> None:
            stated = self.fixture.all
            for key, field in fields.items():
                field.set_value(plain(stated.get(key)))
            serial.set_value("yes" if stated.get("serialized") else "no")
            for site, field in zip(self.fixture.sites, names, strict=False):
                field.set_value(plain(site.get("name")))

        self.on_panel(sync)

    def _left_out(self, base: str) -> None:
        gone = self.fixture.left_out()
        if not gone:
            return
        with el("div", "tk-f"):
            ui.label(f"Left out from {base or '?'}").classes("tk-lb")
            with el("div", "tk-toggles"):
                for mapping, name in gone:
                    editor.button(
                        f"{name} ↺",
                        lambda m=mapping, n=name: self.apply(lambda ed: ed.restore(m, n)),
                        small=True,
                    )

    def _listed(self, key: str, label: str, files: set[str], loaded: dict[str, Any]) -> None:
        """The parts or stations the fixture names, each to take off, and a list to add."""
        listed = self.fixture.listed(key)
        with el("div", "tk-f"):
            ui.label(label).classes("tk-lb")
            with el("div", "tk-toggles"):
                for name in listed:
                    gone = "" if name in loaded else " (does not load)"
                    if name not in files:
                        gone = " (no such file)"
                    button = editor.button(
                        f"{name}{gone} ×",
                        lambda n=name: self.apply(lambda ed: ed.remove_listed(key, n)),
                        small=True,
                    )
                    button.props["aria-label"] = f"Remove {name}"
                offered = [n for n in sorted(files) if n not in listed]
                if offered:
                    add = editor.choice(
                        f"Add to {label.lower()}",
                        "",
                        {"": "+ Add" if listed else "any", **{n: n for n in offered}},
                        lambda v: self.apply(lambda ed: ed.add_listed(key, v)) if v else None,
                        cell=True,
                    )
                    add.classes("tk-add-to", remove="tk-cell")
                elif not listed:
                    why("any")

    def _sites(self) -> list[Field]:
        names: list[Field] = []
        with el("div", "tk-f"):
            ui.label("Sites").classes("tk-lb")
            for index, site in enumerate(self.fixture.sites):
                with el("div", "tk-site"):
                    names.append(
                        editor.text_field(
                            f"Name of site {index}",
                            str(site.get("name") or ""),
                            lambda t, i=index: self._rename_site(i, t),
                            placeholder=f"site {index}",
                            cell=True,
                        )
                    )
                    names[-1].element.classes(remove="tk-cell")
                    editor.button(
                        icon="x",
                        label=f"Remove site {site.get('name') or index}",
                        on_click=lambda i=index: self._remove_site(i),
                        ghost=True,
                    )
            editor.button("+ Site", lambda: self.apply(lambda ed: ed.add_site()), small=True)
        return names

    def _site_users(self, index: int) -> list[str]:
        name = self.fixture.sites[index].get("name")
        self.project.readable("names this site")
        return self.project.site_users(str(name)) if name else []

    def _rename_site(self, index: int, text: str) -> None:
        self.apply(lambda ed: ed.rename_site(index, text, self._site_users(index)))
        if str(self.fixture.sites[index].get("name") or "") != text.strip():
            self.redraw_panel()

    def _remove_site(self, index: int) -> None:
        self.apply(lambda ed: ed.remove_site(index, self._site_users(index)))


def _new_content(workspace: Workspace, open_: data.Fixture | None) -> dict[str, Any]:
    """What a new fixture holds: the parts and stations of the one that is open, else the
    project's only one of each."""
    content: dict[str, Any] = {"name": "New fixture"}
    for key, folder in (("parts", "parts"), ("stations", "stations")):
        files = sorted(folder_contents(workspace, folder))
        listed = [n for n in open_.listed(key) if n in files] if open_ else []
        if not listed and len(files) == 1:
            listed = files
        if listed:
            content[key] = listed
    return content


def new_fixture(workspace: Workspace, root: Path) -> None:
    """A new, unsaved fixture, opened in the editor."""
    page = FixtureEditorPage("", root, "", "")
    page.ws = workspace
    try:
        page.new_file()
    except ConfigError as exc:
        ui.notify(exc.problem, type="negative")


def open_new_fixture() -> None:
    new_fixture(session.workspace(served_project_root()), served_project_root())


@ui.page("/fixtures/{fixture_id}/edit")
async def fixture_editor_page(fixture_id: str, tab: str = "", select: str = "", new: str = ""):
    page = FixtureEditorPage(fixture_id, served_project_root(), tab, select)
    await open_page(page, created=bool(new))
