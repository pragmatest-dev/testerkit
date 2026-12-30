"""Autouse fixtures — internal plumbing the test author never names directly.

Every fixture in this module is ``@pytest.fixture(autouse=True)``: pytest
runs them automatically for every test in scope without the test
function having to ask. They wire per-test state — pushing parametrize
params into the shared :class:`Context`, merging TesterKit-marker payloads
into ContextVar state, building :class:`ConnectionIterator` for the
``ctx.connections`` iteration, and installing mocks declared via
``testerkit_mocks``.

The underscore prefix on each fixture name reinforces "infrastructure,
not user-facing." Test authors interact through the public surface
(:func:`verify`, :func:`context`, …) defined in
:mod:`testerkit.pytest_plugin.__init__`.
"""

from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import ValidationError

from testerkit.config_errors import ConfigError, show_config_warning
from testerkit.data.models import Outcome
from testerkit.execution._state import (
    get_active_part_context,
    get_current_context,
    get_current_site_index,
    push_active_characteristic,
    reset_active_characteristic,
    set_active_limits,
    set_active_test_characteristics,
    set_active_vector_params,
    set_current_run_scope,
    set_file_limits,
    set_limit_layers,
    set_removed_limits,
    track_used_connections,
)
from testerkit.execution.connections import (
    ConnectionIterator,
    ConnectionResolutionError,
    resolve_test_connections,
)
from testerkit.execution.harness import ChangeMemory, Context, attempt_broke
from testerkit.execution.mocks import install_mocks
from testerkit.execution.run_scope import RunScope
from testerkit.fixtures.manager import connection_instrument
from testerkit.models.test_config import (
    FixtureConnection,
    FixtureDefinition,
    MeasurementLimitConfig,
    MockEntry,
)
from testerkit.pytest_plugin.helpers import (
    item_conditions,
    item_value_sources,
    load_chosen_fixture,
    safe_get_session_fixture,
    select_part,
    state_node,
)
from testerkit.pytest_plugin.markers import (
    FILE_LAYERS,
    FILE_LIMITS,
    REPLACED_MARKS,
    extract_characteristic_marker_ids,
    field_markers,
    mock_entries,
)
from testerkit.pytest_plugin.reservation import RESERVATION_FAILURE, requests_unguarded
from testerkit.pytest_plugin.run_instruments import RunRoles
from testerkit.pytest_plugin.step_code import marker_limit
from testerkit.store import load_part

# Stash key for chaining ``Context._prev`` across parametrize cases of
# the same ``(parent_node, method)``. Lives at module level so the
# fixture can read/write it on the parent node's stash without
# re-creating the key per test.
_PREV_STASH_KEY: pytest.StashKey[dict[str, Context]] = pytest.StashKey()
# What ``context.changed`` remembers: per test function on its parent node, the one in use
# on the item, and whether this attempt of the item broke.
_MEMORIES_KEY: pytest.StashKey[dict[str, ChangeMemory]] = pytest.StashKey()
_MEMORY_KEY: pytest.StashKey[ChangeMemory] = pytest.StashKey()
_BROKE_KEY: pytest.StashKey[bool] = pytest.StashKey()
# Set by the run's report hook once the test body has passed.
CALL_PASSED: pytest.StashKey[bool] = pytest.StashKey()
_SPEC_KEY: pytest.StashKey[Any] = pytest.StashKey()


def note_break(
    item: pytest.Item, exc_type: type[BaseException] | None, outcome: Outcome | None = None
) -> None:
    """Keep that the item's attempt broke (see ``attempt_broke``)."""
    if attempt_broke(outcome, exc_type):
        item.stash[_BROKE_KEY] = True


def end_item_vector(item: pytest.Item) -> None:
    """Settle what the item's vector asked ``context.changed`` about, once it has ended."""
    broke = item.stash.get(_BROKE_KEY, False)
    item.stash[_BROKE_KEY] = False  # a rerun is a new attempt
    memory = item.stash.get(_MEMORY_KEY, None)
    if memory is not None:
        memory.end_vector(broke=broke)


