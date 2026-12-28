"""Who may make room for a route (Y344), and when a route opens (Y343).

One table, run against the route manager with a switch that only notes what it was asked.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import pytest

from testerkit.instruments.route_manager import (
    FixtureOwner,
    RouteConflictError,
    RouteManager,
    enter_fixture,
    leave_fixture,
)
from testerkit.models.test_config import FixtureConnection, SwitchRoute

# What the route that is needed next shares with the closed one (dmm channel 1, relay "1").
NEEDED = {
    "channel": ("dmm", "1", ["2"]),  # the instrument channel
    "relay": ("dmm", "2", ["1", "3"]),  # a switch channel
    "both": ("dmm", "1", ["1", "5"]),
    "nothing": ("dmm", "2", ["6"]),
    "psu-relay": ("psu", "1", ["1", "4"]),  # another instrument, a shared switch channel
    "psu": ("psu", "1", ["7"]),
}

# closed by, needed by, then for each of NEEDED in order: "swap" (the closed one opens, then
# the needed one closes), "keep" (the needed one closes beside it) or "error" (nothing switches).
MINE = "swap error swap keep error keep"
NOT_MINE = "error error error keep error keep"
TABLE = [
    *((c, n, MINE) for c in ("test", "function") for n in ("same", "narrower", "routes", "driver")),
    *((c, n, MINE) for c in ("class", "module", "session") for n in ("same", "routes", "driver")),
    *((c, "narrower", NOT_MINE) for c in ("class", "module", "session")),
    *((c, n, NOT_MINE) for c in ("routes", "driver") for n in ("same", "routes", "driver")),
]
ROWS = [
    pytest.param(closer, needer, share, expected, id=f"{closer}-{needer}-{share}")
    for closer, needer, cells in TABLE
    for share, expected in zip(NEEDED, cells.split(), strict=True)
]


class _Switch:
    def __init__(self) -> None:
        self.log: list[tuple[str, str]] = []

    def close_channels(self, channels: list[str]) -> None:
        self.log.append(("close", ",".join(channels)))

    def open_channels(self, channels: list[str]) -> None:
        self.log.append(("open", ",".join(channels)))

    def open_all(self) -> None:
        self.log.append(("open", "all"))


def _connection(name: str, role: str, channel: str, relays: list[str], pin: str = ""):
    return FixtureConnection(
        name=name,
        uut_pin=pin or name.upper(),
        instrument_role=role,
        instrument_channel=channel,
        route=SwitchRoute(switch_role="scanner", channels=relays),
    )


def _bench(needed: str = "channel") -> tuple[RouteManager, _Switch]:
    switch = _Switch()
    connections = {
        "first": _connection("first", "dmm", "1", ["1"]),
        "next": _connection("next", *NEEDED[needed]),
    }
    return RouteManager(connections, {"scanner": switch}), switch


@contextmanager
def _in(owner: FixtureOwner | None) -> Iterator[None]:
    """While the fixture *owner* is set up or cleaned up; ``None``: in the test."""
    if owner is not None:
        enter_fixture(owner)
    try:
        yield
    finally:
        if owner is not None:
            leave_fixture(owner)


def _by(how: str, router: RouteManager, switch: _Switch, name: str) -> None:
    """Close *name*'s route: by a call, with ``routes`` or with the switch's driver."""
    route = router._connections[name].route
    assert route is not None
    if how == "routes":
        router.activate(name)
    elif how == "driver":
        router.closing_by_hand("scanner", set(route.channels))  # as the proxy does it
        switch.close_channels(route.channels)
    else:
        with router.using(router._connections[name].instrument_role, router._connections[name]):
            pass


@pytest.mark.parametrize(("closer", "needer", "share", "expected"), ROWS)
def test_making_room(closer: str, needer: str, share: str, expected: str) -> None:
    router, switch = _bench(share)
    wider = FixtureOwner("supply") if closer in ("class", "module", "session") else None
    with _in(wider):
        _by(closer, router, switch, "first")
    switch.log.clear()
    relays = ",".join(NEEDED[share][2])

    with _in(None if needer == "narrower" else wider):
        if expected == "error":
            who = "by the fixture `supply`" if wider else "by this test"
            with pytest.raises(RouteConflictError, match=who):
                _by(needer, router, switch, "next")
            assert switch.log == []
            return
        _by(needer, router, switch, "next")
    opened = [("open", "1")] if expected == "swap" else []
    assert switch.log == [*opened, ("close", relays)]


@pytest.mark.parametrize("how", ["call", "routes", "driver"])
def test_what_an_owner_closed_opens_when_it_is_done(how: str) -> None:
    router, switch = _bench("nothing")
    supply = FixtureOwner("supply")
    with _in(supply):
        _by(how, router, switch, "first")
    with pytest.raises(RuntimeError):
        _by(how, router, switch, "next")
        raise RuntimeError("the test fails")
    switch.log.clear()

    router.owner_done(None)  # the test's cleanup has run
    assert switch.log == [("open", "6")]
    router.owner_done(supply)  # and now the fixture's
    assert switch.log == [("open", "6"), ("open", "1")]
    assert not router.active_routes


def test_a_driver_opening_marks_the_route_open() -> None:
    router, switch = _bench()
    _by("call", router, switch, "first")
    router.opened_by_hand("scanner", None)  # ``open_all``
    switch.log.clear()
    _by("call", router, switch, "first")
    assert switch.log == [("close", "1")]


def test_one_driver_call_may_not_join_two_routes() -> None:
    router, switch = _bench()
    with pytest.raises(RouteConflictError, match="one route at a time"):
        router.closing_by_hand("scanner", {"1", "2"})
    # The fix, followed: one route, opened before the next.
    for name, relay in (("first", "1"), ("next", "2")):
        _by("driver", router, switch, name)
        router.opened_by_hand("scanner", {relay})


def test_the_fix_for_a_driver_close_is_safe_to_follow() -> None:
    router, switch = _bench()
    _by("driver", router, switch, "first")
    with pytest.raises(RouteConflictError, match=r"`scanner.open_channels\(\['1'\]\)`"):
        _by("call", router, switch, "next")
    switch.open_channels(["1"])
    router.opened_by_hand("scanner", {"1"})
    _by("call", router, switch, "next")


def test_the_fix_for_a_routes_close_is_safe_to_follow() -> None:
    router, switch = _bench()
    router.activate("first")
    with pytest.raises(RouteConflictError, match=r'`routes.deactivate\("first"\)`'):
        _by("call", router, switch, "next")
    router.deactivate("first")
    _by("call", router, switch, "next")


@pytest.mark.parametrize("wider", [False, True], ids=["test", "fixture"])
def test_the_fix_for_a_call_that_closed_it_is_safe_to_follow(wider: bool) -> None:
    router, switch = _bench("channel" if wider else "relay")
    owner = FixtureOwner("supply") if wider else None
    with _in(owner):
        _by("call", router, switch, "first")
    with pytest.raises(RouteConflictError, match=r'inside `with routes.for_pin\("FIRST"\):`'):
        _by("call", router, switch, "next")
    # "make its calls inside the block", where the message says.
    with _in(owner), router.for_pin("FIRST"):
        _by("call", router, switch, "first")
    _by("call", router, switch, "next")
    relays = "2" if wider else "1,3"
    assert switch.log[-2:] == [("open", "1"), ("close", relays)]


def test_a_routes_block_opens_only_what_it_closed() -> None:
    router, switch = _bench()
    supply = FixtureOwner("supply")
    with _in(supply):
        _by("call", router, switch, "first")
    with router.for_pin("FIRST"):
        pass
    assert switch.log == [("close", "1")]
    router.owner_done(supply)
