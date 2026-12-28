"""What a test reserves before it starts, and the checks that keep that rule honest.

A test takes instruments and switch channels as arguments. Everything its step takes (every
sweep value and retry) is reserved before the first one's setup fixtures run, all together,
waiting for other sites without limit, and given back after the last one's teardown has
finished. Nothing is waited for inside a test.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

import pytest

from testerkit.data._process import site_count
from testerkit.execution._state import get_current_site_index, get_registered_instrument_roles
from testerkit.execution.sites import (
    detect_shared_instruments,
    resolve_fixture_sites,
    roles_sharing_resources,
)
from testerkit.instruments.pool import InstrumentPool
from testerkit.models.station import StationInstrumentConfig
from testerkit.models.test_config import FixtureConnection, FixtureDefinition, is_switch
from testerkit.pytest_plugin.helpers import (
    STEP_ROLES_KEY,
    load_chosen_fixture,
    load_run_station,
)
from testerkit.pytest_plugin.pytest_internals import (
    is_projects_own,
    long_lived_fixtures_taking,
    request_gets_testerkits,
    testerkit_fixtures,
)
from testerkit.pytest_plugin.run_instruments import (
    WIRING_FIXTURES,
    bare_connections,
    fixturenames,
    item_connections,
    item_roles,
)

# The fixtures that reach any instrument by name at run time: nothing to reserve in advance.
UNNAMED_ACCESS = ("instrument", "instruments")
# The scopes of a user's fixture that outlives any class, so no hold of TesterKit's can cover it.
LONG_LIVED_SCOPES = ("module", "package", "session")


@dataclass(frozen=True)
class Take:
    """What a test takes: instruments, whole switches, and switch channels."""

    roles: frozenset[str] = frozenset()
    switches: frozenset[str] = frozenset()
    channels: frozenset[tuple[str, str]] = frozenset()

    def __or__(self, other: Take) -> Take:
        return Take(
            self.roles | other.roles,
            self.switches | other.switches,
            self.channels | other.channels,
        )

    def __bool__(self) -> bool:
        return bool(self.roles or self.switches or self.channels)

    def covers(self, other: Take) -> bool:
        """True when everything *other* takes is taken here too."""
        return (
            other.roles <= self.roles
            and other.switches <= self.switches
            and other.channels <= self.channels
        )

    @property
    def named_roles(self) -> frozenset[str]:
        """Every role the test reserves: instruments, whole switches and routed switches."""
        return self.roles | self.switches | {role for role, _ in self.channels}


@dataclass(frozen=True)
class _Wiring:
    """The run's site wiring a take reads: its connections and which roles are switches."""

    fixture: FixtureDefinition | None
    connections: dict[str, FixtureConnection]
    switch_roles: frozenset[str]
    # The roles whose instrument another site reaches too (empty outside a multi-site site).
    shared: frozenset[str] = frozenset()
    # Each station role's resource name, for a role the pool has no record of yet.
    resources: Mapping[str, str] = field(default_factory=dict)


_WIRING_KEY: pytest.StashKey[_Wiring] = pytest.StashKey()

# A reservation that failed: raised by the first fixture after the run's, where the step
# can be recorded; no other fixture of the test runs.
RESERVATION_FAILURE: pytest.StashKey[Exception] = pytest.StashKey()
RESERVATION_FAILED_FIXTURE = "_testerkit_reservation_failed"


def shared_roles(
    fixture: FixtureDefinition, station_instruments: Mapping[str, StationInstrumentConfig]
) -> frozenset[str]:
    """The roles two sites of *fixture* share: by role name, or by naming one resource."""
    sites = resolve_fixture_sites(fixture)
    return frozenset(
        detect_shared_instruments(sites) | roles_sharing_resources(sites, station_instruments)
    )


def _wiring(config: pytest.Config) -> _Wiring:
    """This run's site wiring, read once."""
    cached = config.stash.get(_WIRING_KEY, None)
    if cached is not None:
        return cached
    wiring = site_wiring(config, get_current_site_index())
    config.stash[_WIRING_KEY] = wiring
    return wiring


