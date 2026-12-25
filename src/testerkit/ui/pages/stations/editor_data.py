"""What the station editor shows and what each of its actions changes. No UI code here.

A station being edited may not load (a new role that names nothing yet), so this works on
what the files state. Whether the result is a station is for the loader and ``validate`` to say.
"""

from __future__ import annotations

import copy
import re
from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict

from testerkit import store
from testerkit.config_errors import ConfigError
from testerkit.editing import RenameKey, Workspace
from testerkit.models.asset import InstrumentAsset, StationAsset
from testerkit.ui.editor.changes import FileEditor
from testerkit.ui.editor.project import file_content, folder_contents
from testerkit.ui.editor.references import References
from testerkit.ui.editor.values import Refused, as_list, as_map, number, plain, some

# the files whose steps name station roles
_STEP_FOLDERS = ("sequences", "profiles", "tests")


class Station:
    """One station file of a workspace: what it states, and what it has with its base."""

    def __init__(self, workspace: Workspace, id: str) -> None:
        self.ws = workspace
        self.id = id
        self.own = workspace.content("station", id)
        self.problem = ""
        self.all = self.own
        self.base_roles: dict[str, Any] = {}
        base = self.own.get("base")
        if base:
            try:
                self.all = workspace.effective("station", id)
                self.base_roles = as_map(
                    workspace.effective("station", str(base)).get("instruments")
                )
            except ConfigError as exc:
                self.problem = exc.problem

    @property
    def roles(self) -> dict[str, dict[str, Any]]:
        found = as_map(self.all.get("instruments"))
        return {str(k): as_map(v) for k, v in found.items() if v is not None}

    def inherited(self, role: str) -> bool:
        return bool(self.own.get("base")) and role not in as_map(self.own.get("instruments"))

    def overrides(self, role: str) -> bool:
        """Whether the file states a role that its base has too."""
        return role in as_map(self.own.get("instruments")) and role in self.base_roles

    def left_out(self) -> list[str]:
        """Roles of the base this station removes with ``name: null``."""
        stated = as_map(self.own.get("instruments"))
        return [str(name) for name, entry in stated.items() if entry is None]


class Card(BaseModel):
    """One role of a station as its card shows it."""

    model_config = ConfigDict(frozen=True)

    role: str
    what: str
    address: str
    needs_address: bool
    mock: bool
    inherited: bool
    serial: str
    asset: str
    """The asset file of this serial number; empty when there is none."""
    last: date | None
    due: date | None
    channels: tuple[tuple[str, str], ...]
    """Each channel shown, with the pins a fixture wires to it."""


