"""What the project's files say about each other, read with the store's loaders over the
unsaved changes. No UI code here."""

from __future__ import annotations

from typing import TypeVar

from testerkit import store
from testerkit.config_errors import ConfigError
from testerkit.editing import Workspace
from testerkit.models.config_problem import DefinitionScan
from testerkit.models.project import ProjectConfig
from testerkit.models.test_config import FixtureConnection

_T = TypeVar("_T")


class References:
    """The project's loaded definitions, and which of them use which."""

    def __init__(self, workspace: Workspace) -> None:
        self.root = workspace.root
        self.unreadable: list[str] = []
        """The files that do not load, so what they use cannot be told."""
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
                file = str(problem.file or problem.id)
                self.unreadable.append(file.removeprefix(f"{self.root}/"))
        return scan.items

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
