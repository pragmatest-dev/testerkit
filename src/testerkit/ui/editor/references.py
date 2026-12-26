"""What the project's files say about each other, read with the store's loaders over the
unsaved changes. No UI code here."""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any, TypeVar

from testerkit import store
from testerkit.config_errors import ConfigError
from testerkit.editing import EditorProblem, Workspace
from testerkit.models.asset import InstrumentAsset
from testerkit.models.config_problem import DefinitionScan
from testerkit.models.project import ProjectConfig
from testerkit.models.test_config import FixtureConnection
from testerkit.schema_export import FileType
from testerkit.ui.editor.project import file_content, folder_contents
from testerkit.ui.editor.values import Refused, as_list, as_map
from testerkit.utils.ranges import expand_range

_T = TypeVar("_T")
# the files whose steps name station roles and their channels
_STEP_FOLDERS = ("sequences", "profiles", "tests")


class References:
    """The project's loaded definitions, and which of them use which."""

    def __init__(self, workspace: Workspace) -> None:
        self.root = workspace.root
        self.unreadable: list[str] = []
        """The files that do not load, so what they use cannot be told."""
        self.reasons: dict[str, str] = {}
        """Why each of them does not load."""
        root = self.root
        with workspace.reading():
            catalog = self._loaded(store.scan_catalog_entries(project_root=root))
            self.instruments = {i.id: i for i in catalog if i.id}
            self.stations = {s.id: s for s in self._loaded(store.scan_stations(project_root=root))}
            self.fixtures = {f.id: f for f in self._loaded(store.scan_fixtures(project_root=root))}
            self.assets = self._loaded(
                store.scan_assets(project_root=root, skip_broken_definitions=True)
            )
            self.parts = {p.id: p for p in self._loaded(store.scan_parts(project_root=root))}
            self.sequences = self._loaded(store.scan_sequences(project_root=root))
            self.profiles = self._loaded(store.scan_profiles(project_root=root))
            self.chains = {i: self._chain(i) for i in self.instruments}
            self.station_chains: dict[str, list[str]] = {}
            for id in self.stations:
                try:
                    path, _ = store.definition_path("station", id, root)
                    self.station_chains[id] = store.station_base_chain(path)
                except ConfigError:
                    self.station_chains[id] = [id]
            try:
                self.project = store.load_project_config(root)
            except ConfigError:
                self.project = ProjectConfig(name="testerkit")
                self.unreadable.append("testerkit.yaml")

    def _loaded(self, scan: DefinitionScan[_T]) -> list[_T]:
        ids = {getattr(item, "id", None) for item in scan.items}
        for problem in scan.problems:
            if problem.id not in ids:
                file = str(problem.file or problem.id).removeprefix(f"{self.root}/")
                self.unreadable.append(file)
                self.reasons[file] = problem.problem
        return scan.items

    def readable(self, what: str) -> None:
        """Refuse when a file does not load, so ``what`` (who uses something) cannot be told."""
        if self.unreadable:
            files = ", ".join(self.unreadable[:2])
            raise Refused(
                f"{files} does not load, so what {what} cannot be told. Correct it first."
            )

    def asset_for(self, definition: str | None, serial: str | None) -> InstrumentAsset | None:
        """The asset a run takes for a role of this definition and serial number."""
        if not definition or not serial:
            return None
        chain = self.chains.get(definition, [definition])
        found = store.find_asset_in(self.assets, "instrument", chain, serial)
        return found if isinstance(found, InstrumentAsset) else None

    def _chain(self, definition: str) -> list[str]:
        try:
            return store.instrument_definition_chain(definition, project_root=self.root)
        except ConfigError:
            return [definition]

    def is_a(self, definition: str | None, wanted: str) -> bool:
        """Whether ``definition`` is ``wanted`` or builds on it."""
        return bool(definition) and wanted in self.chains.get(definition or "", [definition])

    def wires(self, station: str, role: str) -> list[tuple[str, str, FixtureConnection]]:
        """Each fixture connection, of a fixture for this station, that goes through
        ``role``: its fixture, its name and itself."""
        chain = self.station_chains.get(station, [station])
        found = []
        for name, fixture in self.fixtures.items():
            if not store.fixture_fits_station(fixture, chain):
                continue
            seen: dict[tuple[str, str], FixtureConnection] = {}
            for site in range(len(fixture.sites) or 1):
                try:
                    connections = fixture.site_connections(site)
                except ConfigError:
                    continue
                for key, wire in connections.items():
                    if role == wire.instrument_role or (
                        wire.route is not None and role == wire.route.switch_role
                    ):
                        seen.setdefault((key, wire.model_dump_json()), wire)
            found += [(name, key, wire) for (key, _), wire in seen.items()]
        return found


