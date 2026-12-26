"""What the fixture editor shows and what each of its actions changes. No UI code here.

Whether a pin goes with a channel is decided by the capability matching a station match
uses, which spec a wire serves by the fixture's own lookup, and whether the result is a
fixture by the loader and ``check_fixture_fit``, as ``validate`` runs them.
"""

from __future__ import annotations

import copy
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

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
from testerkit.ui.editor.project import folder_contents
from testerkit.ui.editor.references import (
    References,
    built_on,
    connections_named,
    fixture_named_by,
    site_users,
    step_files,
)
from testerkit.ui.editor.values import Refused, as_list, as_map, number, some
from testerkit.ui.pages.fixtures.wiring_drawing import (
    Pinned,
    Role,
    Terminal,
    route_of,
    wire_pin,
    wire_terminal,
)


class Fit(BaseModel):
    """Whether an instrument channel serves a pin's specs."""

    model_config = ConfigDict(frozen=True)

    ok: bool = True
    functions: tuple[str, ...] = ()
    why: str = ""


class Served(BaseModel):
    """What a run takes through the wires."""

    specs: dict[str, list[tuple[str, str]]] = Field(default_factory=dict)
    """By wire, each (part, spec) measured through it."""
    pins: dict[str, list[str]] = Field(default_factory=dict)
    """By pin, the wires taken for its specs; a wire may reach a pin by its net."""
    missing: list[str] = Field(default_factory=list)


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


# -- the files around the fixture ------------------------------------------------


