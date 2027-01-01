"""The instruments a run uses, connected and checked before step 1 (Y198)."""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Collection, Iterator, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from testerkit.config_errors import ConfigError, ConnectFailure, with_file
from testerkit.data.events import RouteOpened
from testerkit.execution._state import (
    get_channel_store,
    get_current_run_scope,
    get_current_site_index,
    get_current_site_name,
    get_registered_instrument_roles,
    set_instrument_records,
)
from testerkit.execution.connections import ConnectionResolutionError, marked_connections
from testerkit.execution.phase_policy import (
    enforce_calibration,
)
from testerkit.execution.site_runner import is_orchestrator_mode
from testerkit.instruments.lifecycle import IdentityMismatch
from testerkit.instruments.loader import resolve_station_instruments
from testerkit.instruments.locks import ResourceMeta
from testerkit.instruments.pool import InstrumentPool, served_roles
from testerkit.instruments.route_manager import recover_switch_orphans
from testerkit.instruments.switch import RouteConflictError
from testerkit.instruments.visa_library import explain_connect_error
from testerkit.models.instrument import CalibrationInfo, InstrumentRecord
from testerkit.models.station import StationDefinition
from testerkit.models.test_config import FixtureConnection, FixtureDefinition, SwitchRoute
from testerkit.pytest_plugin.helpers import (
    FIXTURE_DRIVER_KEY,
    RUN_POOL_KEY,
    RUN_RECORDS_KEY,
    RUN_SESSION_KEY,
    SESSION_ID_KEY,
    SESSION_SCOPE_KEY,
    STEP_ROLE_ARGS_KEY,
    STEP_ROLES_KEY,
    load_chosen_fixture,
    load_chosen_station,
    load_run_station,
    mocks_active,
    phase_rules,
    select_fixture,
    select_station,
)
from testerkit.pytest_plugin.markers import field_markers, mock_entries
from testerkit.pytest_plugin.pytest_internals import testerkit_fixtures, user_asks_for
from testerkit.pytest_plugin.sequence_cleanup import request_stop
from testerkit.store import declaring_file

logger = logging.getLogger(__name__)

# One connect at a time: a role is connected once even when two threads ask for it together.
_CONNECT_LOCK = threading.RLock()

_CONNECT_FIX = (
    "check the address, the cabling and that the instrument is on, or run with --mock-instruments"
)


def build_instrument_records(
    config: pytest.Config, station_config: StationDefinition | None, mock_instruments: bool
) -> dict[str, InstrumentRecord]:
    """Load and resolve the station's instrument records (identity and calibration not yet read).

    Returns:
        Dict mapping role name to InstrumentRecord
    """
    if not station_config:
        records: dict[str, InstrumentRecord] = {}
        set_instrument_records(records)
        return records

    # Resolve station instruments to records
    records = resolve_station_instruments(station_config)

    # An active fixture's own driver is a role named by the fixture id: it must report the
    # fixture definition's model.
    chosen_fixture = load_chosen_fixture(config)
    if chosen_fixture is not None and chosen_fixture.driver and chosen_fixture.id in records:
        records[chosen_fixture.id].declared_model = chosen_fixture.model

    # Set mocked flag early so InstrumentConnected events capture it
    inst_configs = station_config.instruments or {}
    for role, rec in records.items():
        inline = inst_configs.get(role)
        rec.mocked = inline.is_mocked(mock_instruments) if inline else mock_instruments
        if rec.mocked:
            rec.calibration = CalibrationInfo()  # a mocked role never looks up an asset

    set_instrument_records(records)

    return records


def take_fixture_driver(config: pytest.Config, role: str) -> Any:
    """The active fixture's driver the session connected at start, handed to the pool for
    the role named by the fixture id (the pool owns its disconnect from here); else None."""
    chosen = load_chosen_fixture(config)
    if chosen is None or chosen.id != role:
        return None
    driver = config.stash.get(FIXTURE_DRIVER_KEY, None)
    if driver is not None:
        del config.stash[FIXTURE_DRIVER_KEY]
    return driver  # the pool disconnects it when the connect fails (``InstrumentPool.connect``)


def fixturenames(item: pytest.Item) -> list[str]:
    """The fixture names in *item*'s closure (only function items have any)."""
    return list(getattr(item, "fixturenames", ()))


def item_roles(item: pytest.Item) -> set[str]:
    """The instrument roles *item* takes: the roles anywhere in its fixture closure.

    A role a sequence step re-points is filled by its target, not by itself; the station roles
    the step hands to the test as arguments are added.
    """
    repointed = set(item.stash.get(STEP_ROLES_KEY, {}))
    return ((set(fixturenames(item)) & get_registered_instrument_roles()) - repointed) | set(
        item.stash.get(STEP_ROLE_ARGS_KEY, [])
    )


