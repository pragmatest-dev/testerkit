"""ContextVar-backed mutable state for the execution module.

ALL mutable module state lives here so the pytest plugin and its
collaborators (logger, harness, accessors, fixtures) share one source
of truth without circular imports.

Four ContextVar getter patterns are used:

1. **Create-and-store** (session-scoped dicts): first call creates a
   dict, stores it in the ContextVar, returns it. Callers mutate the
   returned dict in place. Cleanup sets the var to a fresh empty dict.
2. **Return throwaway empty** (per-test dicts): first call returns a
   new empty dict WITHOUT storing it. Stale state cannot leak across
   tests — each test gets its own empty dict that is never persisted.
   The plugin's autouse fixtures set the dict at test start and clear
   on teardown.
3. **Return None** (session singletons): the ContextVar holds a single
   object (or None) installed once per session by a setter. Getter
   returns None if not set.
4. **Stack-like (push/pop with token)**: nested scopes (e.g. a step
   that contains sub-steps) need to restore the prior value on exit,
   not blank it. Setters return a :class:`Token` the caller stashes
   and passes back to the matching ``reset_*`` accessor. ``current_step``
   and ``current_vector`` use this shape.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar, Token
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple
from uuid import UUID

from testerkit.data.models import CollectedItem
from testerkit.execution.value_sources import SourceWord
from testerkit.models.instrument import InstrumentRecord
from testerkit.models.project import ProfileConfig
from testerkit.models.test_config import FixtureConnection, MeasurementLimitConfig

if TYPE_CHECKING:
    from testerkit.execution.run_scope import RunScope
    from testerkit.models.station import StationDefinition
    from testerkit.models.test_config import FixtureDefinition


class SessionInput(NamedTuple):
    """A resolved `required_inputs` value and who or what gave it."""

    value: str
    source: SourceWord


# Step/vector — stack-like, push/pop with token. Used by run_scope.py + harness.py.
_current_step_var: ContextVar[Any] = ContextVar("current_step", default=None)
_current_vector_var: ContextVar[Any] = ContextVar("current_vector", default=None)
# The active ``Context`` (harness.Context, not to be confused with PartContext).
# Pushed by the harness around vector execution; consumed by ``observer.read`` to
# stamp channel URIs onto the active vector's outputs (item 5).
_current_context_var: ContextVar[Any] = ContextVar("current_context", default=None)
_in_test_var: ContextVar[bool] = ContextVar("in_test", default=False)
# How the values recorded right now were captured (``operator``, ``auto_answer``); ``None`` is a
# value the test's own code wrote (``code``). Set by TesterKit around the values IT records
# for a person (a prompt's answer); never an argument a test passes (decision 30).
_capture_method_var: ContextVar[str | None] = ContextVar("capture_method", default=None)


def get_capture_method() -> str | None:
    """How the value being recorded was captured, or ``None`` for one the test's code wrote."""
    return _capture_method_var.get()


@contextmanager
def captured_as(method: str) -> Iterator[None]:
    """Mark every input and output recorded inside the block as captured by *method*."""
    token = _capture_method_var.set(method)
    try:
        yield
    finally:
        _capture_method_var.reset(token)


@dataclass
class MeasurementNames:
    """The names a step's tests asked for with ``verify``, and those they measured, in order."""

    asked: set[str] = field(default_factory=set)
    measured: dict[str, None] = field(default_factory=dict)


# Set by the plugin around a test whose step states limits.
_measurement_names_var: ContextVar[MeasurementNames | None] = ContextVar(
    "measurement_names", default=None
)


def set_measurement_names(value: MeasurementNames | None) -> None:
    _measurement_names_var.set(value)


def note_asked(name: str) -> None:
    """A ``verify`` asked for *name*."""
    names = _measurement_names_var.get()
    if names is not None:
        names.asked.add(name)


def note_measured(name: str) -> None:
    """A measurement *name* was recorded."""
    names = _measurement_names_var.get()
    if names is not None:
        names.measured[name] = None


# Active RunScope — session singleton, set once per test by the runner.
_current_run_scope_var: ContextVar[RunScope | None] = ContextVar("_current_run_scope", default=None)

