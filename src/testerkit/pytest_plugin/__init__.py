"""pytest plugin for TesterKit test framework."""

from __future__ import annotations

import dis
import functools
import os
import sys
from collections.abc import Callable, Collection, Generator, Iterator, Mapping
from pathlib import Path
from types import FrameType
from typing import Any
from uuid import UUID, uuid4

import pytest

from testerkit.config_errors import ConfigError
from testerkit.data.measurement_text import conditions_text
from testerkit.data.models import TestRun, TestVector
from testerkit.execution import lifeline
from testerkit.execution._state import (
    get_active_profile_name,
    get_channel_store,
    get_collected_items,
    get_current_context,
    get_current_run_scope,
    get_current_step,
    get_instrument_pool,
    get_instrument_records,
    get_session_inputs,
    push_current_context,
    push_current_vector,
    push_in_test,
    push_limit_failures,
    reset_current_context,
    reset_current_vector,
    reset_in_test,
    reset_limit_failures,
    set_active_instruments,
    set_active_part_context,
    set_active_vector_index,
    set_active_vector_params,
    set_current_run_scope,
    set_instrument_pool,
    set_mock_refusal,
)
from testerkit.execution.accessors import InstrumentAccessor
from testerkit.execution.connections import ConnectionIterator
from testerkit.execution.fixture_phase import refuse_in_fixture
from testerkit.execution.harness import Context, _ScopedContext, attempt_broke
from testerkit.execution.instrument_events import emit_instrument_events
from testerkit.execution.metadata import build_run_metadata
from testerkit.execution.profiles import record_required_inputs
from testerkit.execution.run_config import (
    config_hash,
    fixture_at_site,
    write_package_list,
    write_run_config,
)
from testerkit.execution.run_scope import RunScope
from testerkit.execution.step_timeout import restart_step_timeout
from testerkit.execution.verify import (
    LimitsFn,
    MeasureFn,
    VerifyFn,
    build_measure_callable,
    build_verify_callable,
    refuse,
)
from testerkit.fixtures.manager import FixtureManager, PinAccessor
from testerkit.instruments.pool import InstrumentPool, served_roles
from testerkit.instruments.route_manager import RouteManager
from testerkit.models.instrument import InstrumentRecord
from testerkit.models.part import PartDefinition
from testerkit.models.station import StationDefinition
from testerkit.models.test_config import FixtureDefinition, PromptConfig
from testerkit.parts.context import PartContext
from testerkit.prompts import NO_AUTO_ANSWER, PromptUnavailableError, record_answer
from testerkit.prompts import ask as ask_prompt
from testerkit.prompts.core import resolve_auto_answer
from testerkit.pytest_plugin import saved_warnings
from testerkit.pytest_plugin.autouse import (
    _reseat_current_run_scope,  # noqa: F401
    _route_cleanup,  # noqa: F401
    _testerkit_apply_mocks,  # noqa: F401
    _testerkit_push_limits,  # noqa: F401
    _testerkit_push_params,  # noqa: F401
    _testerkit_reservation_failed,  # noqa: F401
    _testerkit_resolve_connections,  # noqa: F401
)
from testerkit.pytest_plugin.helpers import (
    PROJECT_KEY,
    RAN_KEY,
    RUN_POOL_KEY,
    RUN_RECORDS_KEY,
    SESSION_ID_KEY,
    SESSION_SCOPE_KEY,
    STEP_PINNED,
    UNIT_DRIVER_KEY,
    UNIT_IDENTITY_KEY,
    VALUE_SOURCES_KEY,
    UnitIdentity,
    current_test_phase,
    item_conditions,
    markers_by_precedence,
    phase_rules,
    resolve_answers,
    select_part,
    state_node,
    yaml_names,
)
from testerkit.pytest_plugin.helpers import (
    load_chosen_fixture as _load_chosen_fixture,
)
from testerkit.pytest_plugin.helpers import (
    load_run_station as _load_run_station,
)
from testerkit.pytest_plugin.helpers import (
    mocks_active as _mocks_active,
)
from testerkit.pytest_plugin.helpers import (
    resolve_sequence_id as _resolve_sequence_id,
)
from testerkit.pytest_plugin.helpers import (
    resolve_station_id as _resolve_station_id,
)
from testerkit.pytest_plugin.helpers import run_folder as _run_folder
from testerkit.pytest_plugin.helpers import (
    safe_get_session_fixture as _safe_get_session_fixture,
)
from testerkit.pytest_plugin.helpers import (
    select_fixture_copy as _select_fixture_copy,
)
from testerkit.pytest_plugin.helpers import (
    select_station_copy as _select_station_copy,
)
from testerkit.pytest_plugin.hooks import (
    LEFT_OUT_VECTORS,
    SEQUENCE_PARAMS_KEY,
    VECTORS_MATRIX_KEY,
    loop_limit_failures,
    pytest_addoption,
    pytest_assertion_pass,
    pytest_collect_file,
    pytest_collection_finish,
    pytest_collection_modifyitems,
    pytest_configure,
    pytest_configure_node,
    pytest_enter_pdb,
    pytest_exception_interact,
    pytest_fixture_setup,
    pytest_generate_tests,
    pytest_hide_replaced_parametrize,
    pytest_internalerror,
    pytest_keyboard_interrupt,
    pytest_load_initial_conftests,
    pytest_pycollect_makeitem,
    pytest_report_collectionfinish,
    pytest_report_header,
    pytest_runtest_call,
    pytest_runtest_logfinish,
    pytest_runtest_logreport,
    pytest_runtest_makereport,
    pytest_runtest_makereport_retry,
    pytest_runtest_protocol,
    pytest_runtest_setup,
    pytest_runtest_teardown,
    pytest_runtestloop,
    pytest_sessionfinish,
    pytest_sessionstart,
    pytest_terminal_summary,
    pytest_testnodedown,
    pytest_unconfigure,
)
from testerkit.pytest_plugin.pytest_internals import skip_reason_of

# Pytest discovers fixtures by attribute lookup on the plugin module —
# importing them here makes them attributes of ``testerkit.pytest_plugin``
# without exposing them via ``__all__`` (they are framework internals,
# named with leading ``_``).
from testerkit.pytest_plugin.run_config import build_run_config
from testerkit.pytest_plugin.run_instruments import (
    RunRoles,
    build_instrument_records,
    refuse_mocked_role,
)

# A run another process started over a pipe (``testerkit serve``, the MCP server, an
# orchestrator) takes that pipe off its standard input here, before pytest's capture starts.
lifeline.attach()