# The fixtures that reach every connection of the site (their routes and instruments).
WIRING_FIXTURES = frozenset({"pins", "connections", "routes", "fixture_manager"})


def site_connection_sets(
    fixture: FixtureDefinition | None, site: int | None = None
) -> list[dict[str, FixtureConnection]]:
    """The connections of each site of *fixture*, one dict per site (one for a fixture without
    sites); empty without a fixture. With *site*, only that site's."""
    if fixture is None:
        return []
    if not fixture.sites:
        return [fixture.connections]
    if site is not None:
        return [fixture.site_connections(site)] if site < len(fixture.sites) else []
    return [fixture.site_connections(index) for index in range(len(fixture.sites))]


def item_connections(
    item: pytest.Item, fixture: FixtureDefinition | None, connections: dict[str, FixtureConnection]
) -> list[FixtureConnection]:
    """The connections *item* takes among a site's *connections*.

    All of them when it takes ``pins``, ``routes`` or ``fixture_manager``. A test that takes
    ``connections`` or ``context`` takes those of what its step lists: the ones a
    ``testerkit_connections`` marker names (a name the fixture does not have is reported by the
    resolver at the step), else the ones its characteristics lead to. ``connections`` with
    nothing listed, or a list that can't be read before the test, takes all of them (Y400);
    ``context`` then takes none. A connection looked up later is taken at first use.
    """
    wiring = testerkit_fixtures(item, WIRING_FIXTURES)
    marker = next(iter(field_markers(item, "testerkit_connections")), None)
    listed: list[FixtureConnection] = []
    if fixture is not None and (
        marker is not None or "connections" in wiring or user_asks_for(item, "context")
    ):
        flat = fixture.model_copy(update={"connections": connections, "sites": []})
        if marker is not None:
            try:
                listed = marked_connections(marker, flat)
            except ConnectionResolutionError:
                listed = []
        else:
            from testerkit.pytest_plugin.autouse import characteristic_connections  # cycle

            listed = characteristic_connections(item, flat)
    taken = {connection.name: connection for connection in listed}
    if wiring - {"connections"} or (wiring and not listed):
        taken = {**connections, **taken}
    return list(taken.values())


def mock_roles(item: pytest.Item) -> set[str]:
    """The roles *item*'s ``testerkit_mocks`` marks patch (the ``<role>`` of ``<role>.<attr>``)."""
    roles: set[str] = set()
    for mark in field_markers(item, "testerkit_mocks"):
        try:
            entries = mock_entries(mark)
        except ValueError:
            continue  # the mock fixture reports a malformed entry at the step
        roles |= {entry.target.partition(".")[0] for entry in entries}
    return roles


def run_roles(
    session: pytest.Session,
    station_roles: Collection[str],
    fixture: FixtureDefinition | None,
    site: int | None = None,
) -> set[str]:
    """Every role the selected tests take or their sequence steps name (Y198, Y218 (1)-(3), (42)).

    A test whose closure has ``instruments`` takes every station role; a step's connections add
    their instrument role and their route's switch role; a ``mocks:`` entry adds the role it
    patches (the ``<role>`` of ``<role>.<attr>``), which is the real driver or, under
    ``--mock-instruments``, its stand-in (Y218 (71)).

    The connections of the fixture's sites count: every site's for the multi-site orchestrator,
    only *site*'s for a site process (it connects what its own site uses, nothing of another's).
    """
    roles: set[str] = set()
    for item in session.items:
        roles |= item_roles(item)
        if testerkit_fixtures(item, ["instruments"]):
            roles |= set(station_roles)
        roles |= mock_roles(item)
        for mark in field_markers(item, "testerkit_connections"):
            roles |= set(mark.kwargs)
        for connections in site_connection_sets(fixture, site):
            for connection in item_connections(item, fixture, connections):
                roles.add(connection.instrument_role)
                if connection.route is not None:
                    roles.add(connection.route.switch_role)
    return roles


def role_file(config: pytest.Config, role: str) -> Path | None:
    """The file that declares *role*: the station file (or its base) or the fixture file."""
    station_choice = select_station(config)
    station = load_chosen_station(config)
    if station_choice is not None and station is not None and role in station.instruments:
        return declaring_file(station_choice[0], role, kind="station")
    fixture_choice = select_fixture(config)
    fixture = load_chosen_fixture(config)
    if fixture_choice is not None and fixture is not None and role in fixture.instruments:
        return declaring_file(fixture_choice[0], role, kind="fixture")
    return None