_active_instruments_var: ContextVar[dict[str, Any]] = ContextVar("_active_instruments")
_instrument_records_var: ContextVar[dict[str, InstrumentRecord]] = ContextVar("_instrument_records")
_current_step_aliases_var: ContextVar[dict[str, str]] = ContextVar("_current_step_aliases")
_current_step_config_var: ContextVar[dict[str, Any]] = ContextVar("_current_step_config")
_active_part_context_var: ContextVar[Any] = ContextVar("_active_part_context")
_active_station_config_var: ContextVar[Any] = ContextVar("_active_station_config")
_active_fixture_definition_var: ContextVar[Any] = ContextVar("_active_fixture_definition")
_test_node_aliases_var: ContextVar[dict[str, dict[str, str]]] = ContextVar("_test_node_aliases")
_test_node_configs_var: ContextVar[dict[str, dict[str, Any]]] = ContextVar("_test_node_configs")
_channel_store_var: ContextVar[tuple[Any, ...]] = ContextVar("_channel_store")
_collected_items_var: ContextVar[list[CollectedItem]] = ContextVar("_collected_items")
_current_code_identity_var: ContextVar[dict[str, str | None]] = ContextVar("_current_code_identity")
_event_store_var: ContextVar[Any] = ContextVar("_event_store")
_session_scope_var: ContextVar[Any] = ContextVar("_session_scope")
_active_limits_var: ContextVar[dict[str, Any]] = ContextVar("_active_limits")
_removed_limits_var: ContextVar[frozenset[str]] = ContextVar("_removed_limits", default=frozenset())
_file_limits_var: ContextVar[frozenset[str]] = ContextVar("_file_limits", default=frozenset())
_limit_layers_var: ContextVar[dict[str, tuple[MeasurementLimitConfig | None, ...]]] = ContextVar(
    "_limit_layers"
)
_active_test_characteristics_var: ContextVar[list[str]] = ContextVar("_active_test_characteristics")
# The characteristic, and whether it is only what another limit of the test names.
_active_characteristic_var: ContextVar[str | None] = ContextVar("_active_characteristic")
_active_profile_var: ContextVar[ProfileConfig | None] = ContextVar("_active_profile")
_active_profile_name_var: ContextVar[str | None] = ContextVar("_active_profile_name", default=None)
_session_inputs_var: ContextVar[dict[str, SessionInput]] = ContextVar("_session_inputs")
_active_vector_params_var: ContextVar[dict[str, Any]] = ContextVar("_active_vector_params")
_active_vector_index_var: ContextVar[int] = ContextVar("_active_vector_index")
# Where a ``verify`` that fails puts its failure instead of raising it (see
# ``push_limit_failures``); ``None`` when it raises.
_limit_failures_var: ContextVar[list[Any] | None] = ContextVar("_limit_failures", default=None)
_active_connection_var: ContextVar[FixtureConnection | None] = ContextVar("_active_connection")
_site_index_var: ContextVar[int | None] = ContextVar("_site_index", default=None)
_site_name_var: ContextVar[str | None] = ContextVar("_site_name", default=None)
_active_site_runner_var: ContextVar[Any] = ContextVar("_active_site_runner", default=None)
_registered_instrument_roles_var: ContextVar[frozenset[str]] = ContextVar(
    "_registered_instrument_roles", default=frozenset()
)
_instrument_pool_var: ContextVar[Any] = ContextVar("_instrument_pool", default=None)
# Session lines naming what was chosen and why — ``"<kind>:  <id>   (<why>)"``.
_selection_lines_var: ContextVar[tuple[str, ...]] = ContextVar("_selection_lines", default=())


# --- Session-scoped getters (create-and-store on first access) ---


def get_active_instruments() -> dict[str, Any]:
    """Create-and-store on first access; callers mutate in place."""
    try:
        return _active_instruments_var.get()
    except LookupError:
        d: dict[str, Any] = {}
        _active_instruments_var.set(d)
        return d


def get_instrument_records() -> dict[str, InstrumentRecord]:
    """Create-and-store on first access; callers mutate in place."""
    try:
        return _instrument_records_var.get()
    except LookupError:
        d: dict[str, InstrumentRecord] = {}
        _instrument_records_var.set(d)
        return d


def get_test_node_aliases() -> dict[str, dict[str, str]]:
    """Create-and-store on first access; callers mutate in place."""
    try:
        return _test_node_aliases_var.get()
    except LookupError:
        d: dict[str, dict[str, str]] = {}
        _test_node_aliases_var.set(d)
        return d


