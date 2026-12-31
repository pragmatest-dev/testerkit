"""Choosing the physical copy of a station or a fixture: one set of rules for every caller.

A run (``pytest``), ``testerkit.connect()``, ``station check`` and ``fixture check`` all choose
the same way, so what a check proves is what a run will do. No function reads a pytest config.

Station order (Y64, ruling 3, decisions 19a/19b): ``--station-serial-number``, then a station asset
naming this machine's hostname, then a station file's ``hostname:``, then
``default_station``, then the only selectable definition. An ambiguous match is an error.
"""

from __future__ import annotations

import socket
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from testerkit.config_errors import ConfigError
from testerkit.execution._state import get_active_profile
from testerkit.execution.profiles import load_project_defaults
from testerkit.models.asset import Asset, FixtureAsset, StationAsset, asset_definition
from testerkit.models.station import StationDefinition
from testerkit.store import (
    find_asset_in,
    find_definition_file,
    fixture_base_chain,
    get_station_paths,
    kind_yaml_files,
    list_assets,
    load_station,
    overlay_station_asset,
    same_hostname,
    same_serial,
    station_address_error,
    station_base_chain,
    station_templates,
)


@dataclass(frozen=True)
class StationCopy:
    """The physical station copy a run uses: its asset record, or just a serial. Both
    ``None`` when the run names no copy."""

    asset: StationAsset | None = None
    serial_number: str | None = None


@dataclass(frozen=True)
class FixtureCopy:
    """The physical fixture copy a run uses: its asset record, or just a serial given for a
    copy with no record yet. Both ``None`` when the run names no copy."""

    asset: FixtureAsset | None = None
    serial_number: str | None = None


# Which rule chose the station (Y96 order), for callers that act on it; ``reason`` is the text.
StationChoiceRule = Literal[
    "station_serial", "station", "hostname", "default_station", "only_station"
]


_REASON_BY_RULE: dict[StationChoiceRule, str] = {
    "station": "--station-definition",
    "station_serial": "--station-serial-number",
    "default_station": "default_station",
    "only_station": "the only station definition",
}


@dataclass(frozen=True)
class StationChoice:
    """The station definition file, the rule that chose it, and the copy."""

    path: Path
    copy: StationCopy
    rule: StationChoiceRule
    # The hostname a ``"hostname"`` choice matched.
    host: str | None = None

    @property
    def reason(self) -> str:
        """Why the station was chosen, as the session line prints it."""
        if self.rule == "hostname":
            asset = f", asset {self.copy.asset.id}" if self.copy.asset else ""
            host = f" {self.host}" if self.host else ""
            return f"hostname{host}{asset}"
        return _REASON_BY_RULE[self.rule]


def no_such_station(selector: str, value: str, files: Sequence[Path]) -> ConfigError:
    found = ", ".join(path.stem for path in files)
    return ConfigError(
        field=selector,
        problem=(
            f"{selector} {value!r} matches no station definition "
            f"({'found: ' + found if found else 'no station files found'})"
        ),
        fix=f"name an existing station definition, or add stations/{value}.yaml",
    )


def no_such_fixture(selector: str, value: str, files: Sequence[Path]) -> ConfigError:
    found = ", ".join(path.stem for path in files)
    return ConfigError(
        field=selector,
        problem=(
            f"{selector} {value!r} matches no fixture definition "
            f"({'found: ' + found if found else 'no fixture files found'})"
        ),
        fix=f"name an existing fixture definition, or add fixtures/{value}.yaml",
    )


def _stations(assets: Sequence[Asset]) -> list[StationAsset]:
    return [asset for asset in assets if isinstance(asset, StationAsset)]


def _refuse_template(
    path: Path, flag: str, value: str, files: Sequence[Path], assets: Sequence[Asset]
) -> None:
    if path.resolve() in {t.resolve() for t in station_templates(files, assets=assets)}:
        raise ConfigError(
            field=flag,
            problem=(
                f"{flag} {value!r} is a station template: it has no hostname, location, "
                "resource_name or serial_number of its own, and other stations build on it"
            ),
            fix=f"name a station built on it (a file with `base: {path.stem}`)",
        )