class Project(References):
    """The files a station and its roles use and are used by."""

    def __init__(self, workspace: Workspace, id: str) -> None:
        super().__init__(workspace)
        self.ws = workspace
        self.id = id
        self.unreadable = [f for f in self.unreadable if f != f"stations/{id}.yaml"]
        self.files: dict[str, dict[str, Any]] = {}
        """What each file that names roles states, by ``folder/name``."""
        for folder in _STEP_FOLDERS:
            for name, content in folder_contents(workspace, folder).items():
                self.files[f"{folder}/{name}"] = content
        project = file_content(workspace, self.root / "testerkit.yaml")
        self.settings_file = project or {}
        if project is not None:
            self.files["testerkit.yaml"] = project
        self.definitions = folder_contents(workspace, "instruments")

    def label(self, definition: str) -> str:
        """A definition as a dropdown lists it: ``model, name``."""
        found = self.instruments.get(definition)
        if found is None:
            return definition
        words = [w for w in (found.model, found.name) if w]
        return ", ".join(dict.fromkeys(words)) or definition

    def asset_for(self, role: dict[str, Any]) -> InstrumentAsset | None:
        """The asset a run takes this role's calibration from."""
        definition, serial = str(role.get("definition") or ""), str(role.get("serial_number") or "")
        if not definition or not serial:
            return None
        found = store.find_asset_in(
            self.assets, "instrument", self.chains.get(definition, [definition]), serial
        )
        return found if isinstance(found, InstrumentAsset) else None

    def openable(self, config: dict[str, Any]) -> bool:
        """Whether a run has something to open: a role that is not simulated needs a
        driver, its own or its definition's, or an address."""
        found = self.instruments.get(str(config.get("definition") or ""))
        driver = config.get("driver") or (found.driver if found else None)
        return bool(config.get("mock") or config.get("resource_name") or driver)

    def serials(self, definition: str) -> list[str]:
        """The serial numbers of the assets a role of this definition can name."""
        chain = self.chains.get(definition, [definition])
        return sorted(
            a.serial_number
            for a in self.assets
            if isinstance(a, InstrumentAsset) and a.instrument in chain
        )

    def card(self, station: str, role: str, config: dict[str, Any], inherited: bool) -> Card:
        definition = str(config.get("definition") or "")
        found = self.instruments.get(definition)
        asset = self.asset_for(config)
        address = str(config.get("resource_name") or "")
        mock = bool(config.get("mock"))
        return Card(
            role=role,
            what=self.label(definition) if definition else str(config.get("type") or ""),
            address=address,
            needs_address=not self.openable(config),
            mock=mock,
            inherited=inherited,
            serial=str(config.get("serial_number") or ""),
            asset=asset.id if asset else "",
            last=asset.cal_last if asset else None,
            due=asset.cal_due if asset else None,
            channels=self._channels(station, role, list(found.channels) if found else []),
        )

    def _channels(
        self, station: str, role: str, channels: list[str]
    ) -> tuple[tuple[str, str], ...]:
        pins: dict[str, list[str]] = {}
        for _, _, wire in self.wires(station, role):
            direct = wire.instrument_role == role
            name = (
                wire.instrument_channel
                if direct
                else "+".join(wire.route.channels)
                if wire.route
                else None
            )
            pin = wire.uut_pin or wire.net
            if name and pin and pin not in pins.setdefault(name, []):
                pins[name].append(pin)
        shown = channels[:8] + [c for c in channels[8:] if c in pins]
        shown += [c for c in pins if c not in channels]
        return tuple((c, ", ".join(pins.get(c, []))) for c in shown)

    # -- what uses the station and its roles ----------------------------------

    def _built_on_this(self) -> list[str]:
        """This station and every station built on it."""
        return [self.id] + [
            name
            for name, chain in self.station_chains.items()
            if name != self.id and self.id in chain
        ]

    def wired(self, role: str) -> list[str]:
        """The fixture connections through this role, as ``fixture › connection``."""
        found = [
            f"{fixture} › {key}"
            for station in self._built_on_this()
            for fixture, key, _ in self.wires(station, role)
        ]
        return list(dict.fromkeys(found))

    def role_users(self, role: str) -> list[str]:
        """Everything a change of this role's name would cut loose."""
        found = self.wired(role)
        stations = self._built_on_this()
        for asset in self.assets:
            if isinstance(asset, StationAsset) and asset.station in stations:
                if role in asset.instruments:
                    found.append(asset.id)
        for name, content in self.files.items():
            if role in _roles_named(content):
                found.append(name)
        for name in stations[1:]:
            path, _ = store.definition_path("station", name, self.root)
            if role in as_map((file_content(self.ws, path) or {}).get("instruments")):
                found.append(f"stations/{name}")
        return list(dict.fromkeys(found))

    def named_by(self) -> list[str]:
        """The places that name this station file."""
        found = [
            f"fixtures/{name}"
            for name, fixture in self.fixtures.items()
            if self.id in (fixture.stations or [])
        ]
        found += [a.id for a in self.assets if getattr(a, "station", None) == self.id]
        found += [f"profiles/{p.id}" for p in self.profiles if self.id in (p.config.stations or [])]
        for name in self.stations:
            if name == self.id:
                continue
            path, _ = store.definition_path("station", name, self.root)
            if (file_content(self.ws, path) or {}).get("base") == self.id:
                found.append(f"stations/{name}")
        if self.settings_file.get("default_station") == self.id:
            found.append("testerkit.yaml")
        return found

    def builds_on(self, contents: dict[str, dict[str, Any]]) -> list[str]:
        """The stations this one can build on without going in a circle."""

        def leads_back(other: str) -> bool:
            seen: set[str] = set()
            while other and other not in seen:
                if other == self.id:
                    return True
                seen.add(other)
                other = str(contents.get(other, {}).get("base") or "")
            return False

        return [name for name in sorted(contents) if not leads_back(name)]