def _connect(
    config: pytest.Config, pool: InstrumentPool, role: str, record: InstrumentRecord
) -> Any:
    """Connect *role* through *pool*; a failure is an error naming the role, address and why."""
    station = load_run_station(config)
    inst_config = station.instruments.get(role) if station is not None else None
    try:
        return pool.connect(role, record, inst_config, driver=take_fixture_driver(config, role))
    except IdentityMismatch:
        raise
    except ConfigError as exc:
        file = role_file(config, role)
        raise (with_file(exc, file) if file is not None else exc) from exc
    except Exception as exc:
        reason, fix = explain_connect_error(exc, _CONNECT_FIX)
        raise ConfigError(
            file=role_file(config, role),
            field=f"instruments.{role}",
            problem=(
                f"instrument at {record.resource_name or 'no resource_name'} "
                f"could not connect: {reason}"
            ),
            fix=fix,
        ) from exc


def _connect_judged(config: pytest.Config, pool: InstrumentPool, role: str) -> Any:
    """Connect *role* for a lookup by name, under the calibration policy of an instrument a
    test takes as an argument.

    A role with a pinned serial number has its calibration record already, so it is judged
    before its driver opens. Any other is judged by the serial number the driver reports,
    before the test gets the driver, and disconnected when it fails.
    """
    records = config.stash[RUN_RECORDS_KEY]
    pinned = bool(records[role].serial_number)
    if pinned:
        _judge_calibration(config, records, [role])
    driver = _connect(config, pool, role, records[role])
    if not pinned:
        try:
            _judge_calibration(config, records, [role])
        except ConfigError:
            pool.disconnect(role)
            raise
    return driver


def connect_role(config: pytest.Config, role: str) -> Any:
    """Connect *role* if it is not yet (check its identity and calibration); return its driver.

    A mismatch or a failed connect on a lookup by name errors the step that asked and stops the
    run: later steps do not start and the run message names the role and the error (Y218 (4), (72)).
    """
    pool = config.stash[RUN_POOL_KEY]
    with _CONNECT_LOCK:
        if role in pool.active:
            return pool.active[role]
        records = config.stash[RUN_RECORDS_KEY]
        try:
            if records[role].mocked:
                refuse_mocked_role(config, role, role_file(config, role))
            driver = _connect_judged(config, pool, role)
            _recover_late_switch(config, pool, role)
            return driver
        except (IdentityMismatch, ConfigError) as exc:
            text = str(exc)
            session = config.stash.get(RUN_SESSION_KEY, None)
            if session is not None:
                request_stop(session, text)
            scope = get_current_run_scope()
            if scope is not None:
                scope.record_run_message(text)
            if isinstance(exc, IdentityMismatch):
                raise
            raise ConnectFailure(
                file=exc.file, line=exc.line, field=exc.field, problem=exc.problem, fix=exc.fix
            ) from exc


def _recover_late_switch(config: pytest.Config, pool: InstrumentPool, role: str) -> None:
    """A switch connected during a test opens what a dead process left closed, as one
    connected before the first step does: a relay no route here uses could stay joined to one
    that is closed. A switch it can't open is disconnected and not handed out."""
    session = config.stash.get(RUN_SESSION_KEY, None)
    if session is None or role not in pool.switch_roles:
        return
    station = load_run_station(config)
    if station is None:
        return
    try:
        _recover_orphans(session, pool, station, [role])
    except ConfigError:
        pool.disconnect(role)
        raise
    except Exception as exc:
        pool.disconnect(role)
        raise ConfigError(
            file=role_file(config, role),
            field=f"instruments.{role}",
            problem=f"could not open the channels a dead run left closed: {exc}",
            fix="check the switch and its wiring, then run again",
        ) from exc


def refuse_mocked_role(config: pytest.Config, role: str, file: Path | None) -> None:
    """A mock role first seen now, looked up by name or connected by the test itself: a phase
    with ``require_real_hardware`` does not run it. *file* declares the role."""
    rules = phase_rules(config)
    if (required := rules.requirement("require_real_hardware")) is not None:
        raise ConfigError(
            file=file,
            field=f"instruments.{role}",
            problem=f"{role!r} is mocked, and {required.describe()} needs real hardware",
            fix="remove `mock: true` from the role, use a station with the real instrument, or "
            f"set `require_real_hardware: false` under phases.{rules.phase} in testerkit.yaml",
        )