def _extract_characteristic_marker_ids(node: pytest.Item) -> list[str]:
    """Pytest adapter — collect ``testerkit_characteristics`` payloads.

    Returns the list of characteristic IDs declared on the test
    (``[]`` when the marker is absent). Delegates to the runner-neutral
    helper for shape validation.
    """
    marker = next(iter(field_markers(node, "testerkit_characteristics")), None)
    if marker is None:
        return []
    if marker.kwargs:
        raise pytest.UsageError(
            "testerkit_characteristics does not accept keyword arguments; pass "
            "characteristic IDs as positional strings or a single list."
        )
    try:
        return extract_characteristic_marker_ids([marker.args])
    except ValueError as exc:
        raise pytest.UsageError(str(exc)) from exc


def _scope_characteristics(
    node: pytest.Item, limits: dict[str, MeasurementLimitConfig]
) -> list[str]:
    """Resolve the chars in scope for a test.

    Marker present → its list IS the scope. Per-limit ``characteristic:``
    values must be in the marker's list (else ``UsageError``).
    Marker absent → scope is the union of per-limit ``characteristic:``
    values (in first-seen order; an empty list when no limit names a
    char).
    """
    marker_ids = _extract_characteristic_marker_ids(node)
    limit_chars: list[str] = []
    seen: set[str] = set()
    for cfg in limits.values():
        char = cfg.characteristic
        if char is None or char in seen:
            continue
        limit_chars.append(char)
        seen.add(char)

    if marker_ids:
        # Cross-check: per-limit chars must be in the marker's list.
        marker_set = set(marker_ids)
        unlisted = [c for c in limit_chars if c not in marker_set]
        if unlisted:
            raise pytest.UsageError(
                f"testerkit_limits references characteristic(s) {unlisted!r} not "
                f"declared in testerkit_characteristics({marker_ids!r}). Add them "
                "to the marker or correct the limit's characteristic field."
            )
        return list(marker_ids)
    return limit_chars


def limits_of(
    item: pytest.Item, layers: dict[str, list[MeasurementLimitConfig | None]] | None = None
) -> tuple[dict[str, MeasurementLimitConfig], set[str]]:
    """The limits a test runs with, every layer merged, and the names a layer removed.

    *layers* collects, by name, what each marker states, the replaced ones too.
    """
    # Walk listchain root-to-leaf so later (more-specific) markers win
    # via ``update``. Within a node, ``own_markers`` preserves insertion
    # order — class-level markers are added before per-test ones,
    # so per-test correctly overrides.
    merged: dict[str, MeasurementLimitConfig] = {}
    removed: set[str] = set()
    for node in item.listchain():
        for marker in node.own_markers:
            if marker.name != "testerkit_limits":
                continue
            for name, spec in marker.kwargs.items():
                if spec is None:
                    # A layer removed this limit (``name: null``): recorded, not judged.
                    merged.pop(name, None)
                    removed.add(name)
                    if layers is not None:
                        layers.setdefault(name, []).append(None)
                    continue
                elif isinstance(spec, MeasurementLimitConfig):
                    merged[name] = spec
                    removed.discard(name)
                else:
                    # Inline decorator passed a raw dict — Pydantic validates.
                    merged[name] = marker_limit(spec, item.nodeid, name)
                    removed.discard(name)
                if layers is not None:
                    layers.setdefault(name, []).append(merged[name])
    return merged, removed