def _roles_named(content: Any) -> set[str]:
    """The station roles that a sequence, profile, sidecar or project file names."""
    found: set[str] = set()
    if isinstance(content, dict):
        for key, value in content.items():
            if key == "roles":
                named = value.values() if isinstance(value, dict) else as_list(value)
                found |= {str(v) for v in named}
            elif key == "reserve":
                found |= {str(v) for v in as_list(value)}
            elif key == "mocks":
                targets = (as_map(m).get("target") for m in as_list(value))
                found |= {str(t).split(".")[0] for t in targets if t}
            elif key == "connections" and isinstance(value, dict):
                found |= {str(k) for k in value}
            found |= _roles_named(value)
    elif isinstance(content, list):
        for value in content:
            found |= _roles_named(value)
    return found


class Reading(BaseModel):
    """One simulated reading: what a method answers, and how far it spreads."""

    model_config = ConfigDict(frozen=True)

    method: str
    value: str
    spread: str
    editable: bool


def readings(role: dict[str, Any]) -> list[Reading]:
    found = []
    for method, answer in as_map(role.get("mock_config")).items():
        noisy = isinstance(answer, dict) and "nominal" in answer
        value = answer["nominal"] if noisy else answer
        found.append(
            Reading(
                method=str(method),
                value=plain(value),
                spread=plain(answer.get("sigma")) if noisy else "",
                editable=noisy or not isinstance(answer, dict | list),
            )
        )
    return found


def _answer(text: str) -> Any:
    """A typed answer: a number when it reads as one, else the text."""
    try:
        return number(text)
    except Refused:
        if "," in text:
            raise
        return text