def _by_serial(
    files: Sequence[Path],
    resolve: Callable[[str], Path | None],
    assets: Sequence[Asset],
    name: str | None,
    serial: str,
) -> StationChoice:
    """``--station-serial-number``: the copy with that serial, and the definition it belongs to."""
    same = [a for a in _stations(assets) if same_serial(a.serial_number, serial)]
    if name:
        path = resolve(name)
        if path is None:
            raise no_such_station("--station-definition", name, files)
        _refuse_template(path, "--station-definition", name, files, assets)
        found = find_asset_in(same, "station", station_base_chain(path), serial)
        if isinstance(found, StationAsset):
            return StationChoice(path, StationCopy(found, found.serial_number), rule="station")
        if same:
            elsewhere = ", ".join(f"{a.id} (station {a.station})" for a in same)
            raise ConfigError(
                field="--station-serial-number",
                problem=f"serial {serial!r} belongs to {elsewhere}, not to station {path.stem!r}",
                fix="name the station the copy belongs to",
            )
        raise ConfigError(
            field="--station-serial-number",
            problem=f"no station asset has serial {serial!r}",
            fix="add assets/<name>.yaml with `station:` and that `serial_number:`",
        )
    if len(same) > 1:
        raise ConfigError(
            field="--station-serial-number",
            problem=f"serial {serial!r} is on more than one station asset: "
            + ", ".join(f"{a.id} (station {a.station})" for a in same),
            fix="also pass --station-definition <id>",
        )
    if not same:
        raise ConfigError(
            field="--station-serial-number",
            problem=f"no station asset has serial {serial!r}",
            fix="add assets/<name>.yaml with `station:` and that `serial_number:`",
        )
    asset = same[0]
    path = resolve(asset.station)
    if path is None:
        raise ConfigError(
            field="station",
            problem=f"station asset {asset.id!r} is for station {asset.station!r}, "
            "which has no definition file",
            fix=f"add stations/{asset.station}.yaml or correct the asset's `station:`",
        )
    return StationChoice(path, StationCopy(asset, asset.serial_number), rule="station_serial")


def _hostname_assets(assets: Sequence[Asset], host: str) -> list[StationAsset]:
    return [a for a in _stations(assets) if a.hostname and same_hostname(a.hostname, host)]


def _hostname_files(files: Sequence[Path], host: str) -> list[Path]:
    """The station files whose ``hostname:`` (own or inherited with ``base:``) names *host*.

    A definition that another match builds on is passed over: a ``hostname:`` on a base
    selects the child that inherits it.
    """
    matches: dict[str, tuple[Path, list[str]]] = {}
    for path in files:
        station = load_station(path)
        if station.hostname and same_hostname(station.hostname, host):
            matches[station.id] = (path, station_base_chain(path))
    built_on = {name for _, chain in matches.values() for name in chain[1:]}
    return [path for name, (path, _) in matches.items() if name not in built_on]


def _by_hostname(
    files: Sequence[Path],
    resolve: Callable[[str], Path | None],
    assets: Sequence[Asset],
    host: str,
) -> StationChoice | None:
    """A station asset naming this machine, else a station file naming it; two that disagree
    are an error."""
    named = _hostname_assets(assets, host)
    by_file = _hostname_files(files, host)
    if len(named) > 1:
        raise ConfigError(
            field="hostname",
            problem=f"hostname {host!r} is named by more than one station asset: "
            + ", ".join(a.id for a in named),
            fix="one machine is one station copy; remove the hostname from all but one",
        )
    if len(by_file) > 1:
        raise ConfigError(
            field="hostname",
            problem=f"hostname {host!r} is named by more than one station file: "
            + ", ".join(path.stem for path in by_file),
            fix="one machine is one station; remove the hostname from all but one, "
            "or pass --station-definition <id>",
        )
    if named:
        asset = named[0]
        path = resolve(asset.station)
        if path is None:
            raise ConfigError(
                field="station",
                problem=f"station asset {asset.id!r} is for station {asset.station!r}, "
                "which has no definition file",
                fix=f"add stations/{asset.station}.yaml or correct the asset's `station:`",
            )
        chain = station_base_chain(path)
        if by_file and by_file[0].stem not in chain:
            raise ConfigError(
                field="hostname",
                problem=f"hostname {host!r} is named by station asset {asset.id!r} "
                f"(station {asset.station!r}) and by station file {by_file[0].name!r}, "
                "which are different stations",
                fix="one machine is one station; remove the hostname from one of them",
            )
        return StationChoice(
            path, StationCopy(asset, asset.serial_number), rule="hostname", host=host
        )
    if by_file:
        return StationChoice(by_file[0], StationCopy(), rule="hostname", host=host)
    return None


