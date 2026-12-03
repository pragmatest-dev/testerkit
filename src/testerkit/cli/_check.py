"""What ``station check`` and ``fixture check`` share: pick the copy, connect each role."""

from __future__ import annotations

import socket
from dataclasses import dataclass
from datetime import date

from testerkit.config_errors import ConfigError
from testerkit.execution.profiles import load_project_defaults
from testerkit.instruments.lifecycle import IdentityMismatch
from testerkit.instruments.loader import resolve_station_instruments
from testerkit.instruments.pool import InstrumentPool
from testerkit.models.asset import FixtureAsset, StationAsset
from testerkit.models.station import StationDefinition
from testerkit.models.test_config import FixtureDefinition
from testerkit.store import (
    get_fixture,
    get_station,
    get_station_paths,
    kind_yaml_files,
    list_assets,
    overlay_station_asset,
    station_templates,
)


@dataclass
class RoleCheck:
    """The outcome of connecting one role."""

    role: str
    ok: bool
    text: str


def check_roles(
    station: StationDefinition,
    *,
    mock_all: bool = False,
    declared_models: dict[str, str | None] | None = None,
) -> list[RoleCheck]:
    """Connect every role the way a run does and report each one.

    One role failing does not stop the others. Mocked roles are connected as mocks and
    report nothing about hardware. *declared_models* gives a role with no definition the
    model it must report (an active fixture's own driver).
    """
    records = resolve_station_instruments(station)
    for role, model in (declared_models or {}).items():
        if role in records:
            records[role].declared_model = model
    pool = InstrumentPool(
        session_id=None,
        event_log=None,
        channel_store=None,
        mock_all=mock_all,
        station_id=station.id,
    )
    results: list[RoleCheck] = []
    try:
        for role, record in records.items():
            config = station.instruments[role]
            record.mocked = mock_all or config.mock
            try:
                pool.connect(role, record, config)
            except IdentityMismatch as exc:
                results.append(RoleCheck(role, False, f"identity mismatch: {exc}"))
                continue
            except (ConfigError, ValueError, OSError, ImportError, RuntimeError) as exc:
                results.append(RoleCheck(role, False, f"not reachable: {exc}"))
                continue
            if record.mocked:
                results.append(RoleCheck(role, True, "mocked: no hardware checked"))
                continue
            due = record.cal_due_iso()
            if due:
                days = (date.fromisoformat(due) - date.today()).days
                cal = f"due {due} ({days} days)"
            else:
                cal = "no date"
            results.append(
                RoleCheck(
                    role,
                    True,
                    f"reachable; identity {record.identity_source()}; "
                    f"calibration {record.cal_source()}, {cal}",
                )
            )
    finally:
        pool.disconnect_all()
    return results


def _station_chain(station_id: str) -> list[str]:
    chain: list[str] = []
    current: str | None = station_id
    while current and current not in chain:
        chain.append(current)
        definition = get_station(current)
        current = definition.base if definition else None
    return chain


def select_station(name: str | None, serial: str | None) -> StationDefinition:
    """The station to check, with its copy's facts laid over it.

    Order: *name* / *serial*, then a station asset naming this machine's hostname, then
    ``default_station``, then the only selectable definition.
    """
    assets = [a for a in list_assets() if isinstance(a, StationAsset)]
    asset: StationAsset | None = None
    if serial:
        same = [
            a for a in assets if a.serial_number.strip().casefold() == serial.strip().casefold()
        ]
        if name:
            same = [a for a in same if a.station in _station_chain(name)]
        if not same:
            raise ConfigError(
                field="--station-serial",
                problem=f"no station asset has serial {serial!r}"
                + (f" for station {name!r}" if name else ""),
                fix="add assets/<name>.yaml with `station:` and that `serial_number:`",
            )
        asset = same[0]
        name = name or asset.station
    elif not name:
        host = socket.gethostname()
        asset = next((a for a in assets if a.hostname == host), None)
        name = asset.station if asset else None
    if not name:
        name = load_project_defaults().default_station
    if not name:
        paths = [file for folder in get_station_paths() for file in kind_yaml_files(folder)]
        templates = station_templates(paths)
        selectable = [p.stem for p in paths if p not in templates]
        if len(selectable) == 1:
            name = selectable[0]
        else:
            raise ConfigError(
                field="station",
                problem="no station is named and none can be chosen"
                + (f" (found: {', '.join(selectable)})" if selectable else ""),
                fix="pass a station id, or set default_station in testerkit.yaml",
            )
    station = get_station(name)
    if station is None:
        raise ConfigError(
            field="station", problem=f"no station definition {name!r}", fix="check `station list`"
        )
    return overlay_station_asset(station, asset) if asset is not None else station


def select_fixture(name: str, serial: str | None) -> tuple[FixtureDefinition, FixtureAsset | None]:
    """The fixture definition and, when *serial* names one, its copy's asset."""
    fixture = get_fixture(name)
    if fixture is None:
        raise ConfigError(
            field="fixture", problem=f"no fixture definition {name!r}", fix="check `fixture list`"
        )
    if not serial:
        return fixture, None
    chain: list[str] = []
    current: FixtureDefinition | None = fixture
    while current is not None and current.id not in chain:
        chain.append(current.id)
        current = get_fixture(current.base) if current.base else None
    for definition in chain:
        for asset in list_assets():
            if (
                isinstance(asset, FixtureAsset)
                and asset.fixture == definition
                and asset.serial_number.strip().casefold() == serial.strip().casefold()
            ):
                return fixture, asset
    return fixture, None