# Pytest discovers hooks and fixtures by attribute lookup on this
# module, not by ``__all__``. ``__all__`` lists only the pytest hook
# names the plugin contributes — the public surface of "what this
# plugin does." State helpers and autouse fixtures stay attributes of
# the module (so pytest can find them) but are not advertised here:
# the autouse names start with ``_`` and the state helpers live
# canonically in ``testerkit.execution._state``.
__all__ = [
    "pytest_addoption",
    "pytest_assertion_pass",
    "pytest_collect_file",
    "pytest_collection_finish",
    "pytest_collection_modifyitems",
    "pytest_configure",
    "pytest_configure_node",
    "pytest_enter_pdb",
    "pytest_exception_interact",
    "pytest_fixture_setup",
    "pytest_generate_tests",
    "pytest_hide_replaced_parametrize",
    "pytest_internalerror",
    "pytest_keyboard_interrupt",
    "pytest_load_initial_conftests",
    "pytest_pycollect_makeitem",
    "pytest_report_collectionfinish",
    "pytest_report_header",
    "pytest_terminal_summary",
    "pytest_runtest_call",
    "pytest_runtest_logfinish",
    "pytest_runtest_logreport",
    "pytest_runtest_makereport",
    "pytest_runtest_makereport_retry",
    "pytest_runtest_protocol",
    "pytest_runtest_setup",
    "pytest_runtest_teardown",
    "pytest_runtestloop",
    "pytest_sessionfinish",
    "pytest_sessionstart",
    "pytest_testnodedown",
    "pytest_unconfigure",
]


def _require_fixture_and_instruments(
    fixture_config: Any, instruments: Mapping[str, Any], feature: str
) -> None:
    """Validate that fixture config and instruments are available."""
    if not fixture_config:
        raise pytest.UsageError(
            f"The '{feature}' fixture needs a fixture and none was selected. "
            "A run picks the only fixture that fits the part and station; "
            "otherwise pass --fixture-definition <id> or set default_fixture in testerkit.yaml."
        )
    if not instruments:
        raise pytest.UsageError(
            f"The '{feature}' fixture requires instruments. "
            "Provide --station-definition <path> or create a stations/*.yaml file."
        )


def _build_run_metadata(config: pytest.Config, get: Callable[[str], Any]) -> dict[str, Any]:
    """Pytest adapter — read session fixtures + CLI options, delegate to runner-neutral builder.

    ``get(name)`` answers the session fixtures the metadata reads (``station_config``,
    ``fixture_config``, ``part``, ``instrument_records``).
    """
    station_config = get("station_config")
    fixture_config = get("fixture_config")
    part = get("part")
    test_phase = current_test_phase(config)

    identity = config.stash.get(UNIT_IDENTITY_KEY, UnitIdentity())
    return build_run_metadata(
        uut_reported=identity.reported,
        uut_serial_source=identity.serial_source,
        value_sources=config.stash.get(VALUE_SOURCES_KEY, {}),
        uut_serial=config.getoption("--uut-serial-number"),
        uut_part_number=config.getoption("--uut-part-number"),
        uut_revision=config.getoption("--uut-revision"),
        uut_lot_number=config.getoption("--uut-lot-number"),
        station_definition=_resolve_station_id(config),
        station_serial=_select_station_copy(config).serial_number,
        fixture_serial=_select_fixture_copy(config).serial_number,
        station_config=station_config,
        fixture_config=fixture_config,
        part=part,
        operator_id=config.getoption("--operator"),
        project_dir=_run_folder(config),
        data_dir=config.getoption("--data-dir"),
        test_phase=test_phase,
        run_rehearsal=phase_rules(config).run_rehearsal or None,
        sequence_id=_resolve_sequence_id(config),
        profile_name=get_active_profile_name(),
        session_inputs=dict(get_session_inputs()),
        instrument_records=get("instrument_records"),
    )


def _build_run_config(config: pytest.Config, get: Callable[[str], Any]) -> dict[str, str]:
    """The configuration files this run used (station, part, fixture and the instrument
    definitions its roles name come from the same session fixtures the metadata reads)."""
    records = get("instrument_records") or {}
    return build_run_config(
        config,
        project_dir=_run_folder(config),
        station_config=get("station_config"),
        fixture_config=get("fixture_config"),
        part=get("part"),
        instrument_definitions=[r.definition for r in records.values() if r.definition],
    )


# The run opened for a session whose every test is skipped by config.
_SKIPPED_RUN_KEY: pytest.StashKey[RunScope] = pytest.StashKey()


def _emit_run_start_events(run_scope: RunScope, connected: Collection[str] = ()) -> None:
    """Emit RunStarted + per-instrument + StepsDiscovered.

    *connected* names the roles already connected before step 1.

    Session lifecycle (SessionStarted / stores) is opened at
    ``pytest_sessionstart`` (see ``hooks._open_session_for_pytest``); this
    fixture-side helper emits only the RUN-scoped events.
    """
    from testerkit.data.events import RunStarted, StepsDiscovered

    event_log = run_scope.event_log
    if event_log is None:
        return

    event_log.emit(
        RunStarted(
            session_id=run_scope._session_id,
            run_id=run_scope.test_run.run_id,
            site_index=run_scope.test_run.site_index,
            site_name=run_scope.test_run.site_name,
            station_definition=run_scope.test_run.station_definition,
            station_name=run_scope.test_run.station_name,
            station_location=run_scope.test_run.station_location,
            station_hostname=run_scope.test_run.station_hostname,
            station_serial_number=run_scope.test_run.station_serial_number,
            station_manufacturer=run_scope.test_run.station_manufacturer,
            station_model=run_scope.test_run.station_model,
            station_utc_offset_minutes=run_scope.test_run.station_utc_offset_minutes,
            station_timezone=run_scope.test_run.station_timezone,
            machine_id=run_scope.test_run.machine_id,
            config_hash=run_scope.test_run.config_hash,
            run_config_uri=run_scope.test_run.run_config_uri,
            uut_serial_number=run_scope.test_run.uut.uut_serial_number,
            uut_part_number=run_scope.test_run.uut.uut_part_number,
            uut_revision=run_scope.test_run.uut.uut_revision,
            uut_lot_number=run_scope.test_run.uut.uut_lot_number,
            uut_identity_source=run_scope.test_run.uut_identity_source,
            part_definition=run_scope.test_run.part_definition,
            part_name=run_scope.test_run.part_name,
            part_revision=run_scope.test_run.part_revision,
            operator_id=run_scope.test_run.operator_id,
            operator_name=run_scope.test_run.operator_name,
            fixture_definition=run_scope.test_run.fixture_definition,
            fixture_serial_number=run_scope.test_run.fixture_serial_number,
            fixture_manufacturer=run_scope.test_run.fixture_manufacturer,
            fixture_model=run_scope.test_run.fixture_model,
            test_phase=run_scope.test_run.test_phase,
            run_rehearsal=run_scope.test_run.run_rehearsal,
            sequence_id=run_scope.test_run.sequence_id,
            profile_id=get_active_profile_name(),
            project_name=run_scope.test_run.project_name,
            git_commit=run_scope.test_run.git_commit,
            git_branch=run_scope.test_run.git_branch,
            git_remote=run_scope.test_run.git_remote,
            environment_json=run_scope.test_run.environment_json,
            pid=os.getpid(),
        )
    )

    _emit_instrument_events(run_scope, event_log, connected)

    collected = get_collected_items()
    if collected:
        event_log.emit(
            StepsDiscovered(
                session_id=run_scope._session_id,
                run_id=run_scope.test_run.run_id,
                items=[ci.model_dump() for ci in collected],
            )
        )