def choose_station(
    files: Sequence[Path],
    resolve: Callable[[str], Path | None],
    *,
    name: str | None = None,
    serial: str | None = None,
    assets: Sequence[Asset] | None = None,
    host: str | None = None,
    project_root: Path | None = None,
) -> StationChoice | None:
    """The station definition file, why, and the copy; ``None`` when there are no stations.

    *files* are every station definition file; *resolve* turns an id or path into a file (or
    ``None``). *name* is ``--station-definition`` (or ``station check NAME``), *serial* is
    ``--station-serial-number``. A *name* naming no file, a template, an unknown serial or any
    ambiguity is a :class:`ConfigError`: an explicit choice never falls back.

    Order: *serial*; *name* (an asset naming this machine and the station still lays its
    facts over it); a station asset naming this machine; a station file's ``hostname:``;
    ``default_station``; the only selectable definition.
    """
    host = host or socket.gethostname()
    if assets is None:
        assets = list_assets(project_root=project_root)
    if serial:
        return _by_serial(files, resolve, assets, name, serial.strip())
    if name:
        path = resolve(name)
        if path is None:
            raise no_such_station("--station-definition", name, files)
        _refuse_template(path, "--station-definition", name, files, assets)
        chain = station_base_chain(path)
        here = [a for a in _hostname_assets(assets, host) if a.station in chain]
        copy = StationCopy(here[0], here[0].serial_number) if here else StationCopy()
        return StationChoice(path, copy, rule="station")
    hit = _by_hostname(files, resolve, assets, host)
    if hit is not None:
        return hit
    project = load_project_defaults(project_root)
    if project.default_station:
        path = resolve(project.default_station)
        if path is None:
            raise no_such_station("default_station", project.default_station, files)
        _refuse_template(path, "default_station", project.default_station, files, assets)
        return StationChoice(path, StationCopy(), rule="default_station")
    templates = station_templates(files, assets=assets)
    selectable = [path for path in files if path not in templates]
    if len(selectable) == 1:
        return StationChoice(selectable[0], StationCopy(), rule="only_station")
    if selectable:
        listed = ", ".join(path.stem for path in selectable)
        profile = get_active_profile()
        listing = (
            f"; the profile's `stations:` lists {profile.stations}"
            if profile is not None and profile.stations is not None
            else ""
        )
        raise ConfigError(
            field="station",
            problem=(
                f"{len(selectable)} station definitions found ({listed}) and nothing "
                f"selects one{listing}"
            ),
            fix="pass --station-definition <id>, or set default_station in testerkit.yaml",
        )
    return None


def choose_project_station(name: str | None = None, serial: str | None = None) -> StationChoice:
    """:func:`choose_station` among the current folder's station files, outside a run.

    No station to choose is a :class:`ConfigError`.
    """
    files = [file for folder in get_station_paths() for file in kind_yaml_files(folder)]

    def resolve(value: str) -> Path | None:
        for folder in get_station_paths():
            hit = find_definition_file(folder, value)
            if hit is not None:
                return hit
        return None

    choice = choose_station(files, resolve, name=name, serial=serial)
    if choice is None:
        raise ConfigError(
            field="station",
            problem="no station definition found",
            fix="add stations/<name>.yaml, or run `testerkit station setup`",
        )
    return choice


def station_on_copy(
    path: Path, asset: StationAsset | None, *, project_root: Path | None = None
) -> StationDefinition:
    """The station of *path* as it is used on the copy *asset*, ready to connect.

    *project_root* is the project that holds the asset's file, by default the current folder.

    A :class:`ConfigError` when the asset leaves out an address (Y323).
    """
    station = load_station(path)
    if asset is None:
        return station
    station = overlay_station_asset(station, asset)
    if error := station_address_error(asset, station_file=path, project_root=project_root):
        raise error
    return station


def choose_fixture_copy(
    fixture_file: Path, serial: str | None, *, assets: Sequence[Asset] | None = None
) -> FixtureCopy:
    """The fixture copy named by *serial* for the chosen fixture definition.

    The serial must belong to an asset of that definition or of one it builds on; an asset
    of another definition is an error naming both. A serial no asset has is a new copy,
    recorded as given. No serial, no copy.
    """
    serial = (serial or "").strip()
    if not serial:
        return FixtureCopy()
    if assets is None:
        assets = list_assets()
    found = find_asset_in(assets, "fixture", fixture_base_chain(fixture_file), serial)
    if isinstance(found, FixtureAsset):
        return FixtureCopy(found, found.serial_number)
    elsewhere = [
        a for a in assets if isinstance(a, FixtureAsset) and same_serial(a.serial_number, serial)
    ]
    if elsewhere:
        listed = ", ".join(f"{a.id} (fixture {asset_definition(a)})" for a in elsewhere)
        raise ConfigError(
            field="--fixture-serial-number",
            problem=f"serial {serial!r} belongs to {listed}, not to fixture {fixture_file.stem!r}",
            fix="pass the fixture the copy belongs to, or give a serial of a new copy",
        )
    return FixtureCopy(None, serial)