def site_wiring(config: pytest.Config, site: int) -> _Wiring:
    """The wiring of fixture site *site* (the whole fixture when it has no sites)."""
    station = load_run_station(config)
    fixture = load_chosen_fixture(config)
    switch_roles = frozenset(
        role
        for role, inst in (station.instruments if station is not None else {}).items()
        if is_switch(role, inst, fixture)
    )
    connections: dict[str, FixtureConnection] = {}
    shared: frozenset[str] = frozenset()
    if fixture is not None:
        if station is not None and site_count() > 1:
            shared = shared_roles(fixture, station.instruments)
        connections = fixture.connections
        if fixture.sites and site < len(fixture.sites):
            connections = fixture.site_connections(site)
            fixture = fixture.model_copy(update={"connections": connections, "sites": []})
    resources = {
        role: inst.resource_name
        for role, inst in (station.instruments if station is not None else {}).items()
        if inst.resource_name
    }
    return _Wiring(fixture, connections, switch_roles, shared, resources)


@contextmanager
def wired_as_site(config: pytest.Config, site: int) -> Iterator[_Wiring]:
    """Read every take inside as fixture site *site* would, then put the run's own back."""
    previous = config.stash.get(_WIRING_KEY, None)
    wiring = config.stash[_WIRING_KEY] = site_wiring(config, site)
    try:
        yield wiring
    finally:
        if previous is None:
            del config.stash[_WIRING_KEY]
        else:
            config.stash[_WIRING_KEY] = previous


def _connection_take(
    connections: Iterable[FixtureConnection],
) -> tuple[set[str], set[tuple[str, str]]]:
    """The instrument roles and switch channels of *connections* (never a whole switch)."""
    roles: set[str] = set()
    channels: set[tuple[str, str]] = set()
    for connection in connections:
        roles.add(connection.instrument_role)
        if connection.route is not None:
            channels |= {(connection.route.switch_role, ch) for ch in connection.route.channels}
    return roles, channels


def item_take(item: pytest.Item) -> Take:
    """What *item* takes, through its whole fixture closure.

    * a role argument: that instrument, and a switch role is the whole switch; an instrument
      with only one connection also takes the channels of its route;
    * ``testerkit_connections``: the instruments and switch channels of the connections it names;
    * ``pins``, ``routes``, ``fixture_manager``: those of all the site's connections, and
      never the rest of the switch.
    """
    wiring = _wiring(item.config)
    roles = set(item_roles(item))
    more_roles, channels = _connection_take(
        item_connections(item, wiring.fixture, wiring.connections)
    )
    roles |= more_roles
    switches = roles & wiring.switch_roles
    return Take(frozenset(roles - switches), frozenset(switches), frozenset(channels))


def class_fixture_take(item: pytest.Item) -> Take:
    """What the ``scope="class"`` fixtures of yours that *item* uses take: the instruments they
    request (a switch role is the whole switch), and every connection of the site for ``pins``,
    ``routes`` and ``fixture_manager``."""
    wiring = _wiring(item.config)
    roles: set[str] = set()
    channels: set[tuple[str, str]] = set()
    for _, _, taken in long_lived_takes(item, ("class",)):
        roles |= taken - WIRING_FIXTURES
        if taken & WIRING_FIXTURES:
            more_roles, more_channels = _connection_take(wiring.connections.values())
            roles |= more_roles
            channels |= more_channels
    channels |= _connection_take(bare_connections(roles, wiring.connections).values())[1]
    switches = roles & wiring.switch_roles
    return Take(frozenset(roles - switches), frozenset(switches), frozenset(channels))


def whole_from_the_start(take: Take, inside: Sequence[pytest.Item]) -> Take:
    """*take*, held over the tests *inside*, with each switch whole that it keeps channels of
    and one of those tests takes whole.

    A hold that kept only its channels while a test in it waited for the whole switch would let
    two runs that each keep one channel wait for each other for ever.
    """
    if not take.channels:
        return take
    wiring = _wiring(inside[0].config)

    def resource(role: str) -> str:
        return wiring.resources.get(role, role)

    kept = {resource(switch) for switch, _ in take.channels}
    whole = {s for item in inside for s in item_take(item).switches if resource(s) in kept}
    return take | Take(switches=frozenset(whole))


