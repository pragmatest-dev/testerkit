"""What the fixture editor shows and what each of its actions changes. No UI code here.

Whether a pin goes with a channel is decided by the capability matching a station match
uses, which spec a wire serves by the fixture's own lookup, and whether the result is a
fixture by the loader and ``check_fixture_fit``, as ``validate`` runs them.
"""

from __future__ import annotations

import copy
import re
from typing import Any

from pydantic import BaseModel, ConfigDict

from testerkit import store
from testerkit.config_errors import ConfigError
from testerkit.editing import Edit, RenameKey, Workspace
from testerkit.matching.service import (
    CapabilityRequirement,
    MatchDepth,
    StationCapability,
    capability_satisfies,
    get_station_capabilities,
)
from testerkit.models.enums import InstrumentType
from testerkit.models.part import PartCharacteristic, PartDefinition, Pin
from testerkit.models.station import StationDefinition
from testerkit.models.test_config import FixtureDefinition
from testerkit.ui.editor.changes import FileEditor
from testerkit.ui.editor.project import file_content, folder_contents
from testerkit.ui.editor.references import References, step_files
from testerkit.ui.editor.values import Refused, as_list, as_map, number, some


class Fixture:
    """One fixture file of a workspace: what it states, and what it has with its base."""

    def __init__(self, workspace: Workspace, id: str) -> None:
        self.ws = workspace
        self.id = id
        self.own = workspace.content("fixture", id)
        self.problem = ""
        self.all = self.own
        self.base: dict[str, Any] = {}
        if self.own.get("base"):
            try:
                self.all = workspace.effective("fixture", id)
                self.base = workspace.effective("fixture", str(self.own["base"]))
            except ConfigError as exc:
                self.problem = exc.problem

    def entries(self, mapping: str) -> dict[str, dict[str, Any]]:
        found = as_map(self.all.get(mapping))
        return {str(k): as_map(v) for k, v in found.items() if v is not None}

    @property
    def sites(self) -> list[dict[str, Any]]:
        return [as_map(site) for site in as_list(self.all.get("sites"))]

    def site_entry(self, site: int, name: str) -> dict[str, Any]:
        """What a site states itself for one wire."""
        return as_map(as_map(self.sites[site].get("connections")).get(name))

    def wires(self, site: int | None = None) -> dict[str, dict[str, Any]]:
        """The wires, those of one site with what it changes."""
        found = self.entries("connections")
        if site is not None and site < len(self.sites):
            for name, entry in as_map(self.sites[site].get("connections")).items():
                found[str(name)] = {**found.get(str(name), {}), **as_map(entry)}
        return found

    def all_wires(self) -> list[dict[str, Any]]:
        """The shared wires and those of every site."""
        found = list(self.wires().values())
        for site in range(len(self.sites)):
            found += list(self.wires(site).values())
        return found

    def left_out(self) -> list[tuple[str, str]]:
        """What the base has and this file removes with ``name: null``."""
        return [
            (mapping, str(name))
            for mapping in ("connections", "instruments")
            for name, entry in as_map(self.own.get(mapping)).items()
            if entry is None
        ]

    def listed(self, key: str) -> list[str]:
        return [str(item) for item in as_list(self.all.get(key))]


class Terminal(BaseModel):
    """One line of the instrument side: a role's channel and terminal."""

    model_config = ConfigDict(frozen=True)

    role: str
    channel: str = ""
    terminal: str = ""

    @property
    def words(self) -> str:
        return " ".join(w for w in (self.role, self.channel, self.terminal) if w)


class Role(BaseModel):
    """One instrument or switch of the drawn station, or of the fixture itself."""

    model_config = ConfigDict(frozen=True)

    name: str
    what: str
    switch: bool
    channels: tuple[tuple[str, tuple[str, ...]], ...]


class Pinned(BaseModel):
    """One line of the part side."""

    model_config = ConfigDict(frozen=True)

    name: str
    designator: str = ""
    net: str = ""
    type: str = "signal"
    known: bool = True
    """Whether a part of the fixture has this pin; a wire may name one that none has."""


class Fit(BaseModel):
    """Whether an instrument channel serves a pin's specs."""

    model_config = ConfigDict(frozen=True)

    ok: bool = True
    functions: tuple[str, ...] = ()
    why: str = ""


def wire_pin(wire: dict[str, Any], pins: list[Pinned]) -> str:
    """The pin line a wire starts at: its pin, else the pin with its net, else what it names."""
    if wire.get("uut_pin"):
        return str(wire["uut_pin"])
    net = str(wire.get("net") or "")
    return next((p.name for p in pins if net and p.net == net), net)


def wire_terminal(wire: dict[str, Any]) -> Terminal:
    return Terminal(
        role=str(wire.get("instrument_role") or ""),
        channel=str(wire.get("instrument_channel") or ""),
        terminal=str(wire.get("instrument_terminal") or ""),
    )