def wire_key(field: str) -> str:
    """The fixture editor's key of the wire a problem's field names; else ``settings``."""
    found = re.search(r"connections?[ .]'?([\w-]+)", field)
    return f"w|{found[1]}" if found else "settings"


def step_files(workspace: Workspace) -> dict[str, dict[str, Any]]:
    """What each file whose steps name roles states, by its path below the project without
    the suffix: two files of one name in two folders are two."""
    paths = []
    for folder in _STEP_FOLDERS:
        directory = workspace.root / folder
        found = set(store.definition_files(directory, project_root=workspace.root))
        found |= {f.path for f in workspace.changed() if f.path.is_relative_to(directory)}
        paths += sorted(found)
    paths.append(workspace.root / "testerkit.yaml")
    files = {}
    for path in paths:
        content = file_content(workspace, path)
        if content is not None:
            name = path.relative_to(workspace.root)
            key = name.name if name.name == "testerkit.yaml" else name.with_suffix("").as_posix()
            files[key] = content
    return files


def roles_named(content: Any) -> set[str]:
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
            found |= roles_named(value)
    elif isinstance(content, list):
        for value in content:
            found |= roles_named(value)
    return found


def channels_named(content: Any, roles: set[str]) -> set[str]:
    """The channels that steps name for one of these roles, ranges written out."""
    found: set[str] = set()
    if isinstance(content, dict):
        for role, channels in as_map(content.get("connections")).items():
            if role in roles:
                for item in as_list(channels) or [channels]:
                    found.update(expand_range(item))
        for value in content.values():
            found |= channels_named(value, roles)
    elif isinstance(content, list):
        for value in content:
            found |= channels_named(value, roles)
    return found


def built_on(workspace: Workspace, id: str) -> list[str]:
    """The fixtures that build on this one, directly or through another."""
    contents = folder_contents(workspace, "fixtures")
    found = [id]
    for base in found:  # the list grows while it is walked
        found += [n for n, c in contents.items() if c.get("base") == base and n not in found]
    return found[1:]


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


def connections_named(content: Any) -> set[str]:
    """The connection names a file's ``connections:`` lists ask for."""
    found: set[str] = set()
    if isinstance(content, dict):
        for key, value in content.items():
            if key == "connections" and isinstance(value, list):
                found |= {str(v) for v in value}
            found |= connections_named(value)
    elif isinstance(content, list):
        for value in content:
            found |= connections_named(value)
    return found


def fixture_named_by(
    workspace: Workspace,
    id: str,
    assets: Sequence[object],
    files: dict[str, dict[str, Any]],
) -> list[str]:
    """The places that name a fixture file."""
    contents = folder_contents(workspace, "fixtures")
    found = [f"fixtures/{n}" for n, c in contents.items() if n != id and c.get("base") == id]
    found += [str(getattr(a, "id", "")) for a in assets if getattr(a, "fixture", None) == id]
    found += [
        name
        for name, content in files.items()
        if id in _values(content, ("fixture", "default_fixture"))
    ]
    return found