def unnamed_access_message(shared: Iterable[str], tests: Iterable[tuple[str, str]]) -> str:
    """The refusal of a run whose sites share instruments while a test takes ``instrument`` or
    ``instruments``: every such test, the shared roles and the fix."""
    listed = "\n".join(f"  {nodeid}  (takes `{name}`)" for nodeid, name in tests)
    return (
        f"Cannot start the run: the sites share the instruments {', '.join(sorted(shared))}, "
        "and these tests take `instrument` or `instruments`:\n"
        f"{listed}\n"
        "A test reserves the shared instruments it takes as arguments before it starts. "
        "`instrument` and `instruments` reach any instrument by name while the test runs, so "
        "they cannot be reserved in advance.\n"
        "Fix: take the instruments the test uses by name, for example `def test_x(dmm, psu):`."
    )


def unnamed_access(items: Iterable[pytest.Item]) -> list[tuple[str, str]]:
    """The selected tests that take ``instrument`` or ``instruments``, as (node id, fixture)."""
    found: list[tuple[str, str]] = []
    for item in items:
        names = testerkit_fixtures(item, UNNAMED_ACCESS)
        for name in UNNAMED_ACCESS:
            if name in names:
                found.append((item.nodeid, name))
    return found


def long_lived_takes(
    item: pytest.Item,
    scopes: Collection[str],
    roles: Collection[str] | None = None,
) -> list[tuple[str, str, frozenset[str]]]:
    """The user's fixtures of *item* in one of *scopes* that take an instrument.

    Returns ``(fixture, scope, what it takes)``: a fixture takes an instrument when it requests
    a role, ``pins``, ``routes`` or ``fixture_manager``, itself or through other fixtures.
    TesterKit's own fixtures (the role fixtures among them) never count by themselves.
    *roles* defaults to the run's registered roles.
    """
    if not isinstance(item, pytest.Function):
        return []
    roles = get_registered_instrument_roles() if roles is None else roles
    wiring = {name for name in WIRING_FIXTURES if not is_projects_own(item, name)}
    return long_lived_fixtures_taking(item, set(roles) | wiring, scopes)


def _shared_taken(
    taken: frozenset[str], shared: Collection[str], site_roles: Collection[str]
) -> list[str]:
    """The shared instruments a fixture that takes *taken* reaches: the roles it names, and
    for ``pins`` / ``routes`` / ``fixture_manager`` every role the sites' connections use."""
    reached = set(taken - WIRING_FIXTURES)
    if taken & WIRING_FIXTURES:
        reached |= set(site_roles)
    return sorted(reached & set(shared))


def long_lived_access(
    items: Iterable[pytest.Item],
    shared: Collection[str],
    roles: Collection[str],
    site_roles: Collection[str],
) -> list[tuple[str, str, list[str], list[str]]]:
    """The user's ``module``, ``package`` and ``session`` fixtures of the selected tests that
    take a shared instrument: ``(fixture, scope, shared instruments, node ids of the tests)``."""
    found: dict[tuple[str, str], tuple[list[str], list[str]]] = {}
    for item in items:
        for name, scope, taken in long_lived_takes(item, LONG_LIVED_SCOPES, roles):
            reached = _shared_taken(taken, shared, site_roles)
            if reached:
                found.setdefault((name, scope), (reached, []))[1].append(item.nodeid)
    return [(name, scope, reached, tests) for (name, scope), (reached, tests) in found.items()]


def _tests_phrase(tests: list[str]) -> str:
    shown = ", ".join(tests[:3])
    more = f" and {len(tests) - 3} more" if len(tests) > 3 else ""
    return f"used by {len(tests)} test{'s' if len(tests) != 1 else ''}: {shown}{more}"