def route_of(wire: dict[str, Any]) -> tuple[str, tuple[str, ...]] | None:
    route = wire.get("route")
    if not isinstance(route, dict):
        return None
    channels = tuple(str(c) for c in as_list(route.get("channels")))
    return str(route.get("switch_role") or ""), channels


def words(wire: dict[str, Any], pins: list[Pinned]) -> str:
    """A wire as one line, from the pin to the terminal."""
    route = route_of(wire)
    switch = f"{route[0]} {'+'.join(route[1])}".strip() if route else ""
    return "  →  ".join(w for w in (wire_pin(wire, pins), switch, wire_terminal(wire).words) if w)


def shorts(wires: dict[str, dict[str, Any]], pins: list[Pinned]) -> list[tuple[str, str]]:
    """Wires that put two pins on one terminal with no switch to choose between them."""
    found: list[tuple[str, str]] = []
    for name, wire in wires.items():
        for other, second in wires.items():
            if name >= other or wire_terminal(wire) != wire_terminal(second):
                continue
            if wire_pin(wire, pins) == wire_pin(second, pins):
                continue
            first, then = route_of(wire), route_of(second)
            if first is None or then is None or first == then:
                found.append((name, other))
    return found


# -- the drawing ----------------------------------------------------------------

HEAD = 0.7  # a switch box's name, and one of its channels, in rows
LINE = 0.75


class Line(BaseModel):
    """One line of the instrument side: a role's name, or one of its terminals."""

    model_config = ConfigDict(frozen=True)

    head: str = ""
    what: str = ""
    terminal: Terminal | None = None
    known: bool = True
    """Whether the instrument states this channel and terminal."""


class Box(BaseModel):
    """A switch and the wires through it; ``top`` and ``height`` in rows."""

    model_config = ConfigDict(frozen=True)

    role: str
    top: float
    height: float
    wires: tuple[tuple[str, str], ...]  # the wire, and the channels it closes


class Path(BaseModel):
    model_config = ConfigDict(frozen=True)

    wire: str
    d: str


class Drawing(BaseModel):
    """Where everything goes, in rows of one height; a path's ``x`` runs from 0 to 100 and its
    ``y`` in hundredths of a row."""

    model_config = ConfigDict(frozen=True)

    lines: tuple[Line, ...]
    pin_offset: float
    height: float
    boxes: tuple[Box, ...]
    paths: tuple[Path, ...]


def lines(
    roles: list[Role], wires: dict[str, dict[str, Any]], *, only_used: bool = False
) -> list[Line]:
    """The instrument side. An unused sense terminal is left out, and with ``only_used`` every
    unused one."""
    ends = [wire_terminal(w) for w in wires.values() if w.get("instrument_role")]
    used = set(ends)
    found: list[Line] = []
    names = [r.name for r in roles if not r.switch]
    for role in roles:
        if role.switch:
            continue
        found.append(Line(head=role.name, what=role.what))
        offered = [
            Terminal(role=role.name, channel=channel, terminal=terminal)
            for channel, terminals in role.channels
            for terminal in (terminals or ("",))
        ]
        stated = [e for e in dict.fromkeys(ends) if e.role == role.name and e not in offered]
        if not offered and not stated:
            offered = [Terminal(role=role.name)]
        for end in offered:
            if end not in used and ("sense" in end.terminal or only_used):
                continue
            found.append(Line(terminal=end))
        found += [Line(terminal=end, known=not role.channels) for end in stated]
    for role_name in dict.fromkeys(e.role for e in ends):
        if role_name in names:
            continue
        found.append(Line(head=role_name, what="not an instrument of this station"))
        found += [
            Line(terminal=end, known=False) for end in dict.fromkeys(ends) if end.role == role_name
        ]
    return found