@pytest.fixture(scope="session", autouse=True)
def _run_scope(request) -> Generator[RunScope, None, None]:
    """Provide the test run scope for the session.

    Autouse so every test (and the ``verify`` / ``context`` fixtures
    that route through ``set_current_run_scope``) sees an active run scope.
    Snapshots config at run start; emits to the always-on parquet +
    channels stores. Post-hoc rendering / format conversion happens
    via ``testerkit show -f X`` and ``testerkit export <run> -f X``.

    Session lifecycle (SessionStarted / stores open / SessionEnded / stores close)
    is handled by ``pytest_sessionstart`` / ``pytest_sessionfinish``. This fixture
    attaches the run to the already-open session and emits only RunStarted /
    RunEnded (+ instrument events + StepsDiscovered).
    """
    from testerkit.pytest_plugin.hooks import (  # circular at module level
        _RUN_SCOPE_KEY,
        record_unrecorded_steps,
    )

    # A retry of the last test, whose teardown failed, sets the session fixtures up a second
    # time: it goes on in the run that is open.
    run_scope = request.session.stash.get(_RUN_SCOPE_KEY, None)
    if run_scope is None:
        run_scope = _open_run(
            request.session,
            lambda name: _safe_get_session_fixture(request, f"_testerkit_{name}"),
        )
    record_unrecorded_steps(request.session, run_scope)
    try:
        yield run_scope
    finally:
        _close_run(run_scope)


def _open_run(session: pytest.Session, get: Callable[[str], Any]) -> RunScope:
    """Open this session's run: build its scope, emit its start events, make it current.

    *get* answers the session fixtures the run's metadata reads by name (the fixtures
    themselves, or their definitions read directly when no test sets up).
    """
    from testerkit.data.data_dir import resolve_data_dir
    from testerkit.pytest_plugin.hooks import _RUN_SCOPE_KEY, _config_errors_as_usage

    meta = _build_run_metadata(session.config, get)
    data_dir = meta["data_dir"]
    if not data_dir:
        with _config_errors_as_usage():
            data_dir = str(resolve_data_dir())
        meta["data_dir"] = data_dir
    with _config_errors_as_usage():
        run_config = _build_run_config(session.config, get)  # checked at collection
    meta["config_hash"] = config_hash(run_config)

    # Session_id is minted by _open_session_for_pytest at sessionstart and stashed.
    # Fall back to env/uuid4 for collect-only / headless paths where no session opened.
    stash_session_id = session.stash.get(SESSION_ID_KEY, None)
    if stash_session_id is not None:
        session_id = stash_session_id
    else:
        env_session_id = os.environ.get("_TESTERKIT_SESSION_ID")
        session_id = UUID(env_session_id) if env_session_id else uuid4()
    meta["session_id"] = session_id

    # The run inherits machine_id from the already-open session (the source of
    # truth — see SessionScope.machine_id) rather than re-deriving it; RunScope
    # only falls back to its own accessor call when no session was opened
    # (collect-only / headless paths never reach here anyway).
    scope = session.stash.get(SESSION_SCOPE_KEY, None)
    if scope is not None:
        meta["machine_id"] = scope.machine_id

    run_scope = RunScope(**meta)
    rules = phase_rules(session.config)
    run_scope.phase_rules = rules
    commit = run_scope.test_run.git_commit
    if commit and not rules.committed and not commit.endswith("-dirty"):
        run_scope.test_run.git_commit = f"{commit}-dirty"
    session.config.stash[RAN_KEY] = True
    # The selected sequence's params are the run's own inputs.
    for name, value in session.config.stash.get(SEQUENCE_PARAMS_KEY, {}).items():
        run_scope.record_run_input(name, value, source_method="config")
    record_required_inputs(run_scope, session.config.stash[PROJECT_KEY])
    # Store this session's run so pytest_sessionfinish finalizes THIS run on a
    # KeyboardInterrupt — not get_current_run_scope() (a nested pytester run
    # restores that to the outer run, which we must not seal mid-suite).
    session.stash[_RUN_SCOPE_KEY] = run_scope

    if scope is not None:
        run_scope.event_log = scope.event_log
        run_id = run_scope.test_run.run_id
        run_scope.test_run.run_config_uri = write_run_config(
            run_config, run_id=run_id, session_id=session_id, data_dir=Path(data_dir)
        )
        write_package_list(run_id=run_id, session_id=session_id, data_dir=Path(data_dir))
        run_pool = session.config.stash.get(RUN_POOL_KEY, None)
        _emit_run_start_events(run_scope, run_pool.active.keys() if run_pool else ())
        saved_warnings.run_warnings_of(session.config).start(run_scope)

    set_current_run_scope(run_scope)
    set_mock_refusal(functools.partial(refuse_mocked_role, session.config))
    return run_scope


def _close_run(run_scope: RunScope) -> None:
    """Give the run its manifest (the steps not started or skipped) for its end.

    The run itself is finalized, and is no longer the current run, in ``pytest_sessionfinish``
    after every teardown (the last step's included), so what they raise or record belongs to it.
    """
    run_scope.test_run.collected_items = get_collected_items()


def _bind_pool(pool: InstrumentPool | None, run_scope: RunScope | None) -> None:
    """Bind the connected instruments to the run and publish them to the execution state."""
    if pool is None:
        return
    if run_scope is not None:
        pool.bind_run(run_scope.test_run.run_id)
    set_active_instruments(pool.active)
    set_instrument_pool(pool)


def _release_pool(pool: InstrumentPool | None) -> None:
    """Disconnect the run's instruments and clear the published pool."""
    if pool is None:
        return
    try:
        pool.disconnect_all()
    finally:
        set_instrument_pool(None)


def release_run_pool(session: pytest.Session) -> None:
    """Disconnect the run's instruments, once, at session finish.

    After the last step's teardown, so its reservation is given back (and recorded) while the
    instruments are still connected, and before the run ends. Also covers a stop that ended the
    run while the first step waited for its instruments, when no run fixture was ever set up.
    """
    if _SKIPPED_RUN_KEY in session.stash:  # ``close_skipped_run`` released them
        return
    _release_pool(session.config.stash.get(RUN_POOL_KEY, None))


def open_skipped_run(session: pytest.Session) -> None:
    """Record a run when every selected test is skipped by config (Y218 (75), (80)).

    A test the sequence or profile skips carries pytest's skip mark, so a session where every
    test has one sets up no fixture and the run fixture never opens a run. Opened once at the
    end of collection instead, the run records each step SKIPPED with its reason (from the
    collected plan), the run rolls up SKIPPED, and pytest exits 0. Closed at session finish.
    The session fixtures the run's metadata reads come straight from their definitions.
    """
    config = session.config
    station = _station_config_for(config)
    fixture = _fixture_config_for(config)
    values: dict[str, Any] = {
        "station_config": station,
        "fixture_config": fixture,
        "part": _part_for(config),
        "instrument_records": _instrument_records_for(config, station, _mocks_active(config)),
    }
    run_scope = _open_run(session, values.__getitem__)
    _bind_pool(config.stash.get(RUN_POOL_KEY, None), run_scope)
    session.stash[_SKIPPED_RUN_KEY] = run_scope