class RunRoles(Mapping[str, Any]):
    """The run's instruments by role.

    Reading a role connects it (and checks its identity) the first time (Y198, Y218 (42)).
    Asking whether a role exists, its length and its keys read the station's records only:
    none of them connects anything. ``values()`` and ``items()`` read every role, so they
    connect every role.
    """

    def __init__(self, config: pytest.Config) -> None:
        self._config = config

    def __getitem__(self, role: str) -> Any:
        records = self._config.stash.get(RUN_RECORDS_KEY, {})
        if role not in records or RUN_POOL_KEY not in self._config.stash:
            raise KeyError(role)
        return connect_role(self._config, role)

    def __contains__(self, role: object) -> bool:
        return role in self._config.stash.get(RUN_RECORDS_KEY, {})

    def __iter__(self) -> Iterator[str]:
        return iter(self._config.stash.get(RUN_RECORDS_KEY, {}))

    def __len__(self) -> int:
        return len(self._config.stash.get(RUN_RECORDS_KEY, {}))


def connect_before_step_one(session: pytest.Session) -> None:
    """Connect and check every role the run uses, before the run opens (Y198).

    Returns at once for ``--collect-only``, the multi-site orchestrator, or a run with no
    station. A role that cannot connect, a wrong instrument, an instrument out of calibration
    or a band gap stops the session here (usage error): no run is opened and no step has run.
    """
    config = session.config
    if config.option.collectonly or is_orchestrator_mode(config):
        return
    station = load_run_station(config)
    if station is None:
        return

    # Re-found per run: a nested run in the same process starts from its own state.
    pool: InstrumentPool | None = None
    try:
        records = build_instrument_records(config, station, mocks_active(config))
        config.stash[RUN_RECORDS_KEY] = records
        scope = session.stash.get(SESSION_SCOPE_KEY, None)
        pool = InstrumentPool(
            session_id=session.stash.get(SESSION_ID_KEY, None),
            event_log=scope.event_log if scope else None,
            channel_store=get_channel_store(),
            mock_all=mocks_active(config),
            station_definition=station.id or "",
            fixture=load_chosen_fixture(config),
            run_id=None,
            defer_reservation_events=True,
        )
        config.stash[RUN_POOL_KEY] = pool
        config.stash[RUN_SESSION_KEY] = session
        up_front = sorted(
            run_roles(
                session,
                station.instruments.keys(),
                load_chosen_fixture(config),
                site=get_current_site_index(),
            )
            & records.keys()
        )
        for role in up_front:
            _connect(config, pool, role, records[role])
        _judge_calibration(config, records, up_front)
        _recover_orphans(session, pool, station)
    except BaseException as exc:
        if pool is not None:
            pool.disconnect_all()
        if isinstance(exc, (ConfigError, IdentityMismatch)):
            raise pytest.UsageError(str(exc)) from exc
        raise


def _judge_calibration(
    config: pytest.Config, records: dict[str, InstrumentRecord], up_front: list[str]
) -> None:
    """``require_calibration`` judges the run's real instruments only (Y218 (6))."""
    requirement = phase_rules(config).requirement("require_calibration")
    if requirement is None:
        return
    # A served role is judged where it connects, by the multi-site orchestrator.
    served = served_roles()
    enforce_calibration(
        {
            role: records[role]
            for role in up_front
            if not records[role].mocked and role not in served
        },
        requirement,
        phase_rules(config).phase,
    )


def _recover_orphans(
    session: pytest.Session,
    pool: InstrumentPool,
    station: StationDefinition,
    roles: Collection[str] | None = None,
) -> None:
    """Open a dead process's orphaned channels on each switch this run connected (Y218 (7))."""
    session_id = session.stash.get(SESSION_ID_KEY, None) or UUID(int=0)
    scope = session.stash.get(SESSION_SCOPE_KEY, None)
    event_log = scope.event_log if scope else None

    def emit_opened(connection: str, route: SwitchRoute) -> None:
        if event_log is not None:
            event_log.emit(
                RouteOpened(
                    connection_name=connection,
                    switch_role=route.switch_role,
                    channels=route.channels,
                    session_id=session_id,
                )
            )

    for role, resource in pool.switch_roles.items():
        if roles is not None and role not in roles:
            continue
        try:
            recover_switch_orphans(
                role,
                resource,
                pool.active[role],
                ResourceMeta(
                    pid=os.getpid(),
                    session_id=session_id,
                    station_definition=station.id or "",
                    role=role,
                    acquired_at=datetime.now(tz=UTC),
                    site=get_current_site_name() or "",
                ),
                lock_timeout=30.0,
                emit_opened=emit_opened,
            )
        except RouteConflictError as exc:
            raise ConfigError(problem=str(exc), field=f"instruments.{role}") from exc
