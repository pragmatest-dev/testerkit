"""What the asset editor shows and what each of its actions changes. No UI code here.

Other files are read with the store's loaders, unsaved changes included.
"""

from __future__ import annotations

from calendar import monthrange
from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict

from testerkit import store
from testerkit.config_errors import ConfigError
from testerkit.editing import Edit, RenameKey, Workspace
from testerkit.execution.phase_policy import requirements_for
from testerkit.models.asset import FixtureAsset, InstrumentAsset, StationAsset, kind_of_asset
from testerkit.models.project import ProjectConfig
from testerkit.ui.editor.changes import FileEditor
from testerkit.ui.editor.values import as_map

KINDS = {"instrument": "Instrument", "fixture": "Fixture", "station": "Station"}
_MODELS = {"instrument": InstrumentAsset, "fixture": FixtureAsset, "station": StationAsset}
FIELD_NAMES = {
    "instrument": "what it is",
    "fixture": "what it is",
    "station": "what it is",
    "serial_number": "serial number",
    "location": "where it is",
    "hostname": "computer name",
    "uut_resource_name": "unit address",
    "cal_last": "last calibration",
    "cal_due": "calibration due",
    "cal_lab": "lab",
    "cal_certificate": "certificate",
}
_CALIBRATION = ("cal_last", "cal_due", "cal_lab", "cal_certificate")


def kind_of(content: dict[str, Any]) -> str:
    return next((kind for kind in KINDS if kind in content), "instrument")