def close_skipped_run(session: pytest.Session) -> None:
    """Close the run :func:`open_skipped_run` opened, and disconnect its instruments.

    The run is finalized here and released from the session's run stash, so session finish
    does not finalize it a second time.
    """
    from testerkit.pytest_plugin.hooks import _RUN_SCOPE_KEY

    run_scope = session.stash.get(_SKIPPED_RUN_KEY, None)
    if run_scope is None:
        return
    del session.stash[_SKIPPED_RUN_KEY]
    if _RUN_SCOPE_KEY in session.stash:
        del session.stash[_RUN_SCOPE_KEY]
    try:
        _close_run(run_scope)
        run_scope.finalize()
        set_current_run_scope(None)
        set_mock_refusal(None)
    finally:
        _release_pool(session.config.stash.get(RUN_POOL_KEY, None))


@pytest.fixture(scope="session", autouse=True)
def _run_instruments(request, _run_scope) -> Generator[InstrumentPool | None, None, None]:
    """The instruments connected before step 1, bound to the run; they are disconnected when the
    session finishes, before the run ends.
    """
    pool = request.config.stash.get(RUN_POOL_KEY, None)
    _bind_pool(pool, _run_scope)
    yield pool  # disconnected at session finish, see ``release_run_pool``


def _emit_instrument_events(
    run_scope: RunScope, event_log: Any, connected: Collection[str]
) -> None:
    """Pytest adapter — read ContextVar records, delegate to runner-neutral emitter.

    Only the roles connected before step 1 are reported (Y443).
    """
    emit_instrument_events(run_scope, event_log, get_instrument_records(), connected)


@pytest.fixture
def run_context() -> None:
    """Removed: use ``context`` with ``level="run"``."""
    raise pytest.UsageError(
        '`run_context` was removed; use `context.configure(..., level="run")` and '
        '`context.observe(..., level="run")`'
    )


# A project may name a fixture of its own after any of these public ones, and pytest then gives
# tests the project's. So TesterKit's own fixtures and lookups use only the ``_testerkit_`` ones.


@pytest.fixture(scope="session")
def part(_testerkit_part) -> PartDefinition | None:
    """The active :class:`PartDefinition` definition for spec-driven testing.

    The part is chosen once per session at startup (the session header shows
    ``part: <name>   (<why>)``):

    1. ``--uut-part-number <number>`` (with ``--uut-revision <rev>``) — the part
       file that claims that part number.
    2. The only part file in ``parts/``.
    3. Several part files and nothing given — a usage error listing the part numbers.
    4. ``None`` — bringup tier without a part YAML.

    Exposes the part's identity, pins, and characteristics. For derived
    limits use the ``limits`` fixture; for
    everything else the test can reach, use the ``context`` fixture.

    Usage in tests:
        def test_voltage(part, context, dmm):
            assert part.part_number == "DEMO-BUCK-3V3"
            limit = context.limits["output_voltage"]

    Returns:
        :class:`PartDefinition`, or ``None`` if no part YAML is loaded.
    """
    return _testerkit_part


@pytest.fixture(scope="session")
def _testerkit_part(request) -> PartDefinition | None:
    return _part_for(request.config)


def _part_for(config: pytest.Config) -> PartDefinition | None:
    """The active part (see the ``part`` fixture), published to the part-context ContextVar."""
    choice = select_part(config)
    ctx = PartContext.from_file(choice[0]) if choice else None

    # The PartContext stays the internal derivation engine (limit resolution
    # reaches it via the active-part-context ContextVar); the fixture exposes
    # the Part definition itself.
    set_active_part_context(ctx)
    return ctx.part if ctx else None


@pytest.fixture(scope="session")
def mock_instruments(_testerkit_mock_instruments) -> bool:
    """Return whether to use mock instruments instead of real hardware.

    A run with mocks on starts only in a phase with ``require_real_hardware: false``, as
    ``development`` is by default; ``--test-phase development`` runs a profile of another phase
    with them.
    """
    return _testerkit_mock_instruments


@pytest.fixture(scope="session")
def _testerkit_mock_instruments(request) -> bool:
    return _mocks_active(request.config)


@pytest.fixture(scope="session")
def station(_testerkit_station_config) -> StationDefinition | None:
    """``context.station``: the station of ``--station-definition``, or ``None``."""
    return _testerkit_station_config


@pytest.fixture(scope="session")
def station_config() -> None:
    """Renamed: use ``station``."""
    raise pytest.UsageError(
        "`station_config` was renamed; take `station`, the same as `context.station`"
    )


@pytest.fixture(scope="session")
def _testerkit_station_config(request) -> StationDefinition | None:
    return _station_config_for(request.config)


def _station_config_for(pytest_config: pytest.Config) -> StationDefinition | None:
    """The run's station (see the ``station`` fixture), published to its ContextVar."""
    from testerkit.execution._state import set_active_station_config

    config = _load_run_station(pytest_config)
    set_active_station_config(config)
    return config


@pytest.fixture(scope="session", name="fixture")
def _test_fixture(_testerkit_fixture_config) -> FixtureDefinition | None:
    """``context.fixture``: the project's test fixture, or ``None``.

    It is the one of ``--fixture-definition``, or the one the run picks. ``sites[site_index]``
    is flattened into ``connections``, so ``--site 2`` wires ``sites[2]`` as a worker does.
    """
    return _testerkit_fixture_config


@pytest.fixture(scope="session")
def fixture_config() -> None:
    """Renamed: use ``fixture``."""
    raise pytest.UsageError(
        "`fixture_config` was renamed; take `fixture`, the same as `context.fixture`"
    )


@pytest.fixture(scope="session")
def _testerkit_fixture_config(request) -> FixtureDefinition | None:
    return _fixture_config_for(request.config)


def _fixture_config_for(config: pytest.Config) -> FixtureDefinition | None:
    """The chosen fixture flattened to this site (see the ``fixture`` fixture), published to
    its ContextVar."""
    from testerkit.execution._state import set_active_fixture_definition

    fc = _load_chosen_fixture(config)
    if fc is not None and fc.sites:
        from testerkit.execution._state import get_current_site_index

        fc = fixture_at_site(fc, get_current_site_index())

    set_active_fixture_definition(fc)
    return fc


class StationError(Exception):
    """Error during station instrument setup."""

    pass


@pytest.fixture(scope="session")
def instrument_records(_testerkit_instrument_records) -> dict[str, InstrumentRecord]:
    """Load and resolve instrument records from configuration.

    This fixture loads instrument files and station config, resolving
    all references to produce InstrumentRecord objects with full
    identity and calibration info.

    Returns:
        Dict mapping role name to InstrumentRecord
    """
    return _testerkit_instrument_records