def get_test_node_configs() -> dict[str, dict[str, Any]]:
    """Create-and-store on first access; callers mutate in place."""
    try:
        return _test_node_configs_var.get()
    except LookupError:
        d: dict[str, dict[str, Any]] = {}
        _test_node_configs_var.set(d)
        return d


# --- Per-test getters (return throwaway empty, no storing) ---


def get_current_step_aliases() -> dict[str, str]:
    """Return throwaway empty; never stored. Stale state never leaks."""
    try:
        return _current_step_aliases_var.get()
    except LookupError:
        return {}


def get_current_step_config() -> dict[str, Any]:
    """Return the current step config; empty dict when unset.

    Set per-test in ``pytest_runtest_setup``; each new test overwrites
    the value so stale config from a prior test cannot leak through.
    """
    try:
        return _current_step_config_var.get()
    except LookupError:
        return {}


def get_active_part_context() -> Any:
    """Return None if not set."""
    try:
        return _active_part_context_var.get()
    except LookupError:
        return None


def get_active_station_config() -> StationDefinition | None:
    """Return None if not set (bringup tier or no station YAML loaded)."""
    try:
        return _active_station_config_var.get()
    except LookupError:
        return None


def get_active_fixture_definition() -> FixtureDefinition | None:
    """The run's test fixture at this site; None when there is none."""
    try:
        return _active_fixture_definition_var.get()
    except LookupError:
        return None


# --- Stack-like (push/pop) accessors ---


def get_current_step() -> Any:
    """Return the active :class:`TestStep`, or ``None`` outside a step."""
    return _current_step_var.get()


def push_current_step(step: Any) -> Token[Any]:
    """Set the active step; returns a token for :func:`reset_current_step`."""
    return _current_step_var.set(step)


def reset_current_step(token: Token[Any]) -> None:
    """Restore the prior active step using a token from :func:`push_current_step`."""
    _current_step_var.reset(token)


def in_test() -> bool:
    """Whether a pytest test is running, where ``verify`` judges by the test's limits."""
    return _in_test_var.get()


def push_in_test(value: bool) -> Token[bool]:
    """Set :func:`in_test`; returns a token for :func:`reset_in_test`."""
    return _in_test_var.set(value)


def reset_in_test(token: Token[bool]) -> None:
    """Restore :func:`in_test` using a token from :func:`push_in_test`."""
    _in_test_var.reset(token)


def get_current_vector() -> Any:
    """Return the active :class:`TestVector`, or ``None`` outside a vector."""
    return _current_vector_var.get()


def push_current_vector(vector: Any) -> Token[Any]:
    """Set the active vector; returns a token for :func:`reset_current_vector`."""
    return _current_vector_var.set(vector)


def reset_current_vector(token: Token[Any]) -> None:
    """Restore the prior active vector using a token from :func:`push_current_vector`."""
    _current_vector_var.reset(token)


def get_current_context() -> Any:
    """Return the active harness :class:`Context`, or ``None`` outside one."""
    return _current_context_var.get()


def push_current_context(context: Any) -> Token[Any]:
    """Set the active context; returns a token for :func:`reset_current_context`."""
    return _current_context_var.set(context)


def reset_current_context(token: Token[Any]) -> None:
    """Restore the prior active context using a token from :func:`push_current_context`."""
    _current_context_var.reset(token)


def get_current_run_scope() -> RunScope | None:
    """Return the active :class:`RunScope`, or ``None`` if no run is in progress."""
    return _current_run_scope_var.get()


def set_current_run_scope(run_scope: RunScope | None) -> None:
    """Set the active :class:`RunScope`. Returns ``None``."""
    _current_run_scope_var.set(run_scope)


# --- Setters ---


def set_active_instruments(value: dict[str, Any]) -> None:
    """Set value. Returns None."""
    _active_instruments_var.set(value)


def get_instrument_pool() -> Any | None:
    """Return None if not set."""
    return _instrument_pool_var.get()


def set_instrument_pool(value: Any) -> None:
    """Set value. Returns None."""
    _instrument_pool_var.set(value)


def set_instrument_records(value: dict[str, InstrumentRecord]) -> None:
    """Set value. Returns None."""
    _instrument_records_var.set(value)


def set_current_step_aliases(value: dict[str, str]) -> None:
    """Set value. Returns None."""
    _current_step_aliases_var.set(value)