def drawing(
    pins: list[Pinned],
    listed: list[Line],
    wires: dict[str, dict[str, Any]],
    switches: tuple[float, float],
) -> Drawing:
    """Lay out the wires. ``switches`` are the left and right edge of a switch box."""
    offset = min(2.0, max(0.0, (len(listed) - len(pins)) / 2))
    pin_y = {p.name: offset + i + 0.5 for i, p in enumerate(pins)}
    end_y = {line.terminal: i + 0.5 for i, line in enumerate(listed) if line.terminal}
    routed: dict[str, list[str]] = {}
    for name, wire in wires.items():
        route = route_of(wire)
        if route and wire_pin(wire, pins) in pin_y:
            routed.setdefault(route[0], []).append(name)
    height = max(float(len(listed)), offset + len(pins))
    wanted = []
    for role, names in routed.items():
        names.sort(key=lambda n: pin_y[wire_pin(wires[n], pins)])
        size = HEAD + LINE * len(names)
        middle = sum(pin_y[wire_pin(wires[n], pins)] for n in names) / len(names)
        wanted.append((max(0.0, min(middle - size / 2, height - size)), size, role, names))
    boxes, below = [], 0.0
    for top, size, role, names in sorted(wanted):
        top = max(top, below)
        below = top + size + 0.2
        said = tuple((n, "+".join(route_of(wires[n])[1]) or "?") for n in names)  # type: ignore[index]
        boxes.append(Box(role=role, top=top, height=size, wires=said))
    height = max(height, below - 0.2)
    inside = {
        name: box.top + HEAD + LINE * i + LINE / 2
        for box in boxes
        for i, (name, _) in enumerate(box.wires)
    }
    left, right = switches

    def curve(x0: float, y0: float, x1: float, y1: float) -> str:
        middle = (x0 + x1) / 2
        return f"C{middle:g} {y0:.0f} {middle:g} {y1:.0f} {x1:g} {y1:.0f}"

    paths = []
    for name, wire in wires.items():
        y0, y1 = pin_y.get(wire_pin(wire, pins)), end_y.get(wire_terminal(wire))
        if y0 is None or y1 is None:
            continue
        a, b = y0 * 100, y1 * 100
        if name in inside:
            m = inside[name] * 100
            d = f"M0 {a:.0f}{curve(0, a, left, m)}L{right:g} {m:.0f}{curve(right, m, 100, b)}"
        else:
            d = f"M0 {a:.0f}{curve(0, a, 100, b)}"
        paths.append(Path(wire=name, d=d))
    return Drawing(
        lines=tuple(listed),
        pin_offset=offset,
        height=height,
        boxes=tuple(boxes),
        paths=tuple(paths),
    )


# -- the files around the fixture ------------------------------------------------