def as_date(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def add_months(day: date, months: int) -> date:
    """``months`` later, at the month's last day when it is shorter."""
    year, month = divmod(day.month - 1 + months, 12)
    year += day.year
    return date(year, month + 1, min(day.day, monthrange(year, month + 1)[1]))


def calibration(due: date | None, today: date) -> tuple[str, str]:
    """The tone ("", "warn" or "fail") and the words for a calibration due on ``due``."""
    if due is None:
        return "", "no calibration date"
    days = (due - today).days
    if days < 0:
        return "fail", f"{-days} day{'' if days == -1 else 's'} overdue"
    if days < 100:
        return "warn" if days < 30 else "", f"{days} day{'' if days == 1 else 's'} left"
    return "", f"{round(days / 30.4)} months left"


class AssetRow(BaseModel):
    """One physical item, as the list shows it."""

    model_config = ConfigDict(frozen=True)

    id: str
    kind: str
    serial: str
    what: str
    where: str
    last: date | None
    due: date | None

    def on(self, tab: str, today: date) -> bool:
        """Whether the row is listed on this tab."""
        if tab == "due":
            return self.due is not None and (self.due - today).days < 30
        return tab == "all" or tab == self.kind


class Project:
    """The files an asset refers to and the ones that refer to it, read once."""

    def __init__(self, workspace: Workspace) -> None:
        root = workspace.root
        with workspace.reading():
            instruments = store.scan_catalog_entries(project_root=root).items
            self.stations = {s.id: s for s in store.scan_stations(project_root=root).items}
            self.fixtures = {f.id: f for f in store.scan_fixtures(project_root=root).items}
            self.assets = store.scan_assets(project_root=root, skip_broken_definitions=True).items
            self.chains: dict[str, list[str]] = {}
            for definition in {i.id for i in instruments if i.id}:
                try:
                    self.chains[definition] = store.instrument_definition_chain(
                        definition, project_root=root
                    )
                except ConfigError:
                    self.chains[definition] = [definition]
            try:
                project = store.load_project_config(root)
            except ConfigError:
                project = ProjectConfig(name="testerkit")
            in_force = requirements_for("production", project, root / "testerkit.yaml")
        self.stops_production = any(r.name == "instruments_in_calibration" for r in in_force)
        self.definitions: dict[str, dict[str, str]] = {
            "instrument": {i.id: i.model or i.name or i.id for i in instruments if i.id},
            "fixture": {i: f.name or i for i, f in self.fixtures.items()},
            "station": {i: s.name or i for i, s in self.stations.items()},
        }

    def row(self, id: str, content: dict[str, Any]) -> AssetRow:
        kind = kind_of(content)
        definition = str(content.get(kind) or "")
        return AssetRow(
            id=id,
            kind=kind,
            serial=str(content.get("serial_number") or ""),
            what=self.definitions[kind].get(definition, definition) or "?",
            where=str(content.get("location") or ""),
            last=as_date(content.get("cal_last")),
            due=as_date(content.get("cal_due")),
        )

    def used_by(self, content: dict[str, Any]) -> list[str]:
        """The places that name this instrument's serial number, as ``file › role``."""
        serial = str(content.get("serial_number") or "")
        definition = str(content.get("instrument") or "")
        if kind_of(content) != "instrument" or not serial:
            return []
        found = []

        def is_this(role_serial: str | None, role_definition: str | None) -> bool:
            chain = self.chains.get(role_definition or "", [])
            return (
                bool(role_serial)
                and store.same_serial(role_serial or "", serial)
                and (definition in chain)
            )

        for places in (self.stations, self.fixtures):
            for name, place in places.items():
                for role, config in place.instruments.items():
                    if is_this(config.serial_number, config.definition):
                        found.append(f"{name} › {role}")
        for asset in self.assets:
            if isinstance(asset, InstrumentAsset):
                continue
            of = self.stations if kind_of_asset(asset) == "station" else self.fixtures
            owner = asset.station if isinstance(asset, StationAsset) else asset.fixture
            roles = of[owner].instruments if owner in of else {}
            for role, config in asset.instruments.items():
                named = roles[role].definition if role in roles else None
                if is_this(config.serial_number, named):
                    found.append(f"{asset.id} › {role}")
        return found


class Editor(FileEditor):
    """One asset file, to change."""

    def __init__(self, workspace: Workspace, id: str) -> None:
        super().__init__(workspace, "asset", id)

    def value(self, key: str, value: str | date | None) -> None:
        """Set one field; empty removes it. The kind's own field stays, empty."""
        label = f"{self.id}: {FIELD_NAMES[key]} changed"
        if value not in (None, "") or key in KINDS:
            self.commit(label, [self._set((key,), value or "")])
        elif key in self.own:
            self.commit(label, [self._remove((key,))])

    def due_after(self, months: int) -> None:
        last = as_date(self.own.get("cal_last"))
        if last is not None:
            self.value("cal_due", add_months(last, months))

    def change_kind(self, kind: str, definition: str) -> None:
        """Make it a copy of another kind of definition; what that kind has no place for goes."""
        own = self.own
        old = kind_of(own)
        edits: list[Edit] = []
        if old in own:
            edits.append(RenameKey(kind="asset", id=self.id, path=(old,), name=kind))
        edits.append(self._set((kind,), definition))
        gone = [k for k in own if k != old and k not in _MODELS[kind].model_fields]
        edits += [self._remove((key,)) for key in gone]
        label = f"{self.id} is {'an' if kind == 'instrument' else 'a'} {kind} now"
        lost = []
        if any(key in gone for key in _CALIBRATION):
            lost.append("a station has no calibration of its own, so its dates were removed")
        if "hostname" in gone:
            lost.append("its computer name was removed")
        if "uut_resource_name" in gone:
            lost.append("its unit address was removed")
        lost += [f"{k} was removed" for k in ("sites", "resource_name", "instruments") if k in gone]
        self.commit(". ".join([label, *(_capital(text) for text in lost)]), edits)

    def delete(self) -> None:
        self.ws.delete("asset", self.id)
        self.said = f"Deleted {self.id}"


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def host_words(content: dict[str, Any]) -> str:
    """How a run takes a station or fixture copy."""
    content = as_map(content)
    if kind_of(content) == "fixture":
        return "A run takes this copy when it is started with --fixture-serial and this number."
    host = str(content.get("hostname") or "")
    on = f"A run on {host} takes this copy, and so does " if host else "A run takes this copy with "
    return f"{on}--station-serial and this number."