def set_current_step_config(value: dict[str, Any]) -> None:
    """Set value. Returns None."""
    _current_step_config_var.set(value)


def set_active_part_context(value: Any) -> None:
    """Set value. Returns None."""
    _active_part_context_var.set(value)


def set_active_station_config(value: StationDefinition | None) -> None:
    """Set value. Returns None."""
    _active_station_config_var.set(value)


def set_active_fixture_definition(value: FixtureDefinition | None) -> None:
    """Set value. Returns None."""
    _active_fixture_definition_var.set(value)


def set_test_node_aliases(value: dict[str, dict[str, str]]) -> None:
    """Set value. Returns None."""
    _test_node_aliases_var.set(value)


def set_test_node_configs(value: dict[str, dict[str, Any]]) -> None:
    """Set value. Returns None."""
    _test_node_configs_var.set(value)


def _open_channel_stores() -> tuple[Any, ...]:
    """The bound stores that are still open, the newest last."""
    try:
        bound = _channel_store_var.get()
    except LookupError:
        return ()
    return tuple(s for s in bound if getattr(s, "closed", False) is not True)


def get_channel_store() -> Any:
    """Return the newest bound store that is still open, or None.

    A closed one is passed over, so sessions may end in any order.
    """
    stores = _open_channel_stores()
    return stores[-1] if stores else None


def set_channel_store(value: Any) -> None:
    """Set value. Returns None.

    Blanket set; used only by the session-end safety net (pytest_sessionfinish)
    and benchmarks. Producers use :func:`push_channel_store` /
    :func:`reset_channel_store` so a nested session restores the outer binding.
    """
    _channel_store_var.set((value,))


def push_channel_store(value: Any) -> Token[Any]:
    """Set the active ChannelStore; returns a token for :func:`reset_channel_store`.

    Token discipline (not blanket ``set``) so a nested session's close restores
    the outer session's store instead of clobbering it to ``None``.
    """
    return _channel_store_var.set((*_open_channel_stores(), value))


def reset_channel_store(token: Token[Any]) -> None:
    """Restore the prior ChannelStore using a token from :func:`push_channel_store`."""
    _channel_store_var.reset(token)


def get_active_limits() -> dict[str, Any]:
    """Return throwaway empty; never stored. Stale state never leaks.

    Populated by the pytest_native plugin from the configured ``limits:``
    for the duration of one test and cleared on teardown, so the
    'no limits' case surfaces as an empty dict rather than a lookup
    error.
    """
    try:
        return _active_limits_var.get()
    except LookupError:
        return {}


def set_active_limits(value: dict[str, Any]) -> None:
    """Set the active limits dict. Returns None."""
    _active_limits_var.set(value)


def get_removed_limits() -> frozenset[str]:
    """Return the limit names a layer explicitly removed with ``null`` for this test."""
    return _removed_limits_var.get()


def set_removed_limits(value: frozenset[str]) -> None:
    """Set the explicitly-removed limit names. Returns None."""
    _removed_limits_var.set(value)


def get_file_limits() -> frozenset[str]:
    """Return the measurement names a sequence or profile states a limit for in this test.

    For these names the file replaces a ``limit=`` in the ``verify`` call, ``null`` included.
    """
    return _file_limits_var.get()


def set_file_limits(value: frozenset[str]) -> None:
    """Set the names a sequence or profile states a limit for. Returns None."""
    _file_limits_var.set(value)


def get_limit_layers() -> dict[str, tuple[MeasurementLimitConfig | None, ...]]:
    """By measurement name, every entry that the layers of this test state for its limit, the
    weakest first and the replaced ones too; ``None`` for a ``null``."""
    return _limit_layers_var.get(None) or {}


def set_limit_layers(value: dict[str, tuple[MeasurementLimitConfig | None, ...]]) -> None:
    """Set the layers of this test's limits. Returns None."""
    _limit_layers_var.set(value)


def get_active_test_characteristics() -> list[str]:
    """Return the chars declared in scope for the active test, or ``[]``.

    Set per-test by :func:`set_active_test_characteristics` from the
    ``testerkit_characteristics`` marker. The list drives ``ctx.connections``
    resolution.
    """
    try:
        return _active_test_characteristics_var.get()
    except LookupError:
        return []


def set_active_test_characteristics(value: list[str]) -> None:
    """Set the active test's characteristic list. Returns None."""
    _active_test_characteristics_var.set(value)