class Project(References):
    """The files a fixture is made from and used by."""

    def __init__(self, workspace: Workspace, id: str) -> None:
        super().__init__(workspace)
        self.ws = workspace
        self.id = id
        self.unreadable = [f for f in self.unreadable if f != f"fixtures/{id}.yaml"]
        self.files = step_files(workspace)
        """What each file that names fixtures or connections states."""
        self.definitions = folder_contents(workspace, "instruments")
        self.station_files = folder_contents(workspace, "stations")
        self.part_files = folder_contents(workspace, "parts")

    # -- the part side ----------------------------------------------------------

    def drawn_parts(self, fixture: Fixture) -> list[PartDefinition]:
        """The parts whose pins are drawn: the listed ones, else the project's only one."""
        listed = fixture.listed("parts")
        if listed:
            return [self.parts[p] for p in listed if p in self.parts]
        return list(self.parts.values()) if len(self.parts) == 1 else []

    def pins(self, fixture: Fixture) -> list[Pinned]:
        found: dict[str, Pinned] = {}
        drawn = self.drawn_parts(fixture)
        for part in drawn:
            for name, pin in part.pins.items():
                found.setdefault(name, _pinned(name, pin))
        for wire in fixture.all_wires():
            name = wire_pin(wire, list(found.values()))
            if name and name not in found:
                # with no part to compare with, a wired pin is not a wrong one
                found[name] = Pinned(name=name, known=not drawn)
        return list(found.values())

    def specs(self, fixture: Fixture, pin: str) -> list[tuple[str, str, PartCharacteristic]]:
        """Each spec at a pin, as (part, name, spec)."""
        found = []
        for part in self.drawn_parts(fixture):
            net = part.pins[pin].net if pin in part.pins else None
            for name, spec in part.characteristics.items():
                if pin in spec.resolved_pins or (net and spec.net == net):
                    found.append((part.id, name, spec))
        return found

    # -- the instrument side ----------------------------------------------------

    def station_of(self, fixture: Fixture) -> str:
        """The station drawn: the first the fixture lists, else the project's default or
        first one, of those it fits."""
        listed = fixture.listed("stations")
        ids = sorted(self.station_files)
        if listed:
            fitting = [s for s in listed if s in self.station_files]
            return fitting[0] if fitting else (ids[0] if ids else "")
        default = self.project.default_station or ""
        return default if default in self.station_files else (ids[0] if ids else "")

    def station_name(self, station: str) -> str:
        return str(self.station_files.get(station, {}).get("name") or station)

    def _station_roles(self, station: str) -> dict[str, dict[str, Any]]:
        found = self.stations.get(station)
        if found is not None:
            return {
                name: config.model_dump(mode="json", exclude_none=True)
                for name, config in found.instruments.items()
            }
        roles = as_map(self.station_files.get(station, {}).get("instruments"))
        return {str(k): as_map(v) for k, v in roles.items() if v is not None}

    def roles(self, fixture: Fixture) -> list[Role]:
        """The station's instruments and the fixture's own."""
        entries = {**self._station_roles(self.station_of(fixture))}
        entries.update(fixture.entries("instruments"))
        found = []
        for name, config in entries.items():
            definition = str(config.get("definition") or "")
            loaded = self.instruments.get(definition)
            kind = str(config.get("type") or (loaded.type if loaded else ""))
            channels = tuple(
                (channel, tuple(t.value for t in topology.terminals))
                for channel, topology in (loaded.channels.items() if loaded else [])
            )
            what = (loaded.model or loaded.name or "") if loaded else ""
            found.append(
                Role(
                    name=name,
                    what=what or kind,
                    switch=kind == InstrumentType.SWITCH.value,
                    channels=channels,
                )
            )
        return found

    def capabilities(self, fixture: Fixture) -> list[StationCapability]:
        """What the drawn station and the fixture's own instruments can do, per channel."""
        station = self.stations.get(self.station_of(fixture))
        own = self.fixtures.get(fixture.id)
        if station is None:
            return []
        with self.ws.reading():
            if own is not None:
                try:
                    station = store.station_with_fixture(station, own)
                except ConfigError:
                    pass  # a role on both: the problem list says so
            return get_station_capabilities(station)

    def fit(
        self,
        fixture: Fixture,
        capabilities: list[StationCapability],
        pin: str,
        terminal: Terminal,
    ) -> Fit:
        specs = self.specs(fixture, pin)
        if not specs:
            return Fit()
        offered = [
            c
            for c in capabilities
            if c.role == terminal.role and c.channel in (None, terminal.channel or None)
        ]
        if not terminal.channel:
            offered = [c for c in capabilities if c.role == terminal.role]

        def served(depth: MatchDepth) -> list[tuple[str, PartCharacteristic]]:
            return [
                (name, spec)
                for _, name, spec in specs
                if any(
                    capability_satisfies(
                        c,
                        CapabilityRequirement(
                            capability=spec, characteristic_name=name, pins=[pin]
                        ),
                        depth,
                    )
                    for c in offered
                )
            ]

        with self.ws.reading():
            full = served(MatchDepth.RANGE)
            if full:
                return Fit(functions=tuple(dict.fromkeys(s.function.value for _, s in full)))
            direction = served(MatchDepth.DIRECTION)
        if direction:
            return Fit(ok=False, why=f"Its range does not cover {direction[0][0]}")
        if not offered:
            return Fit(ok=False, why="Its ranges are not known")
        functions = " or ".join(
            dict.fromkeys(s.function.value.replace("_", " ") for _, _, s in specs)
        )
        side = {"output": "input", "input": "output"}.get(specs[0][2].direction.value, "")
        return Fit(ok=False, why=f"It has no {functions} {side}".strip())

    # -- which wire a spec uses ------------------------------------------------

    def site_fixture(self, id: str, site: int | None) -> FixtureDefinition | None:
        """The loaded fixture as one site wires it."""
        loaded = self.fixtures.get(id)
        if loaded is None or site is None or not loaded.sites:
            return loaded
        try:
            return loaded.model_copy(update={"connections": loaded.site_connections(site)})
        except (ConfigError, IndexError):
            return None

    def served(self, fixture: Fixture, site: int | None) -> tuple[dict[str, list], list[str]]:
        """For each wire the (part, spec) a run takes through it, and what is missing: the
        pins whose specs have no wire, or why the lookup fails."""
        loaded = self.site_fixture(fixture.id, site)
        found: dict[str, list] = {}
        unwired: list[str] = []
        said: list[str] = []
        if loaded is None:
            return found, said
        for part in self.drawn_parts(fixture):
            for name, spec in part.characteristics.items():
                for pin in spec.resolved_pins:
                    net = part.pins[pin].net if pin in part.pins else None
                    try:
                        wire = loaded.connection_for_pin(pin, spec.function, net)
                    except ConfigError as exc:
                        said.append(f"{name}: {exc.problem}")
                        continue
                    if wire is None:
                        unwired.append(pin)
                    else:
                        found.setdefault(wire.name, []).append((part.id, name))
        pins = list(dict.fromkeys(unwired))
        if pins:
            verb = "have specs but no wire" if len(pins) > 1 else "has a spec but no wire"
            said.append(f"{', '.join(pins)} {verb}.")
        return found, said

    # -- what uses the fixture ---------------------------------------------------

    def named_by(self) -> list[str]:
        """The places that name this fixture file."""
        found = [
            f"fixtures/{name}"
            for name in folder_contents(self.ws, "fixtures")
            if name != self.id
            and (file_content(self.ws, self.root / "fixtures" / f"{name}.yaml") or {}).get("base")
            == self.id
        ]
        found += [a.id for a in self.assets if getattr(a, "fixture", None) == self.id]
        for name, content in self.files.items():
            if self.id in _values(content, ("fixture", "default_fixture")):
                found.append(name)
        return found

    def wire_users(self, name: str) -> list[str]:
        """The step files that name a connection, when no other fixture has one so called."""
        derived = _built_on(self.ws, self.id)
        for other, content in folder_contents(self.ws, "fixtures").items():
            if other not in [self.id, *derived] and as_map(content.get("connections")).get(name):
                return []
        return [file for file, content in self.files.items() if name in _named(content)]

    def site_users(self, site: str) -> list[str]:
        """The fixture's asset files that name a site."""
        return [
            a.id
            for a in self.assets
            if getattr(a, "fixture", None) == self.id and site in getattr(a, "sites", {})
        ]