def site_users(workspace: Workspace, id: str, site: str, assets: Sequence[object]) -> list[str]:
    """The asset files that name a site: those of the fixture, and of each built on it that
    takes its sites over."""
    contents = folder_contents(workspace, "fixtures")
    takes = {id}
    for name in built_on(workspace, id):  # each after the one it builds on
        content = contents[name]
        if "sites" not in content and content.get("base") in takes:
            takes.add(name)
    return [
        str(getattr(a, "id", ""))
        for a in assets
        if getattr(a, "fixture", None) in takes and site in getattr(a, "sites", {})
    ]


def unclosed_routes(workspace: Workspace) -> list[EditorProblem]:
    """Each wire of a changed fixture that goes through a switch and closes no channel. The
    fixture loads with it, so only the editor holds the save."""
    saved = Workspace(workspace.root)
    found = []
    for file in workspace.changed():
        if file.kind != "fixture" or file.change == "deleted":
            continue
        before = _unclosed(saved.content("fixture", file.id)) if file.change == "changed" else set()
        content = workspace.content("fixture", file.id)
        for field, wire, site in sorted(_unclosed(content)):
            found.append(
                EditorProblem(
                    id=file.id,
                    file=file.path.relative_to(workspace.root).as_posix(),
                    field=field,
                    problem=f"{wire}{site} needs a switch channel",
                    fix=None,
                    existed_before=(field, wire, site) in before,
                )
            )
    return found


def _unclosed(content: dict[str, Any]) -> set[tuple[str, str, str]]:
    """The (field, wire, "at site") of each route with an empty channel list."""
    places = [("connections", "", content.get("connections"))]
    for index, site in enumerate(as_list(content.get("sites"))):
        name = as_map(site).get("name") or index
        wires = as_map(site).get("connections")
        places.append((f"sites[{index}].connections", f" at site {name}", wires))
    return {
        (f"{field}.{wire}.route.channels", str(wire), where)
        for field, where, wires in places
        for wire, entry in as_map(wires).items()
        if "route" in as_map(entry) and as_map(as_map(entry)["route"]).get("channels") == []
    }


def builds_on(id: str, contents: dict[str, dict[str, Any]]) -> list[str]:
    """The files of ``contents`` that ``id`` can build on without going in a circle."""

    def leads_back(other: str) -> bool:
        seen: set[str] = set()
        while other and other not in seen:
            if other == id:
                return True
            seen.add(other)
            other = str(contents.get(other, {}).get("base") or "")
        return False

    return [name for name in sorted(contents) if not leads_back(name)]


def _names(kind: str, content: dict[str, Any]) -> set[tuple[str, str]]:
    """The other files, as (kind, id), that a file of ``kind`` names."""
    found = {(kind, str(content.get("base") or ""))}
    for role in as_map(content.get("instruments")).values():
        found.add(("instrument", str(as_map(role).get("definition") or "")))
    if kind == "asset":
        found |= {(k, str(content.get(k) or "")) for k in ("instrument", "station", "fixture")}
    if kind == "fixture":
        found |= {("station", str(s)) for s in as_list(content.get("stations"))}
        found |= {("part", str(p)) for p in as_list(content.get("parts"))}
    return {(k, name) for k, name in found if name}


def unsaved_users(workspace: Workspace, kind: FileType, id: str) -> list[str]:
    """The other unsaved files that name this one because of their changes."""
    saved = Workspace(workspace.root)
    users = []
    for file in workspace.changed():
        if (file.kind, file.id) == (kind, id) or file.change == "deleted":
            continue
        now = _names(file.kind, workspace.content(file.kind, file.id))
        before = (
            _names(file.kind, saved.content(file.kind, file.id))
            if file.change == "changed"
            else set()
        )
        if (kind, id) in now - before:
            users.append(file.path.relative_to(workspace.root).as_posix())
    return users