def get_active_characteristic() -> str | None:
    """Return the currently iterating characteristic, or ``None``.

    Pushed by :class:`ConnectionIterator` as the test body iterates
    ``ctx.connections`` (per-connection char) or
    ``ctx.connections.for_characteristic(...)`` (explicit scope). Read
    by limit resolution and ``logger.measure`` to stamp
    ``characteristic`` on the row when no per-limit ``characteristic:``
    is set and the explicit ``verify(characteristic=...)`` override is
    not used.
    """
    return _active_characteristic_var.get(None)


def push_active_characteristic(value: str | None) -> Token[str | None]:
    """Push the active characteristic; returns a token for :func:`reset_active_characteristic`."""
    return _active_characteristic_var.set(value)


def reset_active_characteristic(token: Token[str | None]) -> None:
    """Restore the prior active characteristic.

    Pass a token from :func:`push_active_characteristic`.
    """
    _active_characteristic_var.reset(token)


_call_characteristic_var: ContextVar[str | None] = ContextVar(
    "testerkit_call_characteristic", default=None
)


@contextmanager
def pushed_active_characteristic(value: str | None) -> Iterator[None]:
    """Context-managed push/pop of the active characteristic.

    Use when scoping a single block (e.g. inside ``verify``) — pushes
    on enter, pops on exit even if the body raises. Equivalent to:

        token = push_active_characteristic(value)
        try:
            ...
        finally:
            reset_active_characteristic(token)
    """
    token = push_active_characteristic(value)
    named = _call_characteristic_var.set(value)
    try:
        yield
    finally:
        _call_characteristic_var.reset(named)
        reset_active_characteristic(token)


def characteristic_of_the_call() -> str | None:
    """The characteristic the running call names with ``characteristic=``."""
    return _call_characteristic_var.get()


def get_active_profile() -> ProfileConfig | None:
    """Return the active ``ProfileConfig`` selected via ``--test-profile``.

    Returns ``None`` when no profile is active. Session-scoped: installed
    by ``pytest_configure`` and cleared by ``pytest_sessionfinish``.
    """
    try:
        return _active_profile_var.get()
    except LookupError:
        return None


def set_active_profile(value: ProfileConfig | None) -> None:
    """Set the active profile. Returns None."""
    _active_profile_var.set(value)


def get_active_profile_name() -> str | None:
    """Return the source-name of the active profile (the dict key in
    ``project.profiles``), or ``None`` if no profile is active.

    Separate from ``get_active_profile()`` because ``ProfileConfig``
    itself doesn't carry the name — profile names live on the
    ``project.profiles`` dict key, lost when we hand the value off
    to ``set_active_profile``. The pytest banner + diagnostics need
    the human-facing name, not the merged-config object.
    """
    try:
        return _active_profile_name_var.get()
    except LookupError:
        return None


def set_active_profile_name(value: str | None) -> None:
    """Set the active profile name. Returns None."""
    _active_profile_name_var.set(value)


def get_session_inputs() -> dict[str, str]:
    """The values of :func:`get_resolved_session_inputs`, without their sources."""
    return {key: found.value for key, found in get_resolved_session_inputs().items()}


def get_resolved_session_inputs() -> dict[str, SessionInput]:
    """Return resolved ``required_inputs`` for the active session.

    Populated at session start from CLI flags / env vars / operator
    prompts per the project's ``required_inputs`` declaration.
    Stamped onto each run record for reproducibility.
    """
    try:
        return _session_inputs_var.get()
    except LookupError:
        return {}


def set_session_inputs(value: dict[str, SessionInput]) -> None:
    """Set the session-inputs dict. Returns None."""
    _session_inputs_var.set(value)


def get_active_vector_params() -> dict[str, Any]:
    """Return the active test's vector params (parametrize + markers + sequence).

    Returns throwaway empty; never stored. Populated by
    ``_testerkit_push_params`` at test start so ``RunScope.measure``
    can stamp ``TestVector.params`` without the harness wiring.
    """
    try:
        return _active_vector_params_var.get()
    except LookupError:
        return {}


def set_active_vector_params(value: dict[str, Any]) -> None:
    """Set the active vector-params dict. Returns None."""
    _active_vector_params_var.set(value)