class Project(References):
    """The files a fixture is made from and used by."""

    def __init__(self, workspace: Workspace, id: str) -> None:
        super().__init__(workspace)
        self.ws = workspace
        self.id = id
        self.station_ids = self._ids("stations")
        self.part_ids = self._ids("parts")
        with workspace.reading():
            self.templates = self._templates()
        self.unreadable = [f for f in self.unreadable if f != f"fixtures/{id}.yaml"]
        self.files = step_files(workspace)
        """What each file that names fixtures or connections states."""
        self.definitions = folder_contents(workspace, "instruments")
        self.station_files = folder_contents(workspace, "stations")
        self.part_files = folder_contents(workspace, "parts")

    def _ids(self, folder: str) -> set[str]:
        """The ids of a folder's files, unsaved ones counted, broken ones included."""
        with self.ws.reading():
            paths = store.definition_files(self.root / folder, project_root=self.root)
        return {p.stem for p in paths} | set(folder_contents(self.ws, folder))

    def _templates(self) -> set[str]:
        paths = {
            path.stem: path
            for path in store.definition_files(self.root / "stations", project_root=self.root)
            if path.stem in self.stations
        }
        try:
            found = store.station_templates(list(paths.values()), project_root=self.root)
        except ConfigError:
            return set()
        return {path.stem for path in found}

    def selectable(self) -> list[tuple[StationDefinition, list[str]]]:
        """The stations a run could select, with their ``base:`` chains."""
        return [
            (station, self.station_chains[id])
            for id, station in self.stations.items()
            if id not in self.templates
        ]

    def missing(self, kind: str, id: str) -> str:
        """Why the station or part ``id`` cannot be drawn from; empty when it loads."""
        loaded, ids = (
            (self.stations, self.station_ids) if kind == "station" else (self.parts, self.part_ids)
        )
        if id in loaded:
            return ""
        if id not in ids:
            return f"There is no {kind} file {id}."
        file = f"{kind}s/{id}.yaml"
        reason = self.reasons.get(file, "").partition("\n")[0].rstrip(".")
        return f"{file} does not load: {reason}."

    def notes(self, fixture: Fixture) -> list[str]:
        """What to say above the drawing: what does not load, and which station is drawn."""
        drawn = self.station_of(fixture)
        listed = fixture.listed("stations")
        said = [self.missing("station", s) for s in listed or ([drawn] if drawn else [])]
        said += [self.missing("part", p) for p in fixture.listed("parts")]
        if len(listed) > 1 and drawn:
            others = ", ".join(s for s in listed if s != drawn)
            said.append(
                f"These are the instruments of {self.station_name(drawn)}. "
                f"The fixture also lists {others}."
            )
        return [s for s in said if s]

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
        """The station drawn, never one the fixture does not list: the first listed one that
        loads. With none listed, the project's default, else the first that is no template."""
        listed = fixture.listed("stations")
        if listed:
            there = [s for s in listed if s in self.station_ids]
            return next((s for s in there if s in self.stations), there[0] if there else "")
        default = self.project.default_station or ""
        if default in self.station_ids:
            return default
        return min(
            self.station_ids,
            key=lambda s: (s not in self.stations, s in self.templates, s),
            default="",
        )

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
        loaded = self.fixtures.get(fixture.id)
        own = store.fixture_roles(loaded) if loaded is not None else {}
        driver = fixture.id if loaded is not None and loaded.driver else ""
        if driver:
            entries[driver] = own[driver].model_dump(mode="json", exclude_none=True)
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
                    driver=name == driver,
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
        broken = [p for p in fixture.listed("parts") if p not in self.parts]
        if broken:
            return Fit(ok=False, why=f"parts/{broken[0]}.yaml does not load")
        station = self.station_of(fixture)
        if station and station not in self.stations:
            return Fit(ok=False, why=f"stations/{station}.yaml does not load")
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

    def served(self, fixture: Fixture, site: int | None) -> Served:
        """Which wire a run takes for each spec, and what is missing."""
        loaded = self.site_fixture(fixture.id, site)
        found = Served()
        if loaded is None:
            return found
        wires = fixture.wires(site)
        pins = self.pins(fixture)
        bare: list[str] = []
        for part in self.drawn_parts(fixture):
            for name, spec in part.characteristics.items():
                for pin in spec.resolved_pins:
                    net = part.pins[pin].net if pin in part.pins else None
                    try:
                        wire = loaded.connection_for_pin(pin, spec.function, net)
                    except ConfigError as exc:
                        found.missing.append(f"{name}: {exc.problem}")
                        continue
                    if wire is not None:
                        found.specs.setdefault(wire.name, []).append((part.id, name))
                        found.pins.setdefault(pin, []).append(wire.name)
                    elif any(
                        wire_pin(w, pins) == pin or (net and w.get("net") == net)
                        for w in wires.values()
                    ):
                        function = spec.function.value.replace("_", " ")
                        found.missing.append(f"{pin} is wired, but not for {function} ({name}).")
                    else:
                        bare.append(pin)
        bare = list(dict.fromkeys(bare))
        if bare:
            verb = "have specs but no wire" if len(bare) > 1 else "has a spec but no wire"
            found.missing.append(f"{', '.join(bare)} {verb}.")
        return found

    # -- what uses the fixture ---------------------------------------------------

    def named_by(self) -> list[str]:
        """The places that name this fixture file."""
        return fixture_named_by(self.ws, self.id, self.assets, self.files)

    def wire_users(self, name: str) -> list[str]:
        """The step files that name a connection, whatever other fixtures have one so called."""
        return [file for file, content in self.files.items() if name in connections_named(content)]

    def site_users(self, site: str) -> list[str]:
        """The asset files that name a site of this fixture, or of one that takes it over."""
        return site_users(self.ws, self.id, site, self.assets)


def _pinned(name: str, pin: Pin) -> Pinned:
    return Pinned(
        name=name,
        designator=pin.designator or "",
        net=pin.net or "",
        type=str(getattr(pin.type, "value", pin.type) or "signal"),
    )


# -- changing -------------------------------------------------------------------