@pytest.fixture(scope="session")
def _testerkit_instrument_records(
    request, _testerkit_station_config, _testerkit_mock_instruments
) -> dict[str, InstrumentRecord]:
    return _instrument_records_for(
        request.config, _testerkit_station_config, _testerkit_mock_instruments
    )


def _instrument_records_for(
    config: pytest.Config, station_config: StationDefinition | None, mock_instruments: bool
) -> dict[str, InstrumentRecord]:
    """The run's instrument records (see the ``instrument_records`` fixture)."""
    records = config.stash.get(RUN_RECORDS_KEY, None)
    if records is not None:
        return records
    return build_instrument_records(config, station_config, mock_instruments)


@pytest.fixture(scope="session")
def instruments(request, _testerkit_station_config, _run_instruments) -> dict[str, Any]:
    """The instruments this run uses, by role.

    Every role the selected tests take as arguments, or their sequence steps name, is connected
    and identity-checked after collection, before step 1; a test that takes ``instruments``
    itself counts as taking every station role. A role reached only by name
    (``instrument("dmm")``) connects on first use. Mocked roles (``--mock-instruments``, or
    ``mock: true`` on the role) are config-driven mocks. All disconnect at session end.
    """
    if _run_instruments is not None:
        return _run_instruments.active
    active: dict[str, Any] = {}
    set_active_instruments(active)
    return active


@pytest.fixture
def instrument(request, _testerkit_instrument_records) -> InstrumentAccessor:
    """Accessor for instruments by role with grouping support.

    Usage:
        def test_voltage(instrument):
            dmm = instrument("dmm")

        def test_all_dmms(instrument):
            dmms = instrument.by_type("pymeasure.instruments.keithley.Keithley2000")
    """
    return InstrumentAccessor(RunRoles(request.config), _testerkit_instrument_records)


@pytest.fixture(scope="session")
def uut(request) -> Any:
    """The UUT communication driver the part names, already connected.

    The session connects the driver at start (before identity is decided, so what the unit
    reports is known) and disconnects it at the end; this fixture yields that same
    instance. Under mock instruments it is a mock.

    Usage in tests:
        def test_firmware_version(uut):
            assert uut.get_version().startswith("2.")

    Returns:
        Connected UUT driver instance, or None if part has no driver.
    """
    return request.config.stash.get(UNIT_DRIVER_KEY, None)


@pytest.fixture(scope="session")
def _route_manager(
    request,
    _testerkit_fixture_config,
    _run_scope,
) -> Generator[RouteManager | None, None, None]:
    """Session-scoped route manager for switched signal routing.

    Built from fixture points that have routes. Holds locks for the
    session duration. Yields None if no routes are configured. A switch the site reaches
    through the instrument server takes no file keys; the server protects it.
    """
    fixture_config = _testerkit_fixture_config
    pool = get_instrument_pool()
    if not fixture_config or pool is None:
        yield None
        return

    # The pool's own session: the channels a test reserved and the routes that close them must
    # name one holder, or a route would wait on its own test.
    session_id = pool.session_id
    event_log = _run_scope.event_log if _run_scope else None
    station_definition = _run_scope.test_run.station_definition or "" if _run_scope else ""

    switch_roles = {c.route.switch_role for c in fixture_config.connections.values() if c.route}
    # A switch is owned by its resource name; a mocked or resource-less one takes no keys.
    records = request.config.stash.get(RUN_RECORDS_KEY, {})
    served = served_roles()
    switch_resource_names = {
        role: record.resource_name
        for role, record in records.items()
        if role in switch_roles
        and record.resource_name
        and not record.mocked
        and role not in served
    }
    rm = RouteManager(
        connections=fixture_config.connections,
        instruments=RunRoles(request.config),
        session_id=session_id,
        station_definition=station_definition,
        event_log=event_log,
        switch_resource_names=switch_resource_names,
        pool=pool,
        fixture_id=fixture_config.id or "",
    )

    if not rm.has_routes:
        yield None
        return

    yield rm
    rm.open_all()


@pytest.fixture
def routes(request) -> Generator[RouteManager | None, None, None]:
    """Per-test route manager for explicit switch routing.

    Use with the context-manager pattern for direct instrument access::

        def test_vout(dmm, routes):
            with routes.for_pin("VOUT"):
                v = dmm.measure_voltage()
            assert 3.2 < v < 3.4

    Yields None if no routes are configured (tests without switching
    can still request this fixture without error).
    """
    rm = _safe_get_session_fixture(request, "_route_manager")
    yield rm
    if rm is not None:
        rm.open_all()


@pytest.fixture(scope="session")
def pins(request, _testerkit_fixture_config, _route_manager) -> PinAccessor:
    """The connections of UUT pins.

    ``pins["VOUT"]`` is the connection at that pin, with its ``instrument`` and
    ``instrument_channel``. A routed one is used inside ``with routes.for_pin("VOUT"):``.

        def test_output(pins, verify):
            vout = pins["VOUT"]
            reading = vout.instrument.measure_dc_voltage(vout.instrument_channel)
            verify("v_out", reading, connection=vout)

    Raises:
        pytest.UsageError: If no fixture config or instruments available.
    """
    roles = RunRoles(request.config)
    _require_fixture_and_instruments(_testerkit_fixture_config, roles, "pins")

    manager = FixtureManager(_testerkit_fixture_config, roles, route_manager=_route_manager)
    return PinAccessor(manager)


@pytest.fixture(scope="session")
def fixture_manager(request, _testerkit_fixture_config, _route_manager) -> FixtureManager:
    """Fixture manager for advanced pin/net routing.

    Provides direct access to the FixtureManager for tests that need
    advanced routing methods beyond the simple pins[] accessor:

        def test_with_net_lookup(fixture_manager):
            connection = fixture_manager.get_connection_for_net("VOUT_3V3")
            instrument = fixture_manager.get_instrument_for_connection(connection.name)

    Raises:
        pytest.UsageError: If no fixture config or instruments available.
    """
    roles = RunRoles(request.config)
    _require_fixture_and_instruments(_testerkit_fixture_config, roles, "fixture_manager")
    return FixtureManager(_testerkit_fixture_config, roles, route_manager=_route_manager)


# Late import — Vector is used by the ``vectors`` fixture below.
from testerkit.execution.vectors import Vector  # noqa: E402


@pytest.fixture(scope="session")
def context(_testerkit_context: Context) -> Context:
    """The one context, usable at every level: a session fixture, a conftest or a test.

    ``context.configure`` / ``context.observe`` write the record you are in: the run record
    before the first step, the step or vector record in a test. ``level="run"`` writes the run
    record from anywhere. This is a view onto whichever context is current when it is used
    (see ``_test_context`` for the per-test one).
    """
    return _testerkit_context


@pytest.fixture(scope="session")
def inputs(_testerkit_context: Context) -> Mapping[str, Any]:
    """``context.inputs``: the inputs of the current step or vector, read-only."""
    return _testerkit_context.inputs


@pytest.fixture(scope="session")
def outputs(_testerkit_context: Context) -> Mapping[str, Any]:
    """``context.outputs``: what ``observe`` saved in the current step or vector, read-only."""
    return _testerkit_context.outputs