def get_active_vector_index() -> int:
    """Return the active iteration index within the ``vectors`` self-loop.

    Returns ``0`` outside self-loop mode (normal parametrized runs carry
    their own ``index`` on ``TestVector``; this ContextVar only matters
    when a test consumes the ``vectors`` fixture and the framework is
    stamping rows from a single pytest case).
    """
    try:
        return _active_vector_index_var.get()
    except LookupError:
        return 0


def set_active_vector_index(value: int) -> None:
    """Set the active vector-index. Returns None."""
    _active_vector_index_var.set(value)


def get_limit_failures() -> list[Any] | None:
    """Return the list a failing ``verify`` adds ``(vector params, failure)`` to instead of
    raising, or ``None``."""
    return _limit_failures_var.get()


def push_limit_failures(failures: list[Any] | None) -> Token[list[Any] | None]:
    """Make a failing ``verify`` add to *failures* instead of raising (``None``: it raises)."""
    return _limit_failures_var.set(failures)


def reset_limit_failures(token: Token[list[Any] | None]) -> None:
    """Restore what :func:`push_limit_failures` replaced."""
    _limit_failures_var.reset(token)


# Refuses a mock role the run's phase doesn't allow; ``None`` outside a run.
_mock_refusal: Callable[[str, Path | None], None] | None = None


def set_mock_refusal(refuse: Callable[[str, Path | None], None] | None) -> None:
    """Set what refuses a mock role in the current run; ``None`` when no run is open."""
    global _mock_refusal
    _mock_refusal = refuse


def refuse_mock_in_run(role: str, station_file: Path | None) -> None:
    """Raise the run's error for a mock of *role*; outside a run, do nothing."""
    if _mock_refusal is not None:
        _mock_refusal(role, station_file)


# The route manager of the running test, asked when a reading is saved; ``None`` without routes.
_route_manager_var: ContextVar[Any] = ContextVar("testerkit_route_manager", default=None)


def push_route_manager(value: Any) -> Token[Any]:
    """Set the route manager; returns a token for :func:`reset_route_manager`."""
    return _route_manager_var.set(value)


def reset_route_manager(token: Token[Any]) -> None:
    """Restore what :func:`push_route_manager` replaced."""
    _route_manager_var.reset(token)


def unclosed_route(
    name: str, connection_name: str | None, *, takes_connection: bool = True
) -> Exception | None:
    """The error for saving reading *name* for *connection_name* while its route is not
    closed, else ``None``."""
    route_manager = _route_manager_var.get()
    if route_manager is None or connection_name is None:
        return None
    return route_manager.unclosed_for_reading(
        name, connection_name, takes_connection=takes_connection
    )


def get_active_connection() -> FixtureConnection | None:
    """Return the currently active :class:`FixtureConnection` or ``None``.

    Pushed/popped by :class:`ConnectionIterator` as a test body iterates
    ``ctx.connections``. Read by :func:`_auto_traceability` to stamp pin /
    channel / terminal / net on each measurement row and by
    :meth:`FixtureManager.route` so driver fixtures route without
    seeing pin names.
    """
    try:
        return _active_connection_var.get()
    except LookupError:
        return None


def push_active_connection(
    value: FixtureConnection | None,
) -> Token[FixtureConnection | None]:
    """Set the active connection; returns a token for :func:`reset_active_connection`."""
    return _active_connection_var.set(value)


def reset_active_connection(token: Token[FixtureConnection | None]) -> None:
    """Restore the prior active connection using a token from :func:`push_active_connection`."""
    _active_connection_var.reset(token)


# The names of the connections the running test has used; ``None`` outside a test.
_used_connections_var: ContextVar[set[str] | None] = ContextVar(
    "testerkit_used_connections", default=None
)
# While a reading names its connection with ``connection=``: the ``characteristic=`` of that
# call, the only one then taken as given by the pin check. ``None`` when no reading does.
_named_reading_var: ContextVar[tuple[str | None] | None] = ContextVar(
    "testerkit_named_reading", default=None
)


def track_used_connections() -> set[str]:
    """Start a test's record of the connections it uses, and return it."""
    used: set[str] = set()
    _used_connections_var.set(used)
    return used


def mark_connection_used(name: str) -> None:
    """Note that the test used the connection *name* (a loop, a lookup or ``connection=``)."""
    used = _used_connections_var.get()
    if used is not None:
        used.add(name)


def characteristic_taken_as_given() -> str | None:
    """The characteristic the pin check accepts wherever it is read: the one the test named
    in the call, or, without ``connection=``, the active one."""
    named = _named_reading_var.get()
    return get_active_characteristic() if named is None else named[0]