def _pinned(name: str, pin: Pin) -> Pinned:
    return Pinned(
        name=name,
        designator=pin.designator or "",
        net=pin.net or "",
        type=str(getattr(pin.type, "value", pin.type) or "signal"),
    )


def _values(content: Any, keys: tuple[str, ...]) -> set[str]:
    """Every text value of these keys, anywhere in a file."""
    found: set[str] = set()
    if isinstance(content, dict):
        for key, value in content.items():
            if key in keys and isinstance(value, str):
                found.add(value)
            found |= _values(value, keys)
    elif isinstance(content, list):
        for value in content:
            found |= _values(value, keys)
    return found


def _named(content: Any) -> set[str]:
    """The connection names a file's ``connections:`` lists ask for."""
    found: set[str] = set()
    if isinstance(content, dict):
        for key, value in content.items():
            if key == "connections" and isinstance(value, list):
                found |= {str(v) for v in value}
            found |= _named(value)
    elif isinstance(content, list):
        for value in content:
            found |= _named(value)
    return found


# -- changing -------------------------------------------------------------------


def fit_problem(workspace: Workspace, id: str) -> str:
    """Why the fixture does not load, or does not fit its parts and stations; else empty."""
    root = workspace.root
    with workspace.reading():
        try:
            path, _ = store.definition_path("fixture", id, root)
            fixture = store.load_fixture(path)
            parts = store.fixture_parts_to_check(fixture, None, project_root=root)
            for station in _fitting(root, fixture) or [None]:
                store.check_fixture_fit(fixture, parts, station)
        except ConfigError as exc:
            return exc.problem
    return ""


def _fitting(root: Any, fixture: FixtureDefinition) -> list[StationDefinition]:
    """The stations ``validate`` checks a fixture against."""
    found: dict[Any, tuple[StationDefinition, list[str]]] = {}
    for path in store.definition_files(root / "stations", project_root=root):
        try:
            found[path] = (store.load_station(path), store.station_base_chain(path))
        except ConfigError:
            continue  # reported for that station
    try:
        templates = store.station_templates(list(found), project_root=root)
    except ConfigError:
        templates = set()
    return [
        station
        for path, (station, chain) in found.items()
        if path not in templates and store.fixture_fits_station(fixture, chain)
    ]


_WORDS = {
    "uut_pin": "pin",
    "function": "use",
    "instrument_role": "instrument",
    "instrument_channel": "channel",
    "instrument_terminal": "terminal",
    "uut_resource_name": "unit address",
    "manufacturer": "maker",
}


def _built_on(workspace: Workspace, id: str) -> list[str]:
    """The fixtures that build on this one, directly or through another."""
    contents = folder_contents(workspace, "fixtures")
    found = [id]
    for base in found:  # the list grows while it is walked
        found += [n for n, c in contents.items() if c.get("base") == base and n not in found]
    return found[1:]


