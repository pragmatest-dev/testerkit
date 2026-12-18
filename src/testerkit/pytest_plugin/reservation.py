"""What a test reserves before it starts, and the checks that keep that rule honest.

A test takes instruments and switch channels as arguments. Everything it takes is reserved
before its setup fixtures run and given back after its teardown has finished, in one fixed
order, waiting for other sites without limit. Nothing is waited for inside a test.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

import pytest

from testerkit.execution._state import get_current_site_index
from testerkit.instruments.pool import served_roles
from testerkit.models.enums import InstrumentType
from testerkit.models.test_config import FixtureConnection, FixtureDefinition
from testerkit.pytest_plugin.helpers import load_chosen_fixture, load_run_station
from testerkit.pytest_plugin.run_instruments import fixturenames, item_connections, item_roles

# The fixtures that reach any instrument by name at run time: nothing to reserve in advance.
UNNAMED_ACCESS = ("instrument", "instruments")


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


_WIRING_KEY: pytest.StashKey[_Wiring] = pytest.StashKey()

# A reservation that failed before the run was open: raised once the run's fixtures exist, so
# the step still gets its record.
RESERVATION_FAILURE: pytest.StashKey[Exception] = pytest.StashKey()


def _wiring(config: pytest.Config) -> _Wiring:
    """This run's site wiring, read once."""
    cached = config.stash.get(_WIRING_KEY, None)
    if cached is not None:
        return cached
    station = load_run_station(config)
    switch_roles = frozenset(
        role
        for role, inst in (station.instruments if station is not None else {}).items()
        if inst.type == InstrumentType.SWITCH
    )
    fixture = load_chosen_fixture(config)
    connections: dict[str, FixtureConnection] = {}
    if fixture is not None:
        connections = fixture.connections
        site = get_current_site_index()
        if fixture.sites and site < len(fixture.sites):
            connections = fixture.site_connections(site)
            fixture = fixture.model_copy(update={"connections": connections, "sites": []})
    wiring = _Wiring(fixture, connections, switch_roles)
    config.stash[_WIRING_KEY] = wiring
    return wiring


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

    * a role argument: that instrument, and a switch role is the whole switch;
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
        names = set(fixturenames(item))
        for name in UNNAMED_ACCESS:
            if name in names:
                found.append((item.nodeid, name))
    return found


def refuse_unnamed_access(session: pytest.Session, shared: Iterable[str]) -> None:
    """Stop the run before any site starts when sites share an instrument and a selected test
    takes ``instrument`` or ``instruments``. Single-site runs share nothing and are unaffected."""
    shared = set(shared)
    if not shared:
        return
    found = unnamed_access(session.items)
    if found:
        pytest.exit(unnamed_access_message(shared, found), returncode=pytest.ExitCode.USAGE_ERROR)


def guard_role_requests(item: pytest.Item, taken: frozenset[str]) -> None:
    """Make ``request.getfixturevalue`` of a shared role the test did not take fail at once.

    The test cannot be seen asking for it in advance, so nothing is reserved for it: using it
    would run unprotected beside the other sites. ``instrument`` and ``instruments`` fail the
    same way. Only a run whose sites share instruments is guarded.
    """
    shared = served_roles()
    request: Any = getattr(item, "_request", None)
    if not shared or request is None:
        return
    original: Callable[[str], Any] = getattr(
        request.getfixturevalue, "__wrapped__", request.getfixturevalue
    )

    def guarded(argname: str) -> Any:
        if argname in UNNAMED_ACCESS:
            pytest.fail(
                f"`{argname}` cannot be requested while the test runs: the sites share "
                f"{', '.join(sorted(shared))}, and what the test uses must be reserved before "
                "it starts.\nFix: take the instruments the test uses by name, for example "
                "`def test_x(dmm, psu):`.",
                pytrace=False,
            )
        if argname in shared and argname not in taken:
            pytest.fail(
                f"`{argname}` is shared with the other sites, and this test did not take it "
                "as an argument, so it is not reserved.\n"
                f"Fix: add `{argname}` to the test's arguments "
                f"(`def {item.name}(..., {argname}):`).",
                pytrace=False,
            )
        return original(argname)

    guarded.__wrapped__ = original  # type: ignore[attr-defined]
    request.getfixturevalue = guarded