def names_its_connection() -> bool:
    """True while a reading is taken at a connection its ``connection=`` named."""
    return _named_reading_var.get() is not None


@contextmanager
def reading_at(connection: FixtureConnection, characteristic: str | None) -> Iterator[None]:
    """Take one reading at *connection*, which the call named with ``connection=``."""
    mark_connection_used(connection.name)
    active = get_active_connection()
    if active is not None and active.name == connection.name:
        yield
        return
    connection_token = push_active_connection(connection)
    named_token = _named_reading_var.set((characteristic,))
    try:
        yield
    finally:
        _named_reading_var.reset(named_token)
        reset_active_connection(connection_token)


def get_session_scope() -> Any:
    """Return the open producer session's scope (its id and event log), or None.

    Installed by the pytest plugin as soon as the session opens, so a prompt asked at
    session start, before any run exists, can still emit its prompt events.
    """
    try:
        return _session_scope_var.get()
    except LookupError:
        return None


def set_session_scope(value: Any) -> None:
    """Set (or with None, clear) the open producer session's scope."""
    _session_scope_var.set(value)


def get_event_store() -> Any:
    """Return the session EventStore, or None if not set."""
    try:
        return _event_store_var.get()
    except LookupError:
        return None


def set_event_store(value: Any) -> None:
    """Set the session EventStore. Returns None.

    Blanket set; used only by the session-end safety net (pytest_sessionfinish).
    The session primitive uses :func:`push_event_store` / :func:`reset_event_store`
    so a nested session restores the outer binding instead of clobbering it.
    """
    _event_store_var.set(value)


def push_event_store(value: Any) -> Token[Any]:
    """Set the active EventStore; returns a token for :func:`reset_event_store`.

    Token discipline (not blanket ``set``) so a nested session's close restores
    the outer session's EventStore instead of clobbering it to ``None`` — the
    fix for the cross-session contextvar clobber.
    """
    return _event_store_var.set(value)


def reset_event_store(token: Token[Any]) -> None:
    """Restore the prior EventStore using a token from :func:`push_event_store`."""
    _event_store_var.reset(token)


def get_collected_items() -> list[CollectedItem]:
    """Return collected pytest items, or empty list if not set."""
    try:
        return _collected_items_var.get()
    except LookupError:
        return []


def set_collected_items(value: list[CollectedItem]) -> None:
    """Set value. Returns None."""
    _collected_items_var.set(value)


def get_current_code_identity() -> dict[str, str | None]:
    """Return code identity for the currently running test item."""
    try:
        return _current_code_identity_var.get()
    except LookupError:
        return {}


def set_current_code_identity(value: dict[str, str | None]) -> None:
    """Set code identity for the currently running test item."""
    _current_code_identity_var.set(value)


def get_current_site_index() -> int:
    """Return the active site index. Defaults to ``0`` when unset.

    In multi-site worker children, set from the ``_TESTERKIT_SITE_INDEX`` env
    var at session start. In single-process operator-targeted runs, set
    from the ``--site`` CLI flag. Site is *always present* — a bare
    single-UUT run (no fixture, no ``--site``) resolves to ``0`` via
    this default rather than leaving the ContextVar unset. The
    multi-site orchestrator PARENT process also leaves the ContextVar
    unset, but that's inert: it never runs a test itself (dispatches
    children and exits), so this getter is never consulted there.
    Read by the plugin to stamp ``site_index`` on run rows.
    """
    value = _site_index_var.get()
    return 0 if value is None else value


def set_current_site_index(value: int) -> None:
    """Set the active site index. Returns None."""
    _site_index_var.set(value)


def get_current_site_name() -> str | None:
    """Return the active site name or ``None``."""
    return _site_name_var.get()


def set_current_site_name(value: str | None) -> None:
    """Set the active site name. Returns None."""
    _site_name_var.set(value)


def get_active_site_runner() -> Any:
    """Return the orchestrator's :class:`SiteRunner`, or ``None``.

    Set by ``run_multi_site_session`` for the lifetime of one
    orchestrator session so ``pytest_keyboard_interrupt`` can forward
    SIGTERM to live children before its own teardown unwinds. ``None``
    in single-process / worker-mode invocations.
    """
    return _active_site_runner_var.get()