def characteristic_connections(
    item: pytest.Item, fixture: FixtureDefinition
) -> list[FixtureConnection]:
    """The connections *item*'s characteristics lead to on *fixture* (one site's), before the
    test runs; none when they can't be resolved, which the step itself reports."""
    spec = item.config.stash.get(_SPEC_KEY, None)
    try:
        characteristics = _scope_characteristics(item, limits_of(item)[0])
        if not characteristics:
            return []
        if spec is None:
            chosen = select_part(item.config)
            if chosen is None:
                return []
            spec = item.config.stash[_SPEC_KEY] = SimpleNamespace(part=load_part(chosen[0]))
        return resolve_test_connections(characteristics, None, spec, fixture)[0]
    except (ConfigError, ConnectionResolutionError, ValidationError, pytest.UsageError):
        return []


def warn_of_shared_loops(session: pytest.Session) -> None:
    """Before anything is powered: name the steps whose loop would visit pins of several
    characteristics only because their limits do, as limits at the top of a sequence make every
    step's. A check in such a loop stops the step (:func:`run_scope._refuse_another_pin`). A
    test may handle it, so this is a warning, and stating ``characteristics:`` or
    ``connections:`` on the step answers it.
    """
    config = session.config
    fixture, chosen = load_chosen_fixture(config), select_part(config)
    if fixture is None or chosen is None:
        return
    site = get_current_site_index()
    if site < len(fixture.sites):
        fixture = fixture.model_copy(update={"connections": fixture.site_connections(site)})
    spec = SimpleNamespace(part=load_part(chosen[0]))
    steps: dict[str, None] = {}
    named: dict[str, None] = {}
    for item in session.items:
        if any(
            next(iter(field_markers(item, f"testerkit_{key}")), None) is not None
            for key in ("characteristics", "connections")
        ):
            continue
        try:
            characteristics = _scope_characteristics(item, limits_of(item)[0])
            connections, owners = resolve_test_connections(characteristics, None, spec, fixture)
        except (ConfigError, ConnectionResolutionError, ValidationError):
            continue  # the step itself reports it
        found = dict.fromkeys(char for chars in owners.values() for char in chars)
        # A characteristic that is not at every connection has a pin that is not its own.
        partial = any(char not in chars for chars in owners.values() for char in found)
        if len({c.uut_pin or c.net for c in connections}) > 1 and partial:
            steps[item.nodeid.split("[")[0].rsplit("::", 1)[-1]] = None
            named.update(found)
    if steps:
        show_config_warning(
            f"{', '.join(steps)}: a loop over `context.connections` visits the pins of "
            f"{', '.join(named)}, because the step has limits on all of them. A check in that "
            "loop stops the step at a pin that is not its own. Fix: put each limit on the step "
            "that uses it. If the test loops over `context.connections.for_characteristic(...)`, "
            "list them in the step's `characteristics:` and this warning goes away.",
        )


@pytest.fixture(autouse=True)
def _reseat_current_run_scope(_run_scope: RunScope) -> None:
    """Re-install the session run scope into the ContextVar for every test.

    Pytester-based tests run an inner pytest session whose own teardown
    clears ``set_current_run_scope(None)`` — and because ContextVars are
    process-wide, that leaks into the outer session. Re-seating on every
    test keeps ``get_current_run_scope()`` correct regardless.
    """
    set_current_run_scope(_run_scope)


@pytest.fixture(autouse=True)
def _testerkit_reservation_failed(request: pytest.FixtureRequest, _run_scope: RunScope) -> None:
    """Raise the failed reservation of this test, once the run is open to record the step.

    A test whose reservation failed sets up nothing else: it is the only fixture of the test
    that runs besides the run's own.
    """
    failure = request.node.stash.get(RESERVATION_FAILURE, None)
    if failure is not None:
        del request.node.stash[RESERVATION_FAILURE]
        raise failure