@pytest.fixture(scope="session")
def configure(_testerkit_context: Context) -> Callable[..., None]:
    """``context.configure``: ``configure(name, value[, unit=, level=])`` saves an input."""

    def _configure(
        key: str, value: Any, *, unit: str | None = None, level: str | None = None
    ) -> None:
        _testerkit_context.configure(key, value, unit=unit, level=level)

    return _configure


@pytest.fixture(scope="session")
def run(_testerkit_context: Context) -> TestRun | None:
    """``context.run``: the current run."""
    return _testerkit_context.run


@pytest.fixture(scope="session")
def _testerkit_context(_run_scope: RunScope | None) -> Context:
    if _run_scope is None:
        return _ScopedContext(Context())
    return _ScopedContext(
        Context(channel_store=get_channel_store(), session_id=_run_scope._session_id)
    )


@pytest.fixture(autouse=True)
def _test_context(_run_scope: RunScope | None) -> Generator[Context, None, None]:
    """Push a fresh context for each test; ``context`` follows it.

    Wires the active ChannelStore + session_id from the pytest plugin's
    session setup so the ``observe`` fixture (which routes through this
    context) can dispatch typed-array values (``Waveform``, ndarray,
    list-of-scalars) to ChannelStore and blob values to FileStore.
    Without this wiring, a bare ``Context()`` has no channel store, so
    every Waveform falls through to the FileStore blob path and then
    fails on the session_id guard.

    Also pushes the constructed Context onto the
    ``_current_context_var`` ContextVar so module-level surfaces that
    resolve session via that var (``testerkit.files.write``,
    ``testerkit.files.stream``, ``testerkit.channels.stream`` indirectly)
    find the active session. The push is per-test (no leakage between
    tests); the token-based reset restores the prior context on
    teardown.

    ``_run_scope`` is annotated as ``RunScope | None`` because some
    pytester subtests deliberately override the ``_run_scope`` autouse
    fixture to yield ``None`` (neutralizes the duckdb dependency in
    child processes). Falls back to a bare ``Context()`` when the run
    scope is unwired — matches the pre-wiring behaviour for that case.
    """
    if _run_scope is None:
        ctx = Context()
    else:
        ctx = Context(
            channel_store=get_channel_store(),
            session_id=_run_scope._session_id,
        )
    token = push_current_context(ctx)
    in_test_token = push_in_test(True)
    try:
        # The ContextVar holds the plain base; the ``context`` fixture is a scope-aware view
        # so context.* follows into a vectors-loop iteration (like measure()).
        yield ctx
    finally:
        reset_in_test(in_test_token)
        reset_current_context(token)


@pytest.fixture
def stream(_testerkit_context: Context) -> Callable[..., str]:
    """Callable fixture: ``stream(name, sample[, namespace=, unit=])`` — append a sample.

    The third sibling test-author intent verb (alongside ``observe`` /
    ``verify``). Always routes to ChannelStore. Per §3 of the design
    doc — explicit per-store streaming, never auto-associates with
    the active vector. Use ``observe(name, channel_handle)`` to
    associate a stream with a vector.

    Both shapes are available — this bare callable (pytest-idiomatic)
    and :meth:`Context.stream` (programmatic / non-pytest). Both
    route through the same ``Context.stream`` body so the verb
    behaves identically.

    Example::

        def test_iv_curve(stream, observe, psu, dmm):
            observe("iv_curve.i", recording)   # a channels.stream sink: linked to this vector
            for v in [0.0, 0.5, 1.0, 1.5, 2.0]:
                psu.set_voltage(v)
                stream("iv_curve.i", dmm.read_current())
    """

    return _testerkit_context.stream


@pytest.fixture
def observe(_testerkit_context: Context) -> Callable[..., None]:
    """Callable fixture: ``observe(name, value[, namespace=, unit=, level=])`` — stash in vector.

    Per §3 of the design doc, ``observe`` is one of three sibling
    test-author verbs (``observe`` / ``verify`` / ``stream``).
    Exposed both as a method on Context (``context.observe(...)``,
    for programmatic / non-pytest use) and as this bare callable
    fixture (the pytest-idiomatic shape).

    Both shapes route through the same :meth:`Context.observe`
    implementation, so the verb behaves identically regardless of
    which surface the test author reaches for. Symmetric with the
    ``verify`` fixture (which has always been bare).

    Examples:
        ``observe("temperature", 23.5)`` — scalar lands inline
        ``observe("scope.cap", wf)`` — Waveform → ChannelStore
        ``observe("voltage", 3.31, namespace="psu_a")`` — namespaced
        ``observe("temperature", 23.5, unit="degC")`` — scalar with unit
        ``observe("room", 23.5, level="run")`` — on the run record

    ``unit=`` stamps the engineering unit on the vector's ``observation_units``
    (projected to the outputs IO entry); for a channel-routed value it also sets
    the channel descriptor's unit (immutable per session), and is omitted to
    inherit the channel's existing unit.
    """

    def _observe(
        name: str,
        value: Any,
        *,
        namespace: str | None = None,
        unit: str | None = None,
        level: str | None = None,
    ) -> None:
        _testerkit_context.observe(name, value, namespace=namespace, unit=unit, level=level)

    return _observe


@pytest.fixture
def connections(
    _testerkit_resolve_connections: None,  # noqa: F811  # pytest fixture-ordering dep
    _testerkit_context: Context,
) -> ConnectionIterator:
    """The test's fixture connections.

    ``connections["vout_measure"]`` finds any connection of the site's fixture. A loop visits
    the step's connections, from ``testerkit_characteristics`` / ``testerkit_connections``.
    A test that takes ``context`` anyway has the same object as ``context.connections``::

        def test_foo(connections, verify):
            for connection in connections:
                reading = connection.instrument.measure_dc_voltage(connection.instrument_channel)
                verify("v_out", reading)
    """
    assert _testerkit_context.connections is not None  # set for every test
    return _testerkit_context.connections


@pytest.fixture
def verify() -> VerifyFn:
    """Callable fixture: ``verify(name, value[, limit=])`` — log + assert.

    Thin pytest wrapper around the runner-neutral
    :func:`testerkit.execution.verify.build_verify_callable` — logs a
    measurement, resolves a Limit from the chain, stamps the outcome,
    and raises :class:`LimitFailure` on FAIL.
    """
    return build_verify_callable()


@pytest.fixture
def measure() -> MeasureFn:
    """Callable fixture: ``measure(name, value[, limit=])`` — record-only.

    The record-only sibling of ``verify`` (alongside ``observe`` /
    ``stream``). Stamps one measurement row with ``Outcome.DONE`` and
    never judges or raises on a missing limit — use it when a value
    should be captured but not pass/fail checked (characterization,
    diagnostics, logged context). Same row primitive underneath as
    ``verify``::

        def test_characterize(measure, dmm):
            measure("vout", dmm.measure_dc_voltage())

    Thin pytest wrapper around the runner-neutral
    :func:`testerkit.execution.verify.build_measure_callable`. Both shapes
    — this bare callable and :meth:`Context.measure` — route through the
    same body so the verb behaves identically.
    """
    return build_measure_callable()