def set_active_site_runner(value: Any) -> None:
    """Set the active site runner. Returns None."""
    _active_site_runner_var.set(value)


def get_registered_instrument_roles() -> frozenset[str]:
    """Return instrument role names registered from station config, or empty set."""
    return _registered_instrument_roles_var.get()


def set_registered_instrument_roles(value: frozenset[str]) -> None:
    """Set the registered instrument role names. Returns None."""
    _registered_instrument_roles_var.set(value)


def get_selection_lines() -> tuple[str, ...]:
    """Return the session's selection lines, in the order the choices were made."""
    return _selection_lines_var.get()


def add_selection_line(kind: str, chosen: str, why: str) -> None:
    """Append the line ``"<kind>:  <chosen>   (<why>)"`` for one kind's choice."""
    _selection_lines_var.set((*_selection_lines_var.get(), f"{kind}:  {chosen}   ({why})"))


def clear_selection_lines() -> None:
    """Forget the selection lines; a new session starts with none."""
    _selection_lines_var.set(())


# -----------------------------------------------------------------------------
# Error message factory — consistent "no active X" RuntimeError text
# -----------------------------------------------------------------------------


def resolve_session_id(
    explicit: UUID | str | None,
    *,
    context: Any = None,
    harness: Any = None,
    parent: Any = None,
    fallback_to_active: bool = False,
) -> UUID | str | None:
    """Resolve a session_id from the active sources, in precedence order.

    Single resolution rule used by every code path that needs to find
    "the current session" without forcing the caller to thread it
    explicitly. Order is fixed and documented here so additions stay
    consistent:

    1. ``explicit`` argument (if non-None — caller knows best)
    2. ``context._session_id`` (a Context object already in scope)
    3. ``harness._session_id`` (a TestHarness was passed in)
    4. ``parent._session_id`` (a parent Context inherited from)
    5. *(only when ``fallback_to_active=True``)*
       ``get_current_context()._session_id`` (the active ContextVar
       set by pytest's ``context`` fixture), else the active channel
       store's (set by ``connect()``, which pushes no context)
    6. ``None`` (no session available — caller decides whether that's
       an error)

    ``fallback_to_active`` is OFF by default so call sites that
    construct a fresh Context with no parent do NOT silently inherit
    the surrounding test's session_id. Callers that DO want the
    inheritance (the ``testerkit.files.write`` user-facing surface, for
    example) opt in explicitly.

    Callers that need an error on miss should use
    :func:`no_active_resource_error` after this returns ``None``.
    """
    if explicit is not None:
        return explicit
    for source in (context, harness, parent):
        if source is not None:
            sid = getattr(source, "_session_id", None)
            if sid is not None:
                return sid
    if fallback_to_active:
        for source in (get_current_context(), get_channel_store()):
            sid = getattr(source, "_session_id", None)
            if sid is not None:
                return sid
    return None


def no_active_resource_error(resource: str, *, explicit_arg: str = "") -> RuntimeError:
    """Build a consistent ``RuntimeError`` for "no active X" code paths.

    Used by the four sites that resolve a session-scoped resource
    from a ContextVar and fail when nothing is wired:

    - ``Context.observe(blob)`` when ``session_id is None``
    - ``Context.stream()`` when no ``ChannelStore`` wired
    - ``channels.write/stream`` when ``get_channel_store()`` returns None
    - ``files.write/stream`` when no active session_id resolvable

    Standardizing the message means operators recognize the pattern
    (always "no active X. Wire one by ..." with the same three
    remedies) and find the right fix faster.

    Args:
        resource: Human label for the missing resource — e.g.
            ``"ChannelStore"``, ``"session_id"``, ``"TesterKit context"``.
        explicit_arg: Optional name of an explicit kwarg the caller
            could pass to bypass the lookup (e.g. ``"session_id"``,
            ``"channel_store"``). Empty string omits the third bullet.

    Returns:
        ``RuntimeError`` with a uniformly-formatted message ready to
        ``raise`` from the call site.
    """
    bullets = [
        "  - Run inside a pytest session (the ``context`` fixture wires it).",
        "  - Open a connection: ``with connect(<station>) as station: ...``.",
    ]
    if explicit_arg:
        bullets.append(f"  - Pass an explicit ``{explicit_arg}=`` argument.")
    return RuntimeError(f"No active {resource}.\n" + "\n".join(bullets))