@pytest.fixture(autouse=True)
def _route_cleanup(request: pytest.FixtureRequest) -> Iterator[None]:
    """Per-test cleanup for lazy-activated routes (pins[] pattern).

    Ensures all routes activated via RoutedProxy during a test are
    deactivated before the next test runs.
    """
    # Resolve the session route manager BEFORE the yield: requesting a
    # fixture during teardown is deprecated (PytestRemovedIn10Warning).
    # ``_route_manager`` is session-scoped, so this is a one-time create
    # and teardown reuses the same reference.
    rm = safe_get_session_fixture(request, "_route_manager")
    yield
    if rm is not None:
        rm.deactivate_all()


@pytest.fixture(autouse=True)
def _testerkit_push_params(request: pytest.FixtureRequest) -> Iterator[None]:
    """Merge parametrize params into ``context`` for this test.

    Source-agnostic: reads ``request.node.callspec.params`` so inline
    ``@pytest.mark.parametrize``, sequence/profile parametrize markers,
    and ``@pytest.fixture(params=...)`` all populate ``context`` the
    same way. Applies to every collected test.

    Also chains ``Context._prev`` to the previous parametrize case of
    the same ``(parent_node, method)`` so ``context.changed("vin")``
    picks up transitions across adjacent cases. The lookup is keyed by
    ``originalname`` on the parent node's stash, so two classes (or
    modules) that share a method name do not cross-contaminate.
    """
    ctx: Context = request.getfixturevalue("_testerkit_context")

    conditions = item_conditions(request.node)
    extras = {k: v for k, v in conditions.items() if not k.startswith("_")}
    if extras:
        ctx._set_given_params(extras, item_value_sources(request.node))

    # Publish to the session-scoped ContextVar so logger.measure can
    # stamp TestVector.params without going through the harness.
    set_active_vector_params(dict(ctx.params))

    parent = state_node(request.node)
    if parent is not None:
        prev_map = parent.stash.setdefault(_PREV_STASH_KEY, {})
        key = request.node.originalname
        prev = prev_map.get(key)
        if prev is not None:
            ctx._prev = prev
        memories = parent.stash.setdefault(_MEMORIES_KEY, {})
        memory = memories.setdefault(key, ChangeMemory())
        ctx._changes = request.node.stash[_MEMORY_KEY] = memory
        try:
            yield
        finally:
            # Store the most recent run's context so the next parametrize
            # case — or a @flaky retry of this same case — reads the
            # latest state via ``context.changed(...)``. On retry the
            # second attempt overwrites the first, which matches the
            # "compare against whatever just ran" semantics callers expect.
            # Store the PLAIN base (a snapshot), never ``ctx`` — that is the
            # scope-aware view, which forwards to whatever context is current,
            # so a stored view would read the NEXT case, not this one.
            prev_map[key] = get_current_context()
            set_active_vector_params({})
    else:
        try:
            yield
        finally:
            set_active_vector_params({})


