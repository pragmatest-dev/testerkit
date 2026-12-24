"""What ``station check`` and ``fixture check`` share: pick the copy, connect each role."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from testerkit.config_errors import ConfigError
from testerkit.copies import FixtureCopy, StationChoice, choose_fixture_copy, choose_station
from testerkit.instruments.lifecycle import (
    IdentityMismatch,
    IdentityUnanswered,
    project_drivers,
)
from testerkit.instruments.loader import (
    check_identical_models_are_pinned,
    resolve_station_instruments,
)
from testerkit.instruments.pool import InstrumentPool
from testerkit.models.names_and_units import find_project_root
from testerkit.models.station import StationDefinition
from testerkit.models.test_config import FixtureDefinition
from testerkit.store import (
    find_definition_file,
    get_fixture,
    get_fixture_paths,
    get_station_paths,
    kind_yaml_files,
    load_station,
    overlay_station_asset,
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
    model it must report (an active fixture's own driver). Two roles of one model
    with nothing to tell them apart are a :class:`ConfigError`, as at run start.
    """
    check_identical_models_are_pinned(station, mock_all)
    records = resolve_station_instruments(station)
    for role, model in (declared_models or {}).items():
        if role in records:
            records[role].declared_model = model
    pool = InstrumentPool(
        session_id=None,
        event_log=None,
        channel_store=None,
        mock_all=mock_all,
        station_definition=station.id,
        require_identity_answer=True,  # a check that cannot ask who answers has not passed
    )
    results: list[RoleCheck] = []
    root = find_project_root(Path.cwd()) or Path.cwd()
    with project_drivers(root):
        try:
            for role, record in records.items():
                config = station.instruments[role]
                record.mocked = mock_all or config.mock
                try:
                    pool.connect(role, record, config)
                except IdentityUnanswered as exc:
                    results.append(RoleCheck(role, False, f"not reachable: {exc}"))
                    continue
                except IdentityMismatch as exc:
                    results.append(RoleCheck(role, False, f"identity mismatch: {exc}"))
                    continue
                except Exception as exc:  # a driver raises its library's own errors (VISA)
                    results.append(RoleCheck(role, False, f"not reachable: {exc}"))
                    continue
                if record.mocked:
                    results.append(RoleCheck(role, True, "mocked: no hardware checked"))
                    continue
                due = record.cal_due_iso()
                if due:
                    days = (date.fromisoformat(due) - datetime.now(UTC).date()).days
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


def select_station(name: str | None, serial: str | None) -> tuple[StationDefinition, StationChoice]:
    """The station to check, with its copy's facts laid over it, and how it was chosen.

    The same rules as a run (:func:`testerkit.copies.choose_station`): *serial*, then *name*,
    then a station asset naming this machine, a station file's ``hostname:``,
    ``default_station`` and the only selectable definition.
    """
    files = [file for folder in get_station_paths() for file in kind_yaml_files(folder)]

    def resolve(value: str):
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
    station = load_station(choice.path)
    if choice.copy.asset is not None:
        station = overlay_station_asset(station, choice.copy.asset)
    return station, choice


def select_fixture(name: str, serial: str | None) -> tuple[FixtureDefinition, FixtureCopy]:
    """The fixture definition and the copy *serial* names.

    The same rules as a run (:func:`testerkit.copies.choose_fixture_copy`): a serial of
    another fixture's asset is an error; one no asset has is a new copy.
    """
    fixture = get_fixture(name)
    path = next(
        (hit for folder in get_fixture_paths() if (hit := find_definition_file(folder, name))),
        None,
    )
    if fixture is None or path is None:
        raise ConfigError(
            field="fixture", problem=f"no fixture definition {name!r}", fix="check `fixture list`"
        )
    return fixture, choose_fixture_copy(path, serial)