@pytest.fixture(scope="session")
def limits(_testerkit_context: Context) -> LimitsFn:
    """``context.limits``: each limit as ``verify`` would use it now, by measurement name.

    ``limits[name]`` raises ``KeyError`` for a name without a limit, ``limits.get(name)``
    gives ``None``::

        assert v in limits["vout"]
    """
    return _testerkit_context.limits


def _left_by_statement(frame: FrameType) -> bool:
    """Whether the loop in *frame*, which is closing its iterator, was left by ``break`` or
    ``return`` and not by an exception: only they drop the iterator with an instruction of its
    own."""
    return any(
        op.offset == frame.f_lasti and op.opname in ("POP_TOP", "POP_ITER")
        for op in dis.get_instructions(frame.f_code)
    )


def _split_skipped(
    node: pytest.Item, matrix: list[Vector]
) -> tuple[list[Vector], list[tuple[Vector, str]]]:
    """The vectors a loop runs, and those a mark on a value leaves out, each with its reason."""
    run: list[Vector] = []
    skipped: list[tuple[Vector, str]] = []
    for vector in matrix:
        marks = vector.get("_marks", ())
        for mark in marks:
            if mark.name not in ("skip", "skipif"):
                refuse(
                    f"{node.nodeid}: `{mark.name}` marks a value of a test that loops over "
                    f"`vectors` ({conditions_text(vector.params())}). Only `skip` and "
                    "`skipif` can mark one value of such a test.",
                )
        reason = skip_reason_of(node, marks) if marks else None
        if reason is None:
            run.append(vector)
        else:
            skipped.append((vector, reason))
    return run, skipped


class _VectorIterator:
    """Iterator for self-loop mode: walks the pre-expanded matrix in a single test case.

    Built by the :func:`vectors` fixture when a test takes ``vectors`` in
    its signature. Each ``__next__`` pushes the current row's params into
    ``_active_vector_params_var`` / ``_active_vector_index_var`` so that:

    * ``logger.measure`` records the row's params as inputs, with its vector index,
      from active state.
    * A fresh :class:`TestVector` is appended to the current step per
      iteration, so parquet rows land on distinct records.
    * The active context (``get_current_context()``) reflects the current
      row's params plus any step-scope configures on the base; ``_prev``
      chains to the prior iteration's snapshot.

    On cleanup the ContextVars restore; if the matrix is non-empty and
    the test body iterated zero times, the fixture fails the test.
    """

    def __init__(
        self,
        matrix: list[Vector],
        ctx: Context,
        limit_failures: list[Any] | None = None,
        *,
        left_out: int = 0,
        yaml: Collection[str] = (),
    ) -> None:
        self._matrix = matrix
        # The names whose values a YAML file gives (:func:`yaml_names`).
        self._yaml = yaml
        # The vectors of the whole sweep, the left-out ones included.
        self._whole = len(matrix) + left_out
        self._ctx = ctx
        # Where a failing ``verify`` goes so the loop carries on; ``None`` when it raises.
        self._limit_failures = limit_failures
        self._consumed = 0

    def __len__(self) -> int:
        return len(self._matrix)

    def __iter__(self) -> Iterator[Vector]:
        # Generator: each yield wraps push_current_vector in its own
        # try/finally so the token's lifetime is exactly the iteration
        # body. No tokens are held across iterations and no out-of-band
        # cleanup is needed — ContextVar push/reset symmetry is preserved
        # naturally by the generator frame.
        prev_snapshot: Context | None = None
        run_scope = get_current_run_scope()
        first = 0
        if run_scope is not None:
            first = run_scope.first_vector_index("loop", self._whole)
            run_scope.announce_configured_over(self._ctx._configured_params)
        for position, vec in enumerate(self._matrix):
            # The place in the whole sweep: a left-out vector keeps its number.
            i = first + vec.get("_index", position)
            # One still held was left by an exception the test caught around the loop.
            with self._ctx._resume_deferred_vector():
                pass
            params = vec.params()
            restart_step_timeout()

            set_active_vector_params(dict(params))
            set_active_vector_index(i)

            # A per-iteration child keeps step-scope configure() on the base
            # unpolluted and stops params bleeding across iterations.
            child_ctx = self._ctx._child()
            child_ctx._set_given_params(params, {n: "config" for n in params if n in self._yaml})
            if prev_snapshot is not None:
                child_ctx._prev = prev_snapshot

            snapshot = Context(channel_store=self._ctx._channel_store)
            snapshot._params = child_ctx._inputs()
            prev_snapshot = snapshot

            ctx_token = push_current_context(child_ctx)
            failures_token = push_limit_failures(self._limit_failures)

            # Fresh TestVector per iteration so vector_index / params
            # stamp distinctly. Only push when a step already exists
            # (logger may still auto-create the first one lazily on
            # measure).
            step = get_current_step()
            if step is not None:
                new_vector = TestVector(
                    index=i,
                    inputs={**dict(step.inputs), **dict(params)},
                    param_source_methods=child_ctx._merged_param_source_methods,
                )
                step.vectors.append(new_vector)
                token = push_current_vector(new_vector)
                self._consumed += 1
                # Vector boundary (Mode 2): every in-body iteration announces
                # itself so data-less vectors stay visible and offline/streaming
                # don't drift. Emitted after the push so step/vector context
                # resolves to this iteration.
                child_ctx._emit_vector_started()
                body_exited_early = raised = False
                try:
                    yield vec
                except GeneratorExit:
                    # The loop body raised or broke out; the runner stamps the
                    # failure only after this generator closes.
                    body_exited_early = True
                    raised = not _left_by_statement(sys._getframe(1))
                    raise
                finally:
                    if not body_exited_early and child_ctx._changes is not None:
                        # A loop left early is settled by the test's outcome at its teardown.
                        child_ctx._changes.end_vector(broke=attempt_broke(new_vector.outcome))
                    if body_exited_early and (raised or new_vector.outcome is None):
                        self._ctx._defer_vector_end(child_ctx, new_vector)
                    else:
                        child_ctx._emit_vector_ended()
                    reset_limit_failures(failures_token)
                    reset_current_vector(token)
                    reset_current_context(ctx_token)
            else:
                self._consumed += 1
                try:
                    yield vec
                finally:
                    reset_limit_failures(failures_token)
                    reset_current_context(ctx_token)

    @property
    def consumed(self) -> int:
        return self._consumed