class Editor(FileEditor):
    """One fixture file, to change."""

    def __init__(self, fixture: Fixture) -> None:
        super().__init__(fixture.ws, "fixture", fixture.id)
        self.fixture = fixture

    def entries(self, mapping: str) -> dict[str, Any]:
        return self.fixture.entries(mapping)

    def attempt(self, label: str, edits: list[Edit]) -> None:
        """Make one change, unless it would stop a fixture that loads and fits from doing so."""
        if not edits:
            return
        # this file and every one built on it, of those that load and fit now
        sound = [i for i in [self.id, *_built_on(self.ws, self.id)] if not fit_problem(self.ws, i)]
        if sound:
            trial = self.ws.copy()
            trial.change(label, edits)
            for id in sound:
                problem = fit_problem(trial, id)
                if problem:
                    said = problem if id == self.id else f"fixtures/{id} builds on this: {problem}"
                    raise Refused(said if said.endswith(".") else f"{said}.")
        self.commit(label, edits)

    def setting(self, key: str, value: str) -> None:
        label = f"{_WORDS.get(key, key).capitalize()} changed"
        if value.strip():
            self.attempt(label, [self._set((key,), value.strip())])
        elif key in self.own:
            self.attempt(label, [self._remove((key,))])

    def serialized(self, on: bool) -> None:
        said = "Each copy has a serial number" if on else "Copies have no serial number"
        if on or self.fixture.base.get("serialized"):
            self.attempt(said, [self._set(("serialized",), on)])
        elif "serialized" in self.own:
            self.attempt(said, [self._remove(("serialized",))])

    def build_on(self, base: str) -> None:
        if base:
            self.attempt(f"Builds on {base} now", [self._set(("base",), base)])
        elif "base" in self.own:
            self.attempt("Builds on nothing now", [self._remove(("base",))])

    def add_listed(self, key: str, value: str) -> None:
        now = self.fixture.listed(key)
        if value and value not in now:
            self.attempt(f"Added {value}", [self._set((key,), [*now, value])])

    def remove_listed(self, key: str, value: str) -> None:
        left = [item for item in self.fixture.listed(key) if item != value]
        label = f"Removed {value}"
        if left:
            own = as_list(self.own.get(key))
            if value in own and len(own) > 1:
                self.attempt(label, [self._remove((key, own.index(value)))])
            else:
                self.attempt(label, [self._set((key,), left)])
        elif self.fixture.base.get(key):
            self.attempt(label, [self._set((key,), None)])
        elif key in self.own:
            self.attempt(label, [self._remove((key,))])

    # -- wires --------------------------------------------------------------------

    def _wire_edits(self, name: str, entry: dict[str, Any]) -> list[Edit]:
        """The edits that give the shared wire ``name`` this content."""
        own = self.own.get("connections")
        if not isinstance(own, dict) or not own:
            stated = as_map(own)
            return [self._set(("connections",), {**stated, name: entry})]
        was = own.get(name)
        if isinstance(was, dict):
            return self._merge(("connections", name), was, entry)
        return [self._set(("connections", name), entry)]

    def _merge(self, path: tuple[str | int, ...], was: Any, now: Any) -> list[Edit]:
        """One edit for each thing that differs, so comments beside the rest stay."""
        if was == now:
            return []
        if not (isinstance(was, dict) and isinstance(now, dict) and was and now):
            return [self._set(path, now)]
        edits: list[Edit] = []
        for key, value in now.items():
            if key not in was:
                edits.append(self._set((*path, key), value))
            else:
                edits += self._merge((*path, key), was[key], value)
        return edits + [self._remove((*path, key)) for key in was if key not in now]

    def _site_edits(self, sites: list[dict[str, Any]]) -> list[Edit]:
        """The edits that give the fixture these sites."""
        for site in sites:
            wires = as_map(site.get("connections"))
            if not wires:
                site.pop("connections", None)
        own = self.own.get("sites")
        if not isinstance(own, list) or len(sites) < len(own):
            return [self._set(("sites",), sites)]
        edits: list[Edit] = []
        for index, site in enumerate(sites):
            if index < len(own):
                edits += self._merge(("sites", index), own[index], site)
            else:
                edits.append(self._set(("sites", index), site))
        return edits

    def set_wire(
        self, name: str, changes: dict[str, Any], site: int | None, label: str = ""
    ) -> None:
        """Change fields of a wire; ``None`` takes one away. At a site only what differs from
        the shared wire is stated."""
        said = label or f"{name}: {', '.join(_WORDS.get(k, k) for k in changes)} changed"
        if site is None:
            entry = copy.deepcopy(self.fixture.entries("connections")[name])
            for key, value in changes.items():
                if value is None:
                    entry.pop(key, None)
                else:
                    entry[key] = value
            self.attempt(said, self._wire_edits(name, entry))
            return
        sites = copy.deepcopy(self.fixture.sites)
        shared = self.fixture.entries("connections").get(name, {})
        wires = as_map(sites[site].get("connections"))
        entry = as_map(wires.get(name))
        for key, value in changes.items():
            if name in self.fixture.entries("connections") and shared.get(key) == value:
                entry.pop(key, None)
            elif value is None and key not in shared:
                entry.pop(key, None)
            else:
                entry[key] = value
        if entry:
            wires[name] = entry
        else:
            wires.pop(name, None)
        sites[site]["connections"] = wires
        self.attempt(said, self._site_edits(sites))

    def shared_again(self, name: str, field: str, site: int) -> None:
        """Take back what a site states for one field of a shared wire."""
        sites = copy.deepcopy(self.fixture.sites)
        wires = as_map(sites[site].get("connections"))
        entry = as_map(wires.get(name))
        entry.pop(field, None)
        if not entry:
            wires.pop(name, None)
        sites[site]["connections"] = wires
        self.attempt(f"{name} is back to the shared wire", self._site_edits(sites))

    def _instrument(self, role: Role, channel: str) -> dict[str, Any]:
        """The channel and terminal fields for one of a role's channels."""
        channels = dict(role.channels)
        if not channel and role.channels:
            channel = role.channels[0][0]
        terminals = channels.get(channel, ())
        return {
            "instrument_role": role.name,
            "instrument_channel": channel or None,
            "instrument_terminal": terminals[0] if terminals else None,
        }

    def pick_instrument(self, name: str, role: Role, site: int | None) -> None:
        self.set_wire(name, self._instrument(role, ""), site, f"{name}: instrument changed")

    def pick_channel(self, name: str, role: Role | None, channel: str, site: int | None) -> None:
        now = self.fixture.wires(site)[name]
        terminals = dict(role.channels).get(channel, ()) if role else ()
        terminal = str(now.get("instrument_terminal") or "")
        changes: dict[str, Any] = {"instrument_channel": channel or None}
        if terminals and terminal not in terminals:
            changes["instrument_terminal"] = terminals[0]
        self.set_wire(name, changes, site, f"{name}: channel changed")

    def move_wire(self, name: str, to: Terminal, site: int | None) -> None:
        at = " at this site" if site is not None else ""
        self.set_wire(
            name,
            {
                "instrument_role": to.role,
                "instrument_channel": to.channel or None,
                "instrument_terminal": to.terminal or None,
            },
            site,
            f"{name} goes to {to.words}{at}",
        )

    def wire(self, project: Project, pin: str, to: Terminal) -> str:
        """A new wire from a pin to a terminal; returns its name."""
        fixture = self.fixture
        pins = project.pins(fixture)
        capabilities = project.capabilities(fixture)
        specs = project.specs(fixture, pin)
        offered = project.fit(fixture, capabilities, pin, to).functions
        wires = fixture.wires()
        siblings = {n: w for n, w in wires.items() if wire_pin(w, pins) == pin}
        taken_names = set(wires)
        for site in range(len(fixture.sites)):
            taken_names |= set(fixture.wires(site))
        best = next(
            (
                name
                for _, name, spec in specs
                if spec.function.value in offered[:1] and name not in taken_names
            ),
            pin,
        )
        name = _fresh(taken_names, re.sub(r"[^A-Za-z0-9_]+", "_", best).strip("_").lower())
        entry: dict[str, Any] = {"uut_pin": pin, "instrument_role": to.role}
        if to.channel:
            entry["instrument_channel"] = to.channel
        if to.terminal:
            entry["instrument_terminal"] = to.terminal
        edits: list[Edit] = []
        if siblings:
            taken = {str(w.get("function")) for w in siblings.values() if w.get("function")}
            function = next((f for f in offered if f not in taken), "")
            for other, wire in siblings.items():
                if wire.get("function"):
                    continue
                theirs = project.fit(fixture, capabilities, pin, wire_terminal(wire)).functions
                own = next((f for f in theirs if f != function), "")
                if not own or not function:
                    raise Refused(
                        f"{pin} already goes to {wire_terminal(wire).words}. A second wire needs "
                        "its own function, and this pin has no other spec for it."
                    )
                stated = {**wire, "function": own}
                edits += self._wire_edits(other, stated)
            if not function:
                listed = " and ".join(sorted(t.replace("_", " ") for t in taken))
                raise Refused(
                    f"{pin} already has a wire for {listed}. Move that wire instead, or add a "
                    "spec for something else."
                )
            entry["function"] = function
        said = f"Wired {pin} to {to.words}"
        route = _through(project, fixture, entry, pin, pins)
        if route:
            entry["route"] = route
            said += f" through {route['switch_role']} {route['channels'][0]}"
        stated = as_map(self.own.get("connections"))
        if edits and name not in stated:
            edits.append(self._set(("connections", name), entry))
        else:
            edits += self._wire_edits(name, entry)
        self.attempt(said, edits)
        return name

    def delete_wire(self, name: str, users: list[str]) -> None:
        if users:
            raise Refused(f"{name} is used by {some(users)}. Take it out there first.")
        edits: list[Edit] = []
        sites = copy.deepcopy(self.fixture.sites)
        cut = False
        for site in sites:
            wires = as_map(site.get("connections"))
            if wires.pop(name, None) is not None:
                cut = True
                site["connections"] = wires
        if cut:
            edits += self._site_edits(sites)
        if name in as_map(self.fixture.base.get("connections")):
            if isinstance(self.own.get("connections"), dict):
                edits.append(self._set(("connections", name), None))
            else:
                edits.append(self._set(("connections",), {name: None}))
        elif name in as_map(self.own.get("connections")):
            last = len(as_map(self.own.get("connections"))) == 1
            edits.append(self._remove(("connections",) if last else ("connections", name)))
        elif not cut:
            raise Refused(f"{name} is a wire of one site only.")
        self.attempt(f"Deleted {name}" + (", with what its sites change" if cut else ""), edits)

    def rename_wire(self, name: str, text: str, users: list[str]) -> str:
        new = re.sub(r"[^A-Za-z0-9_]+", "_", text.strip()).strip("_")
        if not new:
            raise Refused("A wire needs a name.")
        if new == name:
            return name
        every = set(self.fixture.wires())
        for site in range(len(self.fixture.sites)):
            every |= set(self.fixture.wires(site))
        if new in every or new in as_map(self.own.get("connections")):
            raise Refused(f"{new} is taken.")
        if name in as_map(self.fixture.base.get("connections")):
            raise Refused(f"{name} comes from {self.own['base']}. Rename it there.")
        if name not in as_map(self.own.get("connections")):
            raise Refused(f"{name} is a wire of one site only. Rename it in the file.")
        if users:
            raise Refused(
                f"{name} is used by {some(users)}. Renaming it here would cut "
                f"{'them' if len(users) > 1 else 'that'} loose."
            )
        label = f"{name} is {new} now"
        edits: list[Edit] = [
            RenameKey(kind="fixture", id=self.id, path=("connections", name), name=new)
        ]
        for index, site in enumerate(as_list(self.own.get("sites"))):
            if name in as_map(as_map(site).get("connections")):
                path = ("sites", index, "connections", name)
                edits.append(RenameKey(kind="fixture", id=self.id, path=path, name=new))
        self.attempt(label, edits)
        return new

    def route(self, name: str, part: str, text: str, site: int | None) -> None:
        """Change one thing of a wire's switch route: ``switch_role``, ``channels`` or
        ``settling_ms``."""
        now = self.fixture.wires(site)[name].get("route")
        route = copy.deepcopy(as_map(now))
        if part == "switch_role":
            if not text:
                self.set_wire(name, {"route": None}, site, f"{name} is wired directly now")
                return
            route = {"switch_role": text, "channels": as_list(route.get("channels"))}
            route["settling_ms"] = as_map(now).get("settling_ms", 10)
        elif part == "channels":
            route["channels"] = [c.strip() for c in text.split(",") if c.strip()]
        else:
            value = number(text)
            if value is None:
                route.pop("settling_ms", None)
            else:
                route["settling_ms"] = value
        self.set_wire(name, {"route": route}, site, f"Switch of {name} changed")

    # -- sites ---------------------------------------------------------------------

    def add_site(self) -> None:
        sites = copy.deepcopy(self.fixture.sites)
        taken = {str(s.get("name")) for s in sites}
        if not sites:
            sites = [{"name": "left"}, {"name": "right"}]
        else:
            sites.append({"name": _fresh(taken, f"site_{len(sites) + 1}")})
        own = self.own.get("sites")
        if not isinstance(own, list):
            self.attempt("Added a site", [self._set(("sites",), sites)])
        else:
            self.attempt("Added a site", self._site_edits(sites))

    def remove_site(self, index: int, users: list[str]) -> None:
        if users:
            raise Refused(f"This site is named by {some(users)}. Take it out there first.")
        sites = self.fixture.sites
        lost = len(as_map(sites[index].get("connections")))
        said = "Removed a site" + (", with what it changed" if lost else "")
        own = self.own.get("sites")
        if len(sites) <= 2:  # one site is no sites
            inherited = self.fixture.base.get("sites")
            edit = self._set(("sites",), None) if inherited else self._remove(("sites",))
            self.attempt("Removed the sites", [edit])
        elif isinstance(own, list):
            self.attempt(said, [self._remove(("sites", index))])
        else:
            self.attempt(said, [self._set(("sites",), sites[:index] + sites[index + 1 :])])

    def rename_site(self, index: int, text: str, users: list[str]) -> None:
        name = text.strip()
        sites = copy.deepcopy(self.fixture.sites)
        if name == str(sites[index].get("name") or ""):
            return
        if users:
            raise Refused(f"This site is named by {some(users)}. Take it out there first.")
        if name:
            sites[index]["name"] = name
        else:
            sites[index].pop("name", None)
        self.attempt("Site name changed", self._site_edits(sites))


def _through(
    project: Project,
    fixture: Fixture,
    entry: dict[str, Any],
    pin: str,
    pins: list[Pinned],
) -> dict[str, Any] | None:
    """The switch route a new wire takes when its terminal is already switched: the same
    switch, on its first free channel."""
    wires = fixture.wires()
    shared = [
        w
        for w in wires.values()
        if wire_terminal(w) == wire_terminal(entry) and wire_pin(w, pins) != pin and route_of(w)
    ]
    if not shared:
        return None
    switch = route_of(shared[0])
    assert switch is not None
    role = next((r for r in project.roles(fixture) if r.name == switch[0]), None)
    used = {
        c for w in wires.values() for r in [route_of(w)] if r and r[0] == switch[0] for c in r[1]
    }
    free = next((c for c, _ in (role.channels if role else ()) if c not in used), "")
    if not free:
        return None
    return {**as_map(shared[0].get("route")), "channels": [free]}


def _fresh(taken: set[str], name: str) -> str:
    name = name or "wire"
    found, count = name, 2
    while found in taken:
        found, count = f"{name}_{count}", count + 1
    return found