class Editor(FileEditor):
    """One station file, to change."""

    def __init__(self, station: Station) -> None:
        super().__init__(station.ws, "station", station.id)
        self.station = station

    def change_entry(self, label: str, mapping: str, name: str, change: Any) -> None:
        # a new role is written as `{}`: replace it whole, so what it gets is not on one line
        stated = as_map(self.own.get(mapping))
        if stated.get(name) != {}:
            super().change_entry(label, mapping, name, change)
            return
        entry: dict[str, Any] = {}
        change(entry)
        if all(other in ({}, None) for other in stated.values()):
            # removed first: a value set over `{}` keeps its one-line style
            edits = [self._remove((mapping,)), self._set((mapping,), {**stated, name: entry})]
            self.commit(label, edits)
        else:
            self.commit(label, [self._set((mapping, name), entry)])

    def entries(self, mapping: str) -> dict[str, Any]:
        found = as_map(self.station.all.get(mapping))
        return {str(k): v for k, v in found.items() if v is not None}

    def setting(self, key: str, value: str) -> None:
        label = f"{'Computer name' if key == 'hostname' else key.capitalize()} changed"
        if value.strip():
            self.commit(label, [self._set((key,), value.strip())])
        elif key in self.own:
            self.commit(label, [self._remove((key,))])

    def build_on(self, base: str) -> None:
        if base:
            self.commit(f"Builds on {base} now", [self._set(("base",), base)])
        elif "base" in self.own:
            self.commit("Builds on nothing now", [self._remove(("base",))])

    def restore(self, role: str) -> None:
        self.commit(f"{role} is back", [self._remove(("instruments", role))])

    def back_to_base(self, role: str) -> None:
        base = self.own.get("base")
        self.commit(f"{role} is as in {base} again", [self._remove(("instruments", role))])

    def role(self, role: str, key: str, value: Any) -> None:
        words = {"resource_name": "address", "serial_number": "serial number", "mock": "use"}

        def change(entry: dict[str, Any]) -> None:
            if value is None or value == "":
                entry.pop(key, None)
            else:
                entry[key] = value

        self.change_entry(f"{role}: {words.get(key, key)} changed", "instruments", role, change)

    def simulate(self, role: str, on: bool) -> None:
        def change(entry: dict[str, Any]) -> None:
            if on:
                entry["mock"] = True
            else:
                entry.pop("mock", None)

        said = f"{role} is always simulated" if on else f"{role} is used for real"
        self.change_entry(said, "instruments", role, change)

    def definition(self, role: str, definition: str, type_: str) -> None:
        """Name the role's definition; with none, keep the type it gave."""

        def change(entry: dict[str, Any]) -> None:
            if definition:
                entry["definition"] = definition
                entry.pop("type", None)
            else:
                entry.pop("definition", None)
                if type_:
                    entry["type"] = type_

        self.change_entry(f"{role}: instrument changed", "instruments", role, change)

    # -- simulated readings ----------------------------------------------------

    def _readings(self, role: str, label: str, change: Any) -> None:
        def to(entry: dict[str, Any]) -> None:
            config = copy.deepcopy(as_map(entry.get("mock_config")))
            change(config)
            if config:
                entry["mock_config"] = config
            else:
                entry.pop("mock_config", None)

        self.change_entry(label, "instruments", role, to)

    def reading(self, role: str, method: str, value: str, spread: str) -> None:
        answer = _answer(value)
        if answer is None:
            raise Refused(f"{method} needs a value.")
        sigma = number(spread)
        if sigma and not isinstance(answer, int | float):
            raise Refused(f"{method} answers text, which has no spread.")

        def change(config: dict[str, Any]) -> None:
            config[method] = {"nominal": answer, "sigma": sigma} if sigma else answer

        self._readings(role, f"{role}: {method} changed", change)

    def add_reading(self, role: str) -> None:
        stated = as_map(self.entry("instruments", role).get("mock_config"))
        name, count = "measure", 1
        while name in stated:
            count += 1
            name = f"measure_{count}"
        self._readings(role, "Added a reading", lambda c: c.update({name: 0}))

    def rename_reading(self, role: str, method: str, text: str) -> None:
        new = text.strip()
        if not new:
            raise Refused("A reading needs the name of a method.")
        stated = as_map(self.entry("instruments", role).get("mock_config"))
        if new == method:
            return
        if new in stated:
            raise Refused(f"{new} is already there.")
        own = as_map(as_map(self.own.get("instruments")).get(role))
        label = f"{role}: {method} is {new} now"
        if method in as_map(own.get("mock_config")):
            path = ("instruments", role, "mock_config", method)
            self.commit(label, [RenameKey(kind="station", id=self.id, path=path, name=new)])
        else:
            self._readings(role, label, lambda c: c.update({new: c.pop(method)}))

    def delete_reading(self, role: str, method: str) -> None:
        self._readings(role, f"Removed {method}", lambda c: c.pop(method, None))

    # -- roles -----------------------------------------------------------------

    def add_role(self) -> str:
        taken = set(self.station.roles) | set(as_map(self.own.get("instruments")))
        name, count = "new_role", 1
        while name in taken:
            count += 1
            name = f"new_role_{count}"
        edit = (
            self._set(("instruments", name), {})
            if isinstance(self.own.get("instruments"), dict)
            else self._set(("instruments",), {name: {}})
        )
        self.commit("Added an instrument. Pick which one", [edit])
        return name

    def delete_role(self, role: str, users: list[str]) -> None:
        if users:
            raise Refused(f"{role} is used by {some(users)}. Take it out there first.")
        if role in self.station.base_roles:
            edit = (
                self._set(("instruments", role), None)
                if isinstance(self.own.get("instruments"), dict)
                else self._set(("instruments",), {role: None})
            )
        else:
            edit = self._remove(("instruments", role))
        self.commit(f"Deleted {role}", [edit])

    def rename_role(self, role: str, text: str, users: list[str]) -> str:
        new = re.sub(r"[^A-Za-z0-9_]+", "_", text.strip()).strip("_")
        if not new:
            raise Refused("An instrument needs a name.")
        if new[0].isdigit():
            new = f"_{new}"  # a test asks for a role by name
        if new == role:
            return role
        if new in self.station.roles or new in as_map(self.own.get("instruments")):
            raise Refused(f"{new} is taken.")
        if role in self.station.base_roles:
            raise Refused(f"{role} comes from {self.own['base']}. Rename it there.")
        if users:
            raise Refused(
                f"{role} is used by {some(users)}. Renaming it here would cut them loose."
            )
        path = ("instruments", role)
        self.commit(
            f"Renamed {role} to {new}",
            [RenameKey(kind="station", id=self.id, path=path, name=new)],
        )
        return new