def fit_problem(
    workspace: Workspace, id: str, selectable: list[tuple[StationDefinition, list[str]]]
) -> str:
    """Why the fixture does not load, or does not fit its parts and stations; else empty."""
    root = workspace.root
    with workspace.reading():
        try:
            path, _ = store.definition_path("fixture", id, root)
            fixture = store.load_fixture(path)
            store.check_fixture_against(fixture, selectable, project_root=root)
        except ConfigError as exc:
            return exc.problem
    return ""


_UNSEARCHED = "Names inside test code are not searched."
_WORDS = {
    "uut_pin": "pin",
    "function": "use",
    "instrument_role": "instrument",
    "instrument_channel": "channel",
    "instrument_terminal": "terminal",
    "uut_resource_name": "unit address",
    "manufacturer": "maker",
}


class Editor(FileEditor):
    """One fixture file, to change."""

    words = _WORDS

    def __init__(self, fixture: Fixture, project: Project | None = None) -> None:
        super().__init__(fixture.ws, "fixture", fixture.id)
        self.fixture = fixture
        self._project = project
        self._copied = ""  # the base whose content the change being made copies here

    @property
    def project(self) -> Project:
        if self._project is None:
            self._project = Project(self.ws, self.id)
        return self._project

    def entries(self, mapping: str) -> dict[str, Any]:
        return self.fixture.entries(mapping)

    def attempt(self, label: str, edits: list[Edit]) -> None:
        """Make one change, unless it would stop a fixture that loads and fits from doing so."""
        copied, self._copied = self._copied, ""
        if not edits:
            return
        stations = self.project.selectable()
        # this file and every one built on it, of those that load and fit now
        sound = [
            i
            for i in [self.id, *built_on(self.ws, self.id)]
            if not fit_problem(self.ws, i, stations)
        ]
        if sound:
            trial = self.ws.copy()
            trial.change(label, edits)
            for id in sound:
                problem = fit_problem(trial, id, stations)
                if problem:
                    said = problem if id == self.id else f"fixtures/{id} builds on this: {problem}"
                    raise Refused(said if said.endswith(".") else f"{said}.")
        self.commit(label, edits, copied_from=copied)

    def rename_file(self, text: str, named_by: list[str]) -> str:
        """Also in the wires, the role of the fixture's own controller: it is the file's name."""
        old, driver = self.id, self.fixture.all.get("driver")
        new = super().rename_file(text, named_by)
        if new == old or not driver:
            return new
        said, self.id = self.said, new
        own = self.own
        places: list[tuple[tuple[str | int, ...], Any]] = [
            (("connections",), own.get("connections"))
        ]
        for index, site in enumerate(as_list(own.get("sites"))):
            places.append((("sites", index, "connections"), as_map(site).get("connections")))
        edits: list[Edit] = []
        for path, wires in places:
            for name, wire in as_map(wires).items():
                entry = as_map(wire)
                if entry.get("instrument_role") == old:
                    edits.append(self._set((*path, name, "instrument_role"), new))
                if as_map(entry.get("route")).get("switch_role") == old:
                    edits.append(self._set((*path, name, "route", "switch_role"), new))
        if edits:
            self.commit(f"{said}, in its wires too", edits)
            said = self.said
        self.said = said
        return new

    def build_on(self, base: str) -> None:
        edits: list[Edit] = []
        if not base:  # with no base, leaving one of its entries out means nothing
            gone = self.fixture.left_out()
            for mapping in dict.fromkeys(m for m, _ in gone):
                names = [n for m, n in gone if m == mapping]
                if len(names) == len(as_map(self.own.get(mapping))):
                    edits.append(self._remove((mapping,)))
                else:
                    edits += [self._remove((mapping, n)) for n in names]
        if base:
            self.attempt(f"Builds on {base} now", [self._set(("base",), base)])
        elif "base" in self.own:
            self.attempt("Builds on nothing now", [*edits, self._remove(("base",))])

    def serialized(self, on: bool) -> None:
        said = "Each copy has a serial number" if on else "Copies have no serial number"
        if on or self.fixture.base.get("serialized"):
            self.attempt(said, [self._set(("serialized",), on)])
        elif "serialized" in self.own:
            self.attempt(said, [self._remove(("serialized",))])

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
        if name in as_map(self.fixture.base.get("connections")) and name not in as_map(own):
            self._copied = str(self.own["base"])
        if not isinstance(own, dict) or not own:
            stated = as_map(own)
            return [self._set(("connections",), {**stated, name: entry})]
        was = own.get(name)
        if isinstance(was, dict):
            return self.merge(("connections", name), was, entry)
        return [self._set(("connections", name), entry)]

    def _site_edits(self, sites: list[dict[str, Any]]) -> list[Edit]:
        """The edits that give the fixture these sites."""
        for site in sites:
            wires = as_map(site.get("connections"))
            if not wires:
                site.pop("connections", None)
        own = self.own.get("sites")
        if not isinstance(own, list) and self.fixture.base.get("sites"):
            self._copied = str(self.own["base"])
        if not isinstance(own, list) or len(sites) < len(own):
            return [self._set(("sites",), sites)]
        edits: list[Edit] = []
        for index, site in enumerate(sites):
            if index < len(own):
                edits += self.merge(("sites", index), own[index], site)
            else:
                edits.append(self._set(("sites", index), site))
        return edits

    def set_wire(
        self, name: str, changes: dict[str, Any], site: int | None, label: str = ""
    ) -> None:
        """Change fields of a wire; ``None`` takes one away. At a site only what differs from
        the shared wire is stated."""
        said = label or f"{name}: {', '.join(_WORDS.get(k, k) for k in changes)} changed"
        now = self.fixture.wires(site)[name]
        if "uut_pin" in changes and now.get("net"):
            # the net is the pin's: a wire that kept the old one would still serve it
            pins = self.project.pins(self.fixture)
            net = next((p.net for p in pins if p.name == changes["uut_pin"]), "")
            changes = {**changes, "net": net or None}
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
        if field == "uut_pin":
            entry.pop("net", None)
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
        # with no definition to choose from, the channel and terminal stay as written
        changes = self._instrument(role, "") if role.channels else {"instrument_role": role.name}
        self.set_wire(name, changes, site, f"{name}: instrument changed")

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
        entry: dict[str, Any] = {"uut_pin": pin, "instrument_role": to.role}
        if to.channel:
            entry["instrument_channel"] = to.channel
        if to.terminal:
            entry["instrument_terminal"] = to.terminal
        edits: list[Edit] = []
        note = ""
        if siblings:
            taken = {str(w.get("function")) for w in siblings.values() if w.get("function")}
            plain = [(n, w) for n, w in siblings.items() if not w.get("function")]
            keeps = ""
            for other, wire in plain:
                # it keeps what a run measures through it now
                served = project.served(fixture, None).specs.get(other, [])
                theirs = [s.function.value for _, n, s in specs if any(n == m for _, m in served)]
                theirs = theirs or list(
                    project.fit(fixture, capabilities, pin, wire_terminal(wire)).functions
                )
                keeps = theirs[0] if theirs else ""
            # with no function the two agree on, one the pin has a spec for
            wanted = offered or tuple(dict.fromkeys(s.function.value for _, _, s in specs))
            function = next((f for f in wanted if f not in taken and f != keeps), "")
            if plain and not (keeps and function):
                raise Refused(
                    f"{pin} already goes to {wire_terminal(plain[0][1]).words}. A second wire "
                    "needs its own function, and this pin has no other spec for it."
                )
            if not function:
                listed = " and ".join(sorted(t.replace("_", " ") for t in taken))
                raise Refused(
                    f"{pin} already has a wire for {listed}. Move that wire instead, or add a "
                    "spec for something else."
                )
            for other, wire in plain:
                edits += self._wire_edits(other, {**wire, "function": keeps})
                note += f". {other} is for {keeps.replace('_', ' ')} only now"
            entry["function"] = function
        # named for the first spec it serves that no wire has the name of
        uses = entry.get("function") or next(iter(offered), "")
        best = next(
            (
                name
                for _, name, spec in specs
                if spec.function.value == uses and name not in taken_names
            ),
            pin,
        )
        name = _fresh(taken_names, re.sub(r"[^A-Za-z0-9_]+", "_", best).strip("_").lower())
        said = f"Wired {pin} to {to.words}"
        route, through = _through(project, fixture, entry, pin, pins)
        if route:
            entry["route"] = route
        stated = as_map(self.own.get("connections"))
        if edits and name not in stated:
            edits.append(self._set(("connections", name), entry))
        else:
            edits += self._wire_edits(name, entry)
        self.attempt(said + through + note, edits)
        return name

    def delete_wire(self, name: str, users: list[str]) -> None:
        if users:
            raise Refused(
                f"{name} is used by {some(users)}. Take it out there first. {_UNSEARCHED}"
            )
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
                f"{'them' if len(users) > 1 else 'that'} loose. {_UNSEARCHED}"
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
            elif value < 0:
                raise Refused("The wait is a number of milliseconds, 0 or more.")
            else:
                route["settling_ms"] = value
        if part != "settling_ms":
            self._check_channels(str(route.get("switch_role") or ""), route.get("channels"))
        self.set_wire(name, {"route": route}, site, f"Switch of {name} changed")

    def _check_channels(self, role: str, channels: Any) -> None:
        """Refuse a channel the switch does not have, when its definition says which it has."""
        found = next((r for r in self.project.roles(self.fixture) if r.name == role), None)
        has = [c for c, _ in found.channels] if found else []
        bad = next((c for c in as_list(channels) if has and str(c) not in has), None)
        if bad is not None:
            raise Refused(f"{role} has no channel {bad}. It has {', '.join(has)}.")

    # -- sites ---------------------------------------------------------------------

    def add_site(self) -> None:
        if self.fixture.all.get("driver") or self.fixture.entries("instruments"):
            raise Refused(
                "This fixture has a driver or instruments of its own, so it holds one board only."
            )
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
        if name.lstrip("-").isdigit():
            raise Refused(
                "A site name cannot be only a number: a run reads a number as the site's position."
            )
        if name and name in [s.get("name") for i, s in enumerate(sites) if i != index]:
            raise Refused(f"Another site is already called {name}.")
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
) -> tuple[dict[str, Any] | None, str]:
    """The switch route a new wire takes when its terminal is already switched, and what to
    say: the same switch, on its first free channel."""
    wires = fixture.wires()
    shared = [
        w
        for w in wires.values()
        if wire_terminal(w) == wire_terminal(entry) and wire_pin(w, pins) != pin and route_of(w)
    ]
    if not shared:
        return None, ""
    switch = route_of(shared[0])
    assert switch is not None
    route = as_map(shared[0].get("route"))
    if len(switch[1]) != 1:  # which channels make a whole path cannot be told
        return {**route, "channels": []}, f" through {switch[0]}. Say which channels it closes"
    role = next((r for r in project.roles(fixture) if r.name == switch[0]), None)
    every = [*wires.values(), *fixture.all_wires()]
    used = {c for w in every for r in [route_of(w)] if r and r[0] == switch[0] for c in r[1]}
    free = next((c for c, _ in (role.channels if role else ()) if c not in used), "")
    if not free:
        return None, f". {switch[0]} has no free channel, so it goes directly to the terminal"
    return {**route, "channels": [free]}, f" through {switch[0]} {free}"


def _fresh(taken: set[str], name: str) -> str:
    name = name or "wire"
    found, count = name, 2
    while found in taken:
        found, count = f"{name}_{count}", count + 1
    return found