@pytest.fixture(autouse=True)
def _testerkit_push_limits(
    request: pytest.FixtureRequest,
    _testerkit_push_params: None,
) -> Iterator[None]:
    """Merge ``testerkit_limits`` markers into typed configs and push them into state.

    Markers are attached to the item during collection from several
    sources, in merge order (later wins): inline
    ``@pytest.mark.testerkit_limits`` decorators → sequence → profile
    chain. So sequence and profile OVERRIDE inline, and profile wins
    overall. The names a sequence or profile states are pushed too: for
    those, its limit also replaces a ``limit=`` in the ``verify`` call.

    Each marker's kwargs is ``{measurement_name: <limit-spec>}``.
    Sequence/profile markers carry typed :class:`MeasurementLimitConfig`
    instances directly (Pydantic-validated at YAML load); inline
    decorators carry raw dicts which we coerce here. The merged
    ``dict[str, MeasurementLimitConfig]`` is pushed onto
    ``_active_limits_var`` along with the test's characteristic list
    (from ``testerkit_characteristics``, or derived from per-limit
    ``characteristic:`` values when the marker is absent), and
    resolution to a concrete :class:`Limit` happens at measurement
    time via :func:`sidecar.resolve_limit`.

    Active-char ambient default: when scope is **exactly one char**,
    that char is pushed onto the active-char ContextVar for the
    duration of the test, so existing single-char tests work without
    having to enter ``for_characteristic(...)`` explicitly. Multi-char
    scopes (``len(chars) >= 2``) leave the ambient None — those tests
    must use ``ctx.connections.for_characteristic(...)`` or
    ``verify(..., characteristic=...)`` to bind a char per measurement.
    """
    layers: dict[str, list[MeasurementLimitConfig | None]] = {}
    merged, removed = limits_of(request.node, layers)
    set_active_limits(merged)
    # A sequence step's or a profile's marker holds one entry for a name, its layers merged.
    for name, stated in request.node.stash.get(FILE_LAYERS, {}).items():
        layers.setdefault(name, []).extend(stated)
    set_limit_layers({name: tuple(stated) for name, stated in layers.items()})
    set_removed_limits(frozenset(removed))
    set_file_limits(request.node.stash.get(FILE_LIMITS, frozenset()))
    chars = _scope_characteristics(request.node, merged)
    set_active_test_characteristics(chars)
    # When scope is exactly one char, push it as the ambient active char
    # so verify() picks it up without needing an explicit iteration block.
    # Multi-char scopes leave active-char None until the iterator pushes
    # a per-connection / per-for_characteristic value.
    ambient_token = None
    if len(chars) == 1:
        of_a_limit = not _extract_characteristic_marker_ids(request.node)
        ambient_token = push_active_characteristic(chars[0], of_a_limit=of_a_limit)
    try:
        yield
    finally:
        if ambient_token is not None:
            reset_active_characteristic(ambient_token)
        set_active_limits({})
        set_removed_limits(frozenset())
        set_file_limits(frozenset())
        set_limit_layers({})
        set_active_test_characteristics([])


@pytest.fixture(autouse=True)
def _testerkit_resolve_connections(
    request: pytest.FixtureRequest,
    _testerkit_push_limits: None,
) -> Iterator[None]:
    """Build the test's :class:`ConnectionIterator` on ``ctx.connections``.

    Its loop visits the step's connections: the chars in scope from
    ``_active_test_characteristics_var`` (set by ``_testerkit_push_limits``)
    and ``testerkit_connections`` (explicit name list / channel selectors).
    The two compose: connections narrows the spec's pin set, and iteration
    follows the user-listed order. A name finds any connection of the site's
    fixture. When a step or marker lists connections or characteristics and
    the test, having passed, used none of their connections, warn.
    """
    from testerkit.execution._state import get_active_test_characteristics

    used = track_used_connections()
    request.node.stash[CALL_PASSED] = False
    test_chars = get_active_test_characteristics()
    conn_marker = next(iter(field_markers(request.node, "testerkit_connections")), None)

    connections: list[FixtureConnection] = []
    conn_to_chars: dict[str, list[str]] = {}
    no_fixture_for: list[str] = []
    if test_chars or conn_marker is not None:
        fixture_cfg = safe_get_session_fixture(request, "_testerkit_fixture_config")
        try:
            connections, conn_to_chars = resolve_test_connections(
                test_chars, conn_marker, get_active_part_context(), fixture_cfg
            )
        except ConnectionResolutionError as exc:
            raise pytest.UsageError(str(exc)) from exc
        if fixture_cfg is None and conn_marker is None:
            no_fixture_for = test_chars

    def resolve(connection: FixtureConnection) -> Any:
        roles = RunRoles(request.config)
        route_manager = safe_get_session_fixture(request, "_route_manager")
        from testerkit.pytest_plugin.hooks import reserve_looked_up  # cycle

        reserve_looked_up(request.node, connection, route_manager)
        return connection_instrument(connection, roles, route_manager)

    ctx: Context = request.getfixturevalue("_testerkit_context")
    iterator = ConnectionIterator(
        connections,
        conn_to_chars,
        no_fixture_for=no_fixture_for,
        characteristics=test_chars,
        resolve=resolve,
        fixture=lambda: safe_get_session_fixture(request, "_testerkit_fixture_config"),
    )
    ctx.connections = iterator

    try:
        yield
    except BaseException:
        iterator.cleanup()
        raise
    iterator.cleanup()
    if request.node.stash[CALL_PASSED]:
        _warn_unused_connections(request.node, connections, used)