@pytest.fixture
def vectors(request: pytest.FixtureRequest) -> Iterator[_VectorIterator]:
    """Pre-expanded vector matrix for self-loop test mode.

    Taking this fixture in a test signature switches collection to
    **self-loop mode**: every source of vectors (native
    ``@pytest.mark.parametrize``, step sweeps, profile
    overrides) is consolidated into one matrix at collection time, and
    the test runs as a single pytest case. The test body iterates the
    matrix itself::

        def test_sweep(vectors, psu, dmm, logger):
            for v in vectors:
                psu.set_voltage(v["vin"])
                logger.measure("vout", dmm.measure_dc_voltage())

    Each ``for`` iteration pushes the row's params and index into the
    active-vector state, so ``logger.measure`` / ``verify`` / ``spec``
    see the same row-scoped context they would in normal mode.

    A failing ``verify`` in the loop follows the step's ``on_fail``. With ``continue`` (the
    default) it is recorded, the loop goes on, and the test fails when its body ends. With
    ``stop``, or under pytest's ``-x``, it raises and ends the loop.

    Fails the test at teardown if the matrix is non-empty but the body
    iterated zero times — silent skips hide bugs.

    A value marked ``skip``, or ``skipif`` with a true condition, is left out and its vector
    recorded as skipped (Y350); any other mark on a value is an error.
    """
    parent = state_node(request.node)
    matrix_map = parent.stash.get(VECTORS_MATRIX_KEY, {}) if parent is not None else {}
    matrix = matrix_map.get(request.node.originalname, [])
    # A step's value that replaced a swept name; a prompt's answer is known only now.
    pinned = resolve_answers(request.node.stash.get(STEP_PINNED, {}))
    if pinned:
        matrix = [Vector({**v, **pinned}) for v in matrix]
    # Depend on the per-test context (pushes the base) but hand the iterator
    # the PLAIN base — its per-iteration children parent off the base, never the
    # scope-aware view the test holds (which would make the parent chain recurse).
    request.getfixturevalue("_test_context")
    base = get_current_context()
    assert base is not None, "the context fixture must have pushed a base context"
    matrix, skipped = _split_skipped(request.node, matrix)
    # Recorded when the step opens (also the step of a test that is skipped here).
    request.node.stash[LEFT_OUT_VECTORS] = skipped
    if skipped and not matrix:
        pytest.skip("; ".join(dict.fromkeys(reason for _, reason in skipped)))
    it = _VectorIterator(
        matrix=matrix,
        ctx=base,
        limit_failures=loop_limit_failures(request.node),
        left_out=len(skipped),
        yaml=yaml_names(request.node),
    )
    try:
        yield it
    finally:
        set_active_vector_params({})
        set_active_vector_index(0)
        if len(matrix) > 0 and it.consumed == 0:
            refuse(
                f"{request.node.nodeid}: ``vectors`` fixture was not iterated "
                f"({len(matrix)} rows available, 0 consumed). Use "
                "``for v in vectors: ...`` in the test body.",
            )


def _prompt_marker(key: str) -> str:
    """The marker that declares the prompt *key*, as a test writes it."""
    entry = '{"message": "..."}'
    if key.isidentifier():
        return f"@pytest.mark.testerkit_prompts({key}={entry})"
    return f"@pytest.mark.testerkit_prompts(**{{{key!r}: {entry}}})"


@pytest.fixture
def prompt(request: pytest.FixtureRequest) -> Callable[..., Any]:
    """Operator prompt fixture.

    Resolves prompts declared via ``testerkit_prompts`` markers (file-level,
    class-scoped, per-test, or inline ``@pytest.mark.testerkit_prompts``).
    Each marker carries one or more entries keyed by name::

        @pytest.mark.testerkit_prompts(
            operator_setup={"message": "Insert UUT", "prompt_type": "confirm"},
            pick_fixture={"message": "Pick fixture", "prompt_type": "choice",
                          "choices": ["bench_01", "bench_02"]},
        )
        def test_setup(prompt):
            prompt("operator_setup")          # confirm  -> True
            chosen = prompt("pick_fixture")   # choice   -> selected string

    ``prompt(key)`` looks the entry up by key. ``prompt()`` (no args)
    works when exactly one entry is in scope. Routing of the prompt
    itself goes through :func:`testerkit.prompts.ask` — explicit handler
    (UI runner) → ``TESTERKIT_USE_AUTO_ANSWERS=1`` → tty fallback.
    """
    # Walk listchain root-to-leaf so more-specific markers win on key
    # conflict via ``update``. Within a node, ``own_markers`` preserves
    # insertion order. Cascade markers carry typed PromptConfig
    # instances; inline decorators carry raw dicts which Pydantic
    # validates here.
    merged: dict[str, PromptConfig] = {}
    for marker in markers_by_precedence(request.node, "testerkit_prompts"):
        for key, entry in marker.kwargs.items():
            if entry is None:
                # A sequence layer removed this prompt (``name: null``).
                merged.pop(key, None)
            else:
                merged[key] = (
                    entry if isinstance(entry, PromptConfig) else PromptConfig.model_validate(entry)
                )

    # Auto answers (``testerkit_auto_answers``); a later marker wins: the module's,
    # the class's, the test's, then a sequence step's own ``auto_answers:``.
    auto_answers: dict[str, Any] = {}
    for marker in markers_by_precedence(request.node, "testerkit_auto_answers"):
        auto_answers.update(marker.kwargs)

    def _ask(key: str | None = None) -> Any:
        __tracebackhide__ = True  # an error ends at the test's own line
        if key is None:
            if not merged:
                raise pytest.UsageError(
                    f"prompt() called with no key but no testerkit_prompts "
                    f"markers are in scope for {request.node.nodeid}. Write one above the test:\n"
                    f"{_prompt_marker('name')}"
                )
            if len(merged) > 1:
                raise pytest.UsageError(
                    f"prompt() called with no key but {len(merged)} prompts "
                    f"are in scope for {request.node.nodeid}: "
                    f"{sorted(merged)}. Pass an explicit key."
                )
            entry = next(iter(merged.values()))
        else:
            if key not in merged:
                known = sorted(merged) or "none"
                raise pytest.UsageError(
                    f"prompt({key!r}): no such key in testerkit_prompts markers "
                    f"for {request.node.nodeid}; known keys: {known}. "
                    f"To ask it, write above the test:\n{_prompt_marker(key)}"
                )
            entry = merged[key]
        name = key or next(iter(merged))
        if entry.prompt_type == "number" and entry.limit is not None:
            refuse_in_fixture(name)  # its answer is a reading: refused before anyone is asked
        auto_answer = NO_AUTO_ANSWER
        answer = unanswerable = not_asked = None
        try:
            if name in auto_answers:
                values = item_conditions(request.node)
                auto_answer = resolve_auto_answer(auto_answers[name], values)
            answer = ask_prompt(entry, auto_answer)
        except ConfigError as exc:
            unanswerable = str(exc)
        except PromptUnavailableError as exc:
            not_asked = exc
        if unanswerable is not None:  # failed outside the except: pytest prints it once
            refuse(unanswerable)
        if not_asked is not None:  # the same error and cause, without the way through TesterKit
            trace = not_asked.__traceback__
            while trace and trace.tb_frame.f_globals.get("__name__", "").startswith("testerkit."):
                trace = trace.tb_next  # what is left is a prompt handler's own code
            raise not_asked.with_traceback(trace)
        # The answer is a typed output of the step; a prompt with a ``limit:`` is judged by the
        # same resolver as ``verify``, and a miss fails the test.
        record_answer(name, entry, answer, output=True)
        return answer

    return _ask