def long_lived_message(
    shared: Iterable[str], fixtures: Iterable[tuple[str, str, list[str], list[str]]]
) -> str:
    """The refusal of a run whose sites share instruments while a ``module``, ``package`` or
    ``session`` fixture of the user's takes one: every such fixture, its scope, the shared
    instruments it takes, the tests that use it and the fix."""
    listed = "\n".join(
        f"  {name}  ({scope}-scoped fixture, takes {', '.join(f'`{r}`' for r in reached)}; "
        f"{_tests_phrase(tests)})"
        for name, scope, reached, tests in fixtures
    )
    return (
        f"Cannot start the run: the sites share the instruments {', '.join(sorted(shared))}, "
        "and these fixtures take them but live longer than a class:\n"
        f"{listed}\n"
        "A fixture that holds a shared instrument between tests lets another site change the "
        "instrument, and the next test would measure wrongly with no warning. TesterKit holds "
        "the instruments of a class for as long as its class-scoped fixtures live, but not "
        "across a module or the whole session.\n"
        'Fix: give the fixture `scope="class"` and use it from a test class, or set it up in '
        "each test (the default function scope)."
    )


def refuse_unnamed_access(
    session: pytest.Session,
    shared: Iterable[str],
    *,
    roles: Collection[str] = (),
    site_roles: Collection[str] = (),
) -> None:
    """Stop the run before any site starts when sites share an instrument and a selected test
    takes ``instrument`` or ``instruments``, or uses a ``module``, ``package`` or ``session``
    fixture of the user's that takes it. Both refusals are reported together. Single-site runs
    share nothing and are unaffected.

    *roles* are the station's roles; *site_roles* every role the sites' connections use.
    """
    shared = set(shared)
    if not shared:
        return
    messages: list[str] = []
    found = unnamed_access(session.items)
    if found:
        messages.append(unnamed_access_message(shared, found))
    long_lived = long_lived_access(session.items, shared, roles, site_roles)
    if long_lived:
        messages.append(long_lived_message(shared, long_lived))
    if messages:
        pytest.exit("\n\n".join(messages), returncode=pytest.ExitCode.USAGE_ERROR)


@dataclass(frozen=True)
class _Guard:
    """What the running test may reach: checked on every fixture request while it runs.

    Only what could not be seen in advance is refused: a request for something outside the
    test's own fixture closure (and its re-pointed and mocked roles), that the test did not
    reserve. What it holds is compared by resource and channel, not by role name.
    """

    pool: InstrumentPool
    shared: frozenset[str]
    visible: frozenset[str]
    repointed: dict[str, str]
    connections: dict[str, FixtureConnection]
    test: str
    resources: Mapping[str, str]
    item: pytest.Item | None = None
    # The names of TesterKit's that the test's own fixtures hide, so it reserved nothing for them.
    hidden: frozenset[str] = frozenset()


# The guard of the test running now, by the pytest session it belongs to.
_active: dict[pytest.Config, _Guard] = {}
_original_getfixturevalue = pytest.FixtureRequest.getfixturevalue
_installed_by: pytest.Config | None = None
_UNRESERVED = (
    "is shared with the other sites, and this test did not take it as an argument, so it is "
    "not reserved."
)


def _advice(name: str, test: str) -> str:
    return f"Fix: add `{name}` to the test's arguments (`def {test}(..., {name}):`)."


def _unreserved_by(guard: _Guard, connection: FixtureConnection) -> list[str]:
    """The shared roles *connection* reaches that the running test has not reserved: its
    instrument, and its switch unless the whole switch or every one of its channels is."""
    missing: list[str] = []
    if connection.instrument_role in guard.shared and not guard.pool.holds_resource(
        connection.instrument_role, guard.resources.get(connection.instrument_role)
    ):
        missing.append(connection.instrument_role)
    route = connection.route
    if (
        route is not None
        and route.switch_role in guard.shared
        and not guard.pool.holds_resource(route.switch_role, guard.resources.get(route.switch_role))
        and not all(guard.pool.holds_channel(route.switch_role, ch) for ch in route.channels)
    ):
        missing.append(route.switch_role)
    return missing