def _warn_unused_connections(
    item: pytest.Item, connections: list[FixtureConnection], used: set[str]
) -> None:
    """A listed connection that nothing used is said, and changes no outcome (Y296). A limit
    that names a characteristic lists nothing."""
    if not connections or used & {connection.name for connection in connections}:
        return
    if next(iter(field_markers(item, "testerkit_connections")), None) is not None:
        names = ", ".join(connection.name for connection in connections)
        said = f"connections: [{names}], but the test used none of them"
    else:
        listed = _extract_characteristic_marker_ids(item)
        if not listed:
            return
        said = (
            f"characteristics: [{', '.join(listed)}], but the test used none of their connections"
        )
    show_config_warning(f"{item.nodeid}: The step lists {said}.")


def _resolve_unguarded(request: pytest.FixtureRequest, name: str) -> Any:
    with requests_unguarded(request.config):
        return request.getfixturevalue(name)


@pytest.fixture(autouse=True)
def _testerkit_apply_mocks(request: pytest.FixtureRequest) -> Iterator[None]:
    """Install mocks declared via ``testerkit_mocks`` markers.

    The marker payload is a list of :class:`MockEntry` (sequence / profile
    cascade) or raw dicts (inline decorators). Each entry carries
    ``target: <fixture>.<attr>`` plus any kwargs accepted by
    :func:`unittest.mock.patch.object` — ``return_value``,
    ``side_effect``, ``wraps``, ``spec``, ``spec_set``, ``autospec``,
    ``new_callable``, etc. All keys except ``target`` are forwarded
    verbatim, so the surface tracks the stdlib's ``mock`` documentation.
    Pydantic validates target shape and required fields at YAML load
    (sequence / profile) and at marker decode time (inline). Stacking
    multiple markers concatenates their lists; later entries with the
    same target overwrite earlier ones (file → class → test → profile).
    To suppress inline mocks session-wide, declare a profile with
    ``mocks: []`` instead — that's the cascade-aware override.
    """
    # Walk listchain root-to-leaf so more-specific markers' entries
    # overwrite earlier ones (by target) in ``by_target`` below. Within
    # a node, ``own_markers`` preserves insertion order.
    by_target: dict[str, MockEntry] = {}
    replaced = request.node.stash.get(REPLACED_MARKS, {}).get("testerkit_mocks")
    markers = (
        replaced
        if replaced is not None
        else [m for node in request.node.listchain() for m in node.own_markers]
    )
    for marker in markers:
        if marker.name != "testerkit_mocks":
            continue
        try:
            entries = mock_entries(marker)
        except ValueError as exc:
            raise pytest.UsageError(str(exc)) from exc
        for entry in entries:
            by_target[entry.target] = entry

    if not by_target:
        yield
        return

    install_mocks(
        by_target,
        resolve_fixture=lambda name: _resolve_unguarded(request, name),
        register_cleanup=request.addfinalizer,
        fixture_lookup_error=pytest.FixtureLookupError,
    )

    yield


# Pytest finds autouse fixtures by inspecting the plugin module's
# namespace. ``__init__.py`` imports the names below; this ``__all__``
# tells ruff they're intentional re-exports rather than dead imports.
__all__ = [
    "_testerkit_apply_mocks",
    "_testerkit_push_limits",
    "_testerkit_push_params",
    "_testerkit_resolve_connections",
    "_reseat_current_run_scope",
    "_route_cleanup",
    "_testerkit_reservation_failed",
]