def _check_request(guard: _Guard, argname: str, request: Any = None) -> None:
    """Fail at once when a request would reach a shared instrument or route the test did not
    reserve before it started, or TesterKit's fixture from inside one of the project's own
    that hid it."""
    if argname in guard.hidden and guard.item is not None:
        if request_gets_testerkits(request, guard.item, argname):
            pytest.fail(
                f"Your fixture `{argname}` asks for TesterKit's `{argname}` in a way that cannot "
                "be seen before the test starts, so what the test uses is not reserved.\n"
                f"Fix: take it as an argument: `def {argname}({argname}):`.",
                pytrace=False,
            )
    if not guard.shared:
        return
    if argname in guard.visible:
        return  # in the test's own closure: reserved before it started
    named = argname in (*UNNAMED_ACCESS, *WIRING_FIXTURES)
    if named and guard.item is not None and is_projects_own(guard.item, argname):
        return
    if argname in UNNAMED_ACCESS:
        pytest.fail(
            f"`{argname}` cannot be requested while the test runs: the sites share "
            f"{', '.join(sorted(guard.shared))}, and what the test uses must be reserved before "
            "it starts.\nFix: take the instruments the test uses by name, for example "
            "`def test_x(dmm, psu):`.",
            pytrace=False,
        )
    if argname in WIRING_FIXTURES:
        for connection in guard.connections.values():
            for role in _unreserved_by(guard, connection):
                pytest.fail(
                    f"`{argname}` reaches the site's connections, which use `{role}`, "
                    f"shared with the other sites; this test did not take `{argname}` as an "
                    f"argument, so `{role}` is not reserved.\n"
                    f"{_advice(argname, guard.test)}",
                    pytrace=False,
                )
        return
    target = guard.repointed.get(argname, argname)
    if target in guard.shared and not guard.pool.holds_resource(
        target, guard.resources.get(target)
    ):
        pytest.fail(f"`{target}` {_UNRESERVED}\n{_advice(target, guard.test)}", pytrace=False)


def _guarded_getfixturevalue(self: pytest.FixtureRequest, argname: str) -> Any:
    guard = _active.get(self.config)
    if guard is not None:
        _check_request(guard, argname, self)
    return _original_getfixturevalue(self, argname)


def _uninstall() -> None:
    global _installed_by  # noqa: PLW0603
    pytest.FixtureRequest.getfixturevalue = _original_getfixturevalue  # type: ignore[method-assign]
    _installed_by = None


def guard_role_requests(item: pytest.Item, pool: InstrumentPool) -> None:
    """Make a request for a shared instrument or route the test did not reserve fail at once,
    until :func:`release_role_requests`. So does one for a wiring fixture of TesterKit's from
    inside the project's own of that name, when the test was counted as not using TesterKit's.

    Every fixture request of the test's own session is checked, the test's, a fixture's and a
    late ``request.getfixturevalue``. Only what could not be seen in advance is refused: not the
    test's own fixture closure (a re-pointed role is judged by its target).
    What the test holds is compared by resource and channel. Those refusals are for a site of a
    run whose sites share instruments; there ``instrument`` and ``instruments`` fail too: they
    reach any instrument by name, so they cannot be reserved in advance.
    """
    global _installed_by  # noqa: PLW0603
    wiring = _wiring(item.config)
    visible = set(fixturenames(item))
    hidden = frozenset(
        name
        for name in visible.intersection((*UNNAMED_ACCESS, *WIRING_FIXTURES))
        if is_projects_own(item, name)
    )
    if not wiring.shared and not hidden:
        return
    if _installed_by is None:
        pytest.FixtureRequest.getfixturevalue = _guarded_getfixturevalue  # type: ignore[method-assign]
        _installed_by = item.config
        item.config.add_cleanup(_uninstall)
    repointed = dict(item.stash.get(STEP_ROLES_KEY, {}))
    _active[item.config] = _Guard(
        pool=pool,
        shared=wiring.shared,
        visible=frozenset(visible),
        repointed=repointed,
        connections=wiring.connections,
        test=item.name,
        item=item,
        resources=wiring.resources,
        hidden=hidden,
    )


@contextmanager
def requests_unguarded(config: pytest.Config) -> Iterator[None]:
    """Let TesterKit's own requests through: the roles a ``testerkit_mocks`` marker patches are
    resolved for the test before it runs, not asked for by it."""
    guard = _active.pop(config, None)
    try:
        yield
    finally:
        if guard is not None:
            _active[config] = guard


def release_role_requests(config: pytest.Config) -> None:
    """Stop checking fixture requests of *config*'s session (the test is over)."""
    _active.pop(config, None)
