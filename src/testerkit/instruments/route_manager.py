"""Route manager for switched signal routing.

Manages the lifecycle of switch routes: the routed instrument's reservation,
per-channel ownership across processes, the per-switch command gate,
channel closure, settling time, conflict detection, and orderly teardown.

A route is closed in two ways. **The call to an instrument closes its route**
(:meth:`RouteManager.using`, asked by the instrument proxy before every use). Or it is
closed **by hand**, with ``routes`` or through the switch's driver.

Every closed route has an owner: the fixture wider than a test that was being set up or
cleaned up when it closed, else the test. To make room for a route, TesterKit opens only
a route that the same owner closed automatically for the same instrument channel. Any
other closed route in the way is an error, and nothing switches (Y344). What an owner
closed opens when the owner is done (:meth:`RouteManager.owner_done`, Y343).

A closed route is owned per channel, keyed by the switch's resource name
(never the role name). Lock order: instrument reservation, then the switch's
command gate, then the route's channels in sorted order.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections import Counter
from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

from filelock import BaseFileLock

from testerkit.config_errors import ConfigError
from testerkit.execution._state import (
    get_active_connection,
    get_current_run_scope,
    get_current_site_name,
    get_current_step,
)
from testerkit.instruments.locks import (
    ResourceInUse,
    ResourceMeta,
    acquire_resource,
    clear_holder,
    describe_holder,
    orphaned_keys,
    release_resource,
)
from testerkit.instruments.proxy import SWITCH_METHODS, certainly_other, testerkit_calls
from testerkit.instruments.switch import (
    RouteConflictError,
    SwitchDriver,
    channel_key,
    drop_key,
    gate_key,
    other_reservation_of,
    other_whole_switch_holders,
)
from testerkit.models.test_config import FixtureConnection, SwitchRoute

if TYPE_CHECKING:
    from testerkit.instruments.pool import InstrumentPool

logger = logging.getLogger(__name__)

__all__ = ["RouteConflictError", "RouteManager", "channel_key", "gate_key"]

_RETRY_SECONDS = 0.05


def open_orphans(
    role: str,
    resource: str,
    switch: SwitchDriver,
    only: set[str] | None,
    emit_opened: Callable[[str, SwitchRoute], None] | None,
) -> None:
    """Open each free-but-recorded channel (a dead owner's), clear it, and say so.

    Opens by channel, never ``open_all``. Call under the switch's command gate.
    """
    for orphan in orphaned_keys(f"{resource}#ch#"):
        key = channel_key(resource, orphan.channel)
        if orphan.key != key or (only is not None and orphan.channel not in only):
            continue
        with testerkit_calls():
            switch.open_channels([orphan.channel])
        clear_holder(key)
        if emit_opened is not None:
            emit_opened(orphan.connection, SwitchRoute(switch_role=role, channels=[orphan.channel]))
        logger.warning("Opened channel %s on %s left closed by a dead process", key, role)


def recover_switch_orphans(
    role: str,
    resource: str,
    switch: SwitchDriver,
    meta: ResourceMeta,
    *,
    lock_timeout: float,
    emit_opened: Callable[[str, SwitchRoute], None] | None,
) -> None:
    """Open every orphaned channel on one switch, under its command gate.

    *emit_opened* says each channel opened; ``None`` for a caller with no run to say it to."""
    try:
        gate = acquire_resource(gate_key(resource), meta, timeout=lock_timeout)
    except ResourceInUse:
        logger.warning("Skipping orphan recovery on %s: its command gate is busy", resource)
        return
    try:
        open_orphans(role, resource, switch, None, emit_opened)
    finally:
        drop_key(gate_key(resource), gate)


@dataclass(frozen=True, eq=False)
class FixtureOwner:
    """A fixture wider than a test, as the owner of what it closes."""

    name: str


# The wider fixtures being set up or cleaned up now, innermost last, for the whole process, so
# that what a background thread closes meanwhile is theirs too. None of them: the test's.
_fixtures: list[FixtureOwner] = []


def enter_fixture(owner: FixtureOwner) -> None:
    _fixtures.append(owner)


def leave_fixture(owner: FixtureOwner) -> None:
    if owner in _fixtures:
        _fixtures.remove(owner)


def _current_owner() -> FixtureOwner | None:
    return _fixtures[-1] if _fixtures else None


def _place(name: str, connection: FixtureConnection) -> str:
    """What a user calls where *connection* leads: its pin, its net or its own name."""
    return connection.uut_pin or connection.net or name


class RouteManager:
    """Manages switch route lifecycle, locking, and conflict detection.

    Built at session start from fixture connections that have routes.
    A route's channels are owned (a lock key each) only while it is closed.

    Args:
        connections: All fixture connections (keyed by connection name).
        instruments: Connected instrument instances (keyed by role).
        session_id: Current session UUID (for lock metadata).
        station_definition: Station definition id (for lock metadata).
        event_log: Optional event log for emitting route events.
        lock_timeout: Seconds a conflicting route waits before failing.
        switch_resource_names: Switch role to its resource name; a switch role
            absent here (mocked, no resource) takes no keys.
        pool: The instrument pool whose reservation the routed instrument needs.
        fixture_id: The fixture's id, named in the conflict error's fix line.
    """

    def __init__(
        self,
        connections: dict[str, FixtureConnection],
        instruments: Mapping[str, Any],
        session_id: UUID | None = None,
        station_definition: str = "",
        event_log: Any = None,
        lock_timeout: float = 30.0,
        switch_resource_names: dict[str, str] | None = None,
        pool: InstrumentPool | None = None,
        fixture_id: str = "",
    ) -> None:
        self._connections = connections
        self._instruments = instruments
        self._session_id = session_id
        self._station_definition = station_definition
        self._event_log = event_log
        self._lock_timeout = lock_timeout
        self._lock_session = session_id or uuid4()
        self._switch_resources = dict(switch_resource_names or {})
        self._pool = pool
        self._fixture_id = fixture_id

        # Active state
        self._active_routes: dict[str, SwitchRoute] = {}  # connection_name → active route
        self._held_keys: dict[str, list[tuple[str, BaseFileLock]]] = {}  # connection → keys
        # connection_name → (role it reserved, step_index, step_retry) as reserved
        self._reserved_roles: dict[str, tuple[str, int | None, int | None]] = {}
        self._channel_owners: dict[tuple[str, str], str] = {}  # (switch_role, channel) → connection
        # Build reverse lookup: uut_pin → connection_name (for for_pin)
        self._pin_to_connection: dict[str, list[str]] = {}
        # Build conflict model: instrument_channel → list of connection names
        self._instrument_channel_map: dict[tuple[str, str | None], list[str]] = {}

        for connection_name, connection in connections.items():
            if connection.route is not None:
                if connection.uut_pin:
                    self._pin_to_connection.setdefault(connection.uut_pin, []).append(
                        connection_name
                    )
                key = (connection.instrument_role, connection.instrument_channel)
                self._instrument_channel_map.setdefault(key, []).append(connection_name)

        # Connections a test looked up while it ran: their route is refused at once when busy.
        self._no_wait: set[str] = set()

        # The connections of each instrument, routed or not, and the roles a use matters for.
        self._of_role: dict[str, list[tuple[str, FixtureConnection]]] = {}
        for connection_name, connection in connections.items():
            self._of_role.setdefault(connection.instrument_role, []).append(
                (connection_name, connection)
            )
        self.switch_roles = frozenset(c.route.switch_role for c in connections.values() if c.route)
        self.roles = self.switch_roles | {
            c.instrument_role for c in connections.values() if c.route
        }

        # Which threads are inside a call on each route, which are switching one, and which
        # wait; all guarded by ``_cond``. ``_mechanics`` serializes the switching itself.
        self._cond = threading.Condition()
        self._mechanics = threading.RLock()
        self._users: dict[str, Counter[int]] = {}
        self._switching: dict[str, int] = {}
        self._waiting: set[int] = set()
        # Who closed each route and whether by hand (``routes``), and who closed each channel
        # with a switch's driver. An owner of ``None`` is the test.
        self._closed_as: dict[str, tuple[FixtureOwner | None, bool]] = {}
        self._hand_channels: dict[tuple[str, str], FixtureOwner | None] = {}
        # What the running test did: the connections whose instrument was used with the route
        # closed, the instruments that had a route closed, and those the test body used.
        self._used_closed: set[str] = set()
        self._closed_roles: set[str] = set()
        self._body_uses: set[str] = set()
        self.in_body = False

        with testerkit_calls():
            self._recover_session_orphans()

    def refuse_when_busy(self, connection_name: str) -> None:
        """Close *connection_name*'s route at once or not at all, never waiting for a channel."""
        self._no_wait.add(connection_name)

    @property
    def has_routes(self) -> bool:
        """True if any fixture connections have switch routes."""
        return any(c.route is not None for c in self._connections.values())

    @property
    def active_routes(self) -> dict[str, SwitchRoute]:
        """Currently active routes (connection_name → SwitchRoute)."""
        return dict(self._active_routes)

    def activate(self, connection_name: str) -> None:
        """Close a fixture connection's switch route by hand.

        A route in the way that the same owner closed automatically, for the same
        instrument channel, opens first. It stays closed until :meth:`deactivate`, or until
        its owner is done (the test, or the wider fixture that closed it).

        Reserves the routed instrument for the step, takes the route's channel
        keys under the switch's command gate, closes the channels, and waits for
        settling. A route that is already closed stays closed. A pytest test
        reserved the instrument and the channels before it started, so there is nothing to
        wait for: the reservation is re-entered and the keys are free. Used without that
        reservation (a script), it waits up to ``lock_timeout`` for a busy channel.

        Raises:
            KeyError: If connection not found or has no route.
            RouteConflictError: If another closed route is in the way, another process owns
                a channel past ``lock_timeout``, or the step cannot hold the routed
                instrument.
        """
        self._close_by_hand(connection_name)

    def _close_by_hand(self, connection_name: str) -> bool:
        """:meth:`activate`; true when this hand now holds the route, so may open it."""
        connection = self._connections.get(connection_name)
        if connection is None:
            raise KeyError(f"Fixture connection '{connection_name}' not found")
        route = connection.route
        if route is None:
            raise KeyError(f"Fixture connection '{connection_name}' has no switch route")

        def in_way() -> list[str]:
            if connection_name in self._active_routes:
                return []
            return self._in_way_of(connection_name)

        owner = _current_owner()
        with self._making_way(connection_name, {connection_name}, in_way):
            if connection_name not in self._active_routes:
                with testerkit_calls():
                    self._close(connection_name, connection, route)
            elif self._closed_as.get(connection_name) != (owner, False):
                return False  # another's route, or closed by hand already: left as it is
            self._closed_as[connection_name] = (owner, True)
        return True

    def _in_way_of(self, wanted: str) -> list[str]:
        """The routes to open before *wanted* closes, for a call or for ``routes``.

        Raises :class:`RouteConflictError` for a closed one that may not be opened.
        """
        keys = self._keys(wanted)
        found = []
        for other in self._connections:
            if other == wanted or not self._collide(other, wanted):
                continue
            if other in self._switching:
                found.append(other)  # judged once it has been switched
            elif other in self._active_routes:
                self._check_may_open(wanted, other)
                found.append(other)
            else:
                held = self._driver_closed(other)
                whole = held == self._keys(other)
                if (whole or held - keys) and keys - self._keys(other):
                    raise RouteConflictError(self._in_way_message(wanted, other))
        return found

    def _check_may_open(self, wanted: str, other: str) -> None:
        """Refuse to make room unless the current owner closed *other* automatically, for
        the instrument channel *wanted* needs (Y344)."""
        a, b = self._connections[wanted], self._connections[other]
        same_channel = (a.instrument_role, a.instrument_channel) == (
            b.instrument_role,
            b.instrument_channel,
        )
        if self._closed_as.get(other) != (_current_owner(), False) or not same_channel:
            raise RouteConflictError(self._in_way_message(wanted, other))

    def _keys(self, connection_name: str) -> set[tuple[str, str]]:
        route = self._connections[connection_name].route
        assert route is not None
        return {(route.switch_role, channel) for channel in route.channels}

    def _driver_closed(self, connection_name: str) -> set[tuple[str, str]]:
        """The channels of a route that a switch's driver holds closed."""
        if self._connections[connection_name].route is None:
            return set()
        return self._keys(connection_name) & set(self._hand_channels)

    @contextmanager
    def _making_way(
        self, connection_name: str, mine: set[str], in_way: Callable[[], list[str]]
    ) -> Generator[None, None, None]:
        """Open the routes *in_way* names, after every call on them has returned, and keep
        them and *mine* from being switched by another thread until the block ends.

        *connection_name* is the route the block is about, for the error of a call that
        would wait for itself. *in_way* is asked again after each wait.
        """
        me = threading.get_ident()
        with self._cond:
            while True:
                blockers = in_way()
                busy = {self._switching[n] for n in (*mine, *blockers) if n in self._switching}
                for other in blockers:
                    busy.update(self._users.get(other, ()))
                if not busy:
                    break
                self._wait_for(connection_name, busy, me)
            taken = [*mine, *blockers]
            self._switching.update(dict.fromkeys(taken, me))
        try:
            self._open_in_way(blockers)
            yield
        finally:
            with self._cond:
                for name in taken:
                    self._switching.pop(name, None)
                self._cond.notify_all()

    def _wait_for(self, connection_name: str, busy: set[int], me: int) -> None:
        """Wait, under ``_cond``, for the threads *busy* with a route in the way."""
        # A thread inside a call that waits for one that waits too would wait for ever.
        nested = any(me in users for users in self._users.values())
        if me in busy or (nested and busy & self._waiting):
            raise RouteConflictError(self._in_use_message(connection_name))
        self._waiting.add(me)
        try:
            self._cond.wait()
        finally:
            self._waiting.discard(me)

    def _open_in_way(self, blockers: list[str]) -> None:
        for other in blockers:
            self.deactivate(other)

    def _close(
        self, connection_name: str, connection: FixtureConnection, route: SwitchRoute
    ) -> None:
        """Close one route that is open, wait for it to settle, and record it."""
        # Resolve switch instrument
        switch = self._get_switch(route.switch_role)

        # Lock order: instrument reservation → gate → channels (sorted)
        with self._mechanics:
            self._reserve_instrument(connection_name, connection.instrument_role)
            try:
                self._close_route(connection_name, route, switch)
            except BaseException:
                self._release_instrument(connection_name)
                raise

        # Settle
        if route.settling_ms > 0:
            time.sleep(route.settling_ms / 1000.0)

        # Record active state
        with self._mechanics:
            self._active_routes[connection_name] = route
            self._closed_as[connection_name] = (_current_owner(), False)
            for ch in route.channels:
                self._channel_owners[(route.switch_role, ch)] = connection_name
            self._closed_roles.add(connection.instrument_role)

            # Emit event
            self._emit_route_closed(connection_name, route)

        logger.debug(
            "Route activated: %s → %s channels %s",
            connection_name,
            route.switch_role,
            route.channels,
        )

    def deactivate(self, connection_name: str) -> None:
        """Deactivate a switch route for a fixture connection.

        Opens this route's channels (never ``open_all``), then releases their
        keys and the routed instrument's reservation.

        No-op if the route is not active.
        """
        self._end_route(connection_name, opened=set())

    def _end_route(self, connection_name: str, *, opened: set[str]) -> None:
        """:meth:`deactivate`, for a route of which the channels *opened* are open already."""
        with self._mechanics, testerkit_calls():
            route = self._active_routes.pop(connection_name, None)
            self._closed_as.pop(connection_name, None)
            if route is None:
                return

            try:
                switch = self._get_switch(route.switch_role)
                self._open_route(connection_name, route, switch, opened=opened)
                for ch in route.channels:
                    self._hand_channels.pop((route.switch_role, ch), None)
            finally:
                # Whatever the open did, this process no longer owns the route.
                self._drop_keys(self._held_keys.pop(connection_name, []))
                for ch in route.channels:
                    self._channel_owners.pop((route.switch_role, ch), None)
                self._release_instrument(connection_name)

            # Emit event
            self._emit_route_opened(connection_name, route)

        logger.debug(
            "Route deactivated: %s → %s channels %s",
            connection_name,
            route.switch_role,
            route.channels,
        )

    # -- The call closes the route ---------------------------------------------------

    @contextmanager
    def using(
        self,
        role: str,
        wiring: FixtureConnection | None,
        named: Callable[[], list[Any] | None] | None = None,
    ) -> Generator[None, None, None]:
        """One use of the instrument *role*, with the route it needs closed until it ends.

        The connection is *wiring*, the one a handle was reached through; else the one a
        loop is at, when it is this instrument's; else the only one the fixture has for the
        channel the call names (*named*) or, when it names none, for the instrument. When
        that does not say which, nothing switches.

        Raises:
            RouteConflictError: A route closed by hand is in the way, or one that a call
                still running uses and that cannot be waited for.
        """
        of_role = self._of_role.get(role, [])
        used = named() if named is not None and len(of_role) > 1 else None
        fits = [
            name
            for name, c in of_role
            if used is None
            or c.instrument_channel is None
            or not certainly_other(used, c.instrument_channel)
        ]
        name: str | None = None
        if wiring is not None:
            name = wiring.name
        else:
            at = get_active_connection()
            if at is not None and at.instrument_role == role:
                name = at.name
            elif len(fits) == 1:
                name = fits[0]
        held = self._hold(name) if name is not None else False
        try:
            if self.in_body and of_role:
                self._body_uses.add(role)
            for other, connection in of_role:
                if (
                    connection.route is not None
                    and (other == name or other in fits)
                    and (other in self._active_routes or self._closed_by_hand(other))
                ):
                    self._used_closed.add(other)
                    self._closed_roles.add(role)
            yield
        finally:
            if held and name is not None:
                self._let_go(name)

    def _collide(self, one: str, other: str) -> bool:
        """True when two routes cannot both be closed: they share an instrument channel
        or a switch channel."""
        a, b = self._connections[one], self._connections[other]
        if a.route is None or b.route is None:
            return False
        if (a.instrument_role, a.instrument_channel) == (b.instrument_role, b.instrument_channel):
            return True
        return a.route.switch_role == b.route.switch_role and not set(a.route.channels).isdisjoint(
            b.route.channels
        )

    def _closed_by_hand(self, connection_name: str) -> bool:
        if self._closed_as.get(connection_name, (None, False))[1]:
            return True
        return self._connections[connection_name].route is not None and self._keys(
            connection_name
        ) <= set(self._hand_channels)

    def _hold(self, connection_name: str) -> bool:
        """Close *connection_name*'s route for a call of this thread, and keep it closed
        until :meth:`_let_go`. False when there is nothing to keep: no route, or one the
        switch's driver closed."""
        connection = self._connections.get(connection_name)
        if connection is None or connection.route is None:
            return False
        me = threading.get_ident()
        with self._cond:
            while True:
                if connection_name in self._switching:
                    busy = {self._switching[connection_name]}
                elif connection_name in self._active_routes:
                    # Nothing in its way can be closed, so there is nothing else to look at.
                    self._users.setdefault(connection_name, Counter())[me] += 1
                    return True
                elif self._closed_by_hand(connection_name):
                    return False
                else:
                    blockers = self._in_way_of(connection_name)
                    busy = set()
                    for other in blockers:
                        busy.update(self._users.get(other, ()))
                        if other in self._switching:
                            busy.add(self._switching[other])
                    if not busy:
                        taken = [connection_name, *blockers]
                        self._switching.update(dict.fromkeys(taken, me))
                        break
                self._wait_for(connection_name, busy, me)
        closed = False
        try:
            with testerkit_calls():
                self._open_in_way(blockers)
                if connection_name not in self._active_routes:
                    self._close(connection_name, connection, connection.route)
            closed = True
        finally:
            with self._cond:
                for name in taken:
                    del self._switching[name]
                if closed:
                    self._users.setdefault(connection_name, Counter())[me] += 1
                self._cond.notify_all()
        return True

    def _let_go(self, connection_name: str) -> None:
        me = threading.get_ident()
        with self._cond:
            users = self._users[connection_name]
            users[me] -= 1
            if not users[me]:
                del users[me]
            if not users:
                del self._users[connection_name]
                if self._waiting:
                    self._cond.notify_all()

    def _in_way_message(self, wanted: str, other: str) -> str:
        """The error for a closed route in the way that TesterKit may not open."""
        connection = self._connections[other]
        route = connection.route
        assert route is not None
        place = _place(other, connection)
        if other in self._active_routes:
            owner, by_hand = self._closed_as[other]
        else:
            by_hand = True
            owner = next(o for k, o in self._hand_channels.items() if k in self._keys(other))
        by = "this test" if owner is None else f"the fixture `{owner.name}`"
        by = f"by hand, by {by}" if by_hand else f"by {by}"
        pin = connection.uut_pin
        if pin and self._pin_to_connection.get(pin) == [other]:
            block = f'`with routes.for_pin("{pin}"):`'
        else:
            block = f'`routes.activate("{other}")` ... `routes.deactivate("{other}")`'
        elsewhere = owner is not _current_owner()
        holder = "the test" if owner is None else f"the fixture `{owner.name}`"
        there = f" in {holder}" if elsewhere else ""
        if other not in self._active_routes:
            fix = (
                f"switch off what feeds {place}, then open its channels{there}: "
                f"`{route.switch_role}.open_channels({route.channels})`."
            )
        elif by_hand:
            fix = (
                f"switch off what feeds {place}, then open it{there}: leave its "
                f'`with routes...` block, or call `routes.deactivate("{other}")`.'
            )
        else:
            fix = f"say{there} where the use of {place} ends: make its calls{there} inside {block}."
        return (
            f"{self._step_prefix()}cannot close the route to "
            f"{_place(wanted, self._connections[wanted])}: the route to {place} was closed "
            f"{by}, and both cannot be closed at once.\nFix: {fix}"
        )

    def _in_use_message(self, connection_name: str) -> str:
        place = _place(connection_name, self._connections[connection_name])
        return (
            f"{self._step_prefix()}cannot close the route to {place}: a call that is still "
            "running uses a route in its way.\n"
            "Fix: make this call after that one has returned, not from inside it."
        )

    # -- The switch's driver ---------------------------------------------------------

    def closing_by_hand(self, switch_role: str, channels: set[str]) -> None:
        """A switch's driver is about to close *channels*: make room for every listed route
        one of them belongs to, or refuse, before anything closes."""
        owner = _current_owner()
        closing = {(switch_role, channel) for channel in channels}
        routed = [name for name, c in self._connections.items() if c.route is not None]
        touched = [name for name in routed if self._keys(name) & closing]
        if not touched:
            return

        def in_way() -> list[str]:
            before = set(self._hand_channels)
            found: list[str] = []
            for wanted in touched:
                mine = self._keys(wanted)
                if mine <= before:
                    continue  # closed by hand already: this call adds nothing to it
                for other in routed:
                    keys = self._keys(other)
                    # One wiring under two connections is one route.
                    if other == wanted or keys == mine or not self._collide(other, wanted):
                        continue
                    if not (closing & mine) - keys:
                        continue  # nothing beyond the other route is closed
                    if other in self._switching:
                        found.append(other)  # judged once it has been switched
                    elif other in self._active_routes:
                        self._check_may_open(wanted, other)
                        found.append(other)
                    elif mine <= before | closing and keys <= before | closing:
                        both_new = not keys <= before
                        message = self._joins_message if both_new else self._in_way_message
                        raise RouteConflictError(message(wanted, other))
                    elif self._driver_closed(other) - mine:
                        raise RouteConflictError(self._in_way_message(wanted, other))
            return found

        with self._making_way(touched[0], set(), in_way):
            for name in self._active_routes:
                # A route of this owner whose channels it now closes by hand is hand closed.
                if self._keys(name) <= closing and self._closed_as[name][0] is owner:
                    self._closed_as[name] = (owner, True)
            covered = {key for name in self._active_routes for key in self._keys(name)}
            for name in touched:
                for key in self._keys(name) & closing - covered:
                    self._hand_channels.setdefault(key, owner)
            self._closed_roles.update(
                self._connections[name].instrument_role
                for name in touched
                if self._closed_by_hand(name)
            )

    def _joins_message(self, one: str, other: str) -> str:
        """The error for one driver call that would close both of two routes in each
        other's way."""
        return (
            f"{self._step_prefix()}cannot close these channels: they would connect the route to "
            f"{_place(one, self._connections[one])} and the route to "
            f"{_place(other, self._connections[other])} at once.\n"
            "Fix: close the channels of one route at a time, and open them before the next."
        )

    def opened_by_hand(self, switch_role: str, channels: set[str] | None) -> None:
        """A switch's driver opened *channels* (``None``: all): the routes on them have ended."""
        for key in [k for k in self._hand_channels if k[0] == switch_role]:
            if channels is None or key[1] in channels:
                del self._hand_channels[key]
        for name, route in list(self._active_routes.items()):
            if route.switch_role != switch_role:
                continue
            opened = set(route.channels) if channels is None else channels
            if opened.intersection(route.channels):
                self._end_route(name, opened=opened)

    # -- When a route opens -----------------------------------------------------------

    def owner_done(self, owner: FixtureOwner | None) -> None:
        """This owner is done: open what it closed (Y343). ``None`` is the test, after its
        own cleanup; a wider fixture is done after its cleanup.

        The one place that says when a route opens by itself.
        """
        try:
            self._open_each([n for n in self._active_routes if self._closed_as[n][0] is owner])
        finally:
            self._open_driver_channels(lambda closed_by: closed_by is owner)

    def _open_driver_channels(self, which: Callable[[FixtureOwner | None], bool]) -> None:
        """Open the channels a switch's driver closed and left closed, of the owners *which*
        accepts."""
        by_switch: dict[str, list[str]] = {}
        covered = {key for name in self._active_routes for key in self._keys(name)}
        for (role, channel), owner in list(self._hand_channels.items()):
            if which(owner) and (role, channel) not in covered:
                by_switch.setdefault(role, []).append(channel)
                del self._hand_channels[(role, channel)]
        for role, channels in by_switch.items():
            with testerkit_calls():
                self._get_switch(role).open_channels(sorted(channels))

    # -- The checks of a test --------------------------------------------------------

    def never_connected(self, connection: FixtureConnection) -> bool:
        """True when *connection* has a route and the running test never used its
        instrument while that route was closed."""
        known = self._connections.get(connection.name)
        return (
            known is not None
            and known.route is not None
            and connection.name not in self._used_closed
        )

    def unconnected_instruments(self) -> list[tuple[str, list[tuple[str, FixtureConnection]]]]:
        """The instruments, wired only through routes, that the test body used while none of
        their routes was closed at any time of the test, each with its connections."""
        return [
            (role, self._of_role[role])
            for role in sorted(self._body_uses)
            if role not in self._closed_roles
            and all(c.route is not None for _, c in self._of_role[role])
            and not any(self._closed_by_hand(name) for name, _ in self._of_role[role])
        ]

    def end_of_test(self) -> None:
        """Forget what the test did; its routes are opened by :meth:`owner_done`."""
        self._no_wait.clear()
        self._used_closed.clear()
        self._body_uses.clear()
        # What a wider fixture closed stays closed into the next test.
        self._closed_roles = {
            self._connections[name].instrument_role for name in self._active_routes
        }

    def deactivate_all(self) -> None:
        """Deactivate this process's active routes, releasing every key it holds.

        Called at session teardown, and by a test that wants it. Opens only the
        routes this manager closed, one ``open_channels`` call each.
        """
        self._no_wait.clear()
        try:
            self._open_each(list(self._active_routes))
        finally:
            self._open_driver_channels(lambda closed_by: True)

    def _open_each(self, connection_names: list[str]) -> None:
        """Open every one of *connection_names*, also after one that fails to open."""
        failures: list[Exception] = []
        for connection_name in connection_names:
            try:
                self.deactivate(connection_name)
            except Exception as exc:
                logger.error("Could not open route %s: %s", connection_name, exc)
                failures.append(exc)
        if failures:
            raise failures[0]

    @contextmanager
    def for_pin(self, pin_name: str) -> Generator[None, None, None]:
        """Activate switch route for a UUT pin. Use with direct instrument access.

        Usage::

            with routes.for_pin("VOUT"):
                v = dmm.measure_voltage()

        Args:
            pin_name: UUT pin name (e.g., "VOUT").

        Raises:
            KeyError: If no routed fixture connection for this pin.
        """
        connection_name = self._resolve_pin(pin_name)
        mine = self._close_by_hand(connection_name)
        try:
            yield
        finally:
            if mine:  # a block opens only what it closed itself
                self.deactivate(connection_name)

    def _resolve_pin(self, pin_name: str) -> str:
        """Resolve a UUT pin name to a fixture connection name."""
        names = self._pin_to_connection.get(pin_name)
        if not names:
            raise KeyError(
                f"No routed fixture connection for UUT pin '{pin_name}'. "
                f"Available routed pins: {sorted(self._pin_to_connection.keys())}"
            )
        if len(names) > 1:
            listed = ", ".join(f"`{name}`" for name in names)
            raise ConfigError(
                problem=f"UUT pin `{pin_name}` is served by more than one connection ({listed})",
                fix="route it by connection name, or add `function:` so each pin and "
                "function has one connection",
            )
        return names[0]

    def _get_switch(self, switch_role: str) -> SwitchDriver:
        """Resolve a switch role to its driver instance."""
        inst = self._instruments.get(switch_role)
        if inst is None:
            raise KeyError(f"Switch instrument '{switch_role}' not found in active instruments")
        if not self._is_switch(inst):
            missing = [m for m in SWITCH_METHODS if not callable(getattr(inst, m, None))]
            raise TypeError(
                f"Instrument '{switch_role}' does not implement SwitchDriver protocol. "
                f"Got {type(inst).__name__}. Missing: {', '.join(missing)}"
            )
        return inst  # type: ignore[return-value]

    def _meta(self, role: str, connection: str = "", channel: str = "") -> ResourceMeta:
        """Holder details written into a key this manager takes."""
        return ResourceMeta(
            pid=os.getpid(),
            session_id=self._lock_session,
            station_definition=self._station_definition,
            role=role,
            acquired_at=datetime.now(tz=UTC),
            site=get_current_site_name() or "",
            connection=connection,
            channel=channel,
        )

    def _reserve_instrument(self, connection_name: str, role: str) -> None:
        """Reserve the routed instrument for the current step (re-entrant per step)."""
        if self._pool is None:
            return
        prefix = f"{self._step_prefix()}cannot close route '{connection_name}': "
        step = get_current_step()
        scope = get_current_run_scope()
        step_index = scope.current_step_index if step is not None and scope is not None else None
        step_retry = step.retry if step is not None else None
        try:
            self._pool.reserve(
                role, timeout=self._lock_timeout, step_index=step_index, step_retry=step_retry
            )
        except ResourceInUse as exc:
            held_by = f" by {describe_holder(exc.holder)}" if exc.holder else ""
            raise RouteConflictError(
                f"{prefix}instrument '{role}' is held{held_by or ' by another process'}."
            ) from exc
        if not self._pool.holds_reservation(role):
            raise RouteConflictError(f"{prefix}instrument '{role}' is not connected.")
        self._reserved_roles[connection_name] = (role, step_index, step_retry)

    def _recover_session_orphans(self) -> None:
        """Open orphaned channels on each switch this manager keys that is already connected.

        The run's pre-step recovery (C5) has normally done this; a switch connected later is
        opened channel by channel by its next route (Y48).
        """
        for role, resource in self._switch_resources.items():
            if self._pool is not None and role not in self._pool.active:
                continue
            switch = self._instruments.get(role)
            if switch is None or not self._is_switch(switch):
                continue
            recover_switch_orphans(
                role,
                resource,
                switch,
                self._meta(role),
                lock_timeout=self._lock_timeout,
                emit_opened=self._emit_route_opened,
            )

    def _open_orphans(
        self, role: str, resource: str, switch: SwitchDriver, only: set[str] | None
    ) -> None:
        """Open each free-but-recorded channel (a dead owner's), clear it, and say so."""
        open_orphans(role, resource, switch, only, self._emit_route_opened)

    def _release_instrument(self, connection_name: str) -> None:
        """Give back the reservation :meth:`_reserve_instrument` took for the route."""
        reserved = self._reserved_roles.pop(connection_name, None)
        if reserved is not None and self._pool is not None:
            role, step_index, step_retry = reserved
            self._pool.release_reservation(role, step_index=step_index, step_retry=step_retry)

    def _close_route(self, connection_name: str, route: SwitchRoute, switch: SwitchDriver) -> None:
        """Take the route's channel keys under the gate, all or nothing, and close them.

        A held key releases the gate, waits briefly and tries again, so a waiting
        route never blocks commands to other channels. A switch with no resource
        name (mocked) takes no keys.
        """
        resource = self._switch_resources.get(route.switch_role)
        if resource is None:
            remote = self._remote_switch(route.switch_role)
            if remote is None:
                switch.close_channels(route.channels)
                return
            # A switch the instrument server serves: the server owns the keys and the gate.
            no_wait = connection_name in self._no_wait
            deadline = time.monotonic() + self._lock_timeout
            while True:
                refusal = remote.close_route(
                    route.channels,
                    self._meta(route.switch_role, connection_name),
                    0 if no_wait else self._lock_timeout,
                )
                # Another site's command holds the gate for a moment: that is not a busy channel.
                gate_busy = refusal is not None and refusal.kind == "gate"
                if not (no_wait and gate_busy and time.monotonic() < deadline):
                    break
                time.sleep(_RETRY_SECONDS)
            if refusal is None:
                return
            if refusal.kind == "gate":
                raise RouteConflictError(self._gate_message(connection_name, refusal.resource))
            raise RouteConflictError(
                self._owned_message(
                    connection_name, refusal.resource, refusal.channel, refusal.holder
                )
            )

        channels = sorted(route.channels)
        deadline = time.monotonic() + self._lock_timeout
        while True:
            gate = self._take_gate(connection_name, route, resource, deadline)
            taken: list[tuple[str, BaseFileLock]] = []
            blocked: tuple[str, ResourceMeta | None] | None = None  # ("" = the whole switch)
            try:
                whole = other_whole_switch_holders(resource)
                if whole:
                    blocked = ("", whole[0])
                else:
                    self._open_orphans(route.switch_role, resource, switch, only=set(channels))
                    # A channel another process reserved for its test is not ours to close.
                    for channel in channels:
                        reserved = other_reservation_of(resource, channel)
                        if reserved is not None:
                            blocked = (channel, reserved)
                            break
                for channel in channels if blocked is None else []:
                    key = channel_key(resource, channel)
                    try:
                        lock = acquire_resource(
                            key, self._meta(route.switch_role, connection_name, channel), timeout=0
                        )
                    except ResourceInUse as exc:
                        blocked = (channel, exc.holder)
                        break
                    taken.append((key, lock))
                if blocked is None:
                    try:
                        switch.close_channels(route.channels)
                    except BaseException:
                        # A half-closed relay must stay findable: release the keys but
                        # keep their holder details, so the next acquirer opens them.
                        for key, lock in reversed(taken):
                            release_resource(key, lock, keep_holder=True)
                        taken.clear()
                        raise
                    self._held_keys[connection_name] = taken
                    return
                self._drop_keys(taken)
            except BaseException:
                self._drop_keys(taken)
                raise
            finally:
                self._drop_keys([(gate_key(resource), gate)])
            if connection_name in self._no_wait or time.monotonic() >= deadline:
                assert blocked is not None
                channel, holder = blocked
                raise RouteConflictError(
                    self._owned_message(connection_name, resource, channel, holder)
                )
            time.sleep(_RETRY_SECONDS)

    def _take_gate(
        self, connection_name: str, route: SwitchRoute, resource: str, deadline: float
    ) -> BaseFileLock:
        """Take the switch's command gate, waiting no longer than the route's deadline."""
        wait = max(deadline - time.monotonic(), _RETRY_SECONDS)
        try:
            return acquire_resource(
                gate_key(resource), self._meta(route.switch_role, connection_name), timeout=wait
            )
        except ResourceInUse as exc:
            raise RouteConflictError(self._gate_message(connection_name, resource)) from exc

    def _gate_message(self, connection_name: str, resource: str) -> str:
        """The error for a switch's command gate held elsewhere past the wait."""
        return (
            f"{self._step_prefix()}cannot close route '{connection_name}' — the command gate "
            f"of switch {resource} is held by another process. Waited {self._lock_timeout:g} s."
        )

    def _remote_switch(self, switch_role: str) -> Any | None:
        """The instrument-server proxy of *switch_role* when the server serves it, else ``None``."""
        return self._pool.remote_proxy(switch_role) if self._pool is not None else None

    def _open_route(
        self, connection_name: str, route: SwitchRoute, switch: SwitchDriver, *, opened: set[str]
    ) -> None:
        """Open this route's channels under the gate, then release its keys.

        The channels *opened* are open already and not sent again to a local switch."""
        held = self._held_keys.pop(connection_name, [])
        resource = self._switch_resources.get(route.switch_role)
        channels = [ch for ch in route.channels if ch not in opened]
        if resource is None:
            remote = self._remote_switch(route.switch_role)
            if remote is not None:
                remote.open_route(route.channels, self._lock_timeout)  # ends its ownership too
            elif channels:
                switch.open_channels(channels)
            return
        gate: BaseFileLock | None = None
        try:
            gate = acquire_resource(
                gate_key(resource),
                self._meta(route.switch_role, connection_name),
                timeout=self._lock_timeout,
            )
        except ResourceInUse:
            # Opening a relay is the safe direction: never skip it for a busy gate.
            logger.warning("Opening %s without the command gate of %s", connection_name, resource)
        try:
            if channels:
                switch.open_channels(channels)
        except BaseException:
            # A relay that may still be closed must stay findable: release the keys but keep
            # their holder details, so the next acquirer opens them first (Y48).
            for key, lock in reversed(held):
                release_resource(key, lock, keep_holder=True)
            held = []
            raise
        finally:
            self._drop_keys(held)
            if gate is not None:
                self._drop_keys([(gate_key(resource), gate)])

    @staticmethod
    def _drop_keys(keys: list[tuple[str, BaseFileLock]]) -> None:
        """Erase the holder details of each key and release it, last taken first."""
        for key, lock in reversed(keys):
            drop_key(key, lock)
        keys.clear()

    @staticmethod
    def _step_prefix() -> str:
        """``step 'x' (site y): `` for the running step, empty outside a step."""
        step = get_current_step()
        if step is None:
            return ""
        site = get_current_site_name()
        return f"step '{step.name}'" + (f" (site {site})" if site else "") + ": "

    def _owned_message(
        self, connection_name: str, resource: str, channel: str, holder: ResourceMeta | None
    ) -> str:
        """The error for a channel (or, with ``channel=""``, the whole switch) owned elsewhere."""
        owner = "another process" if holder is None else describe_holder(holder)
        fixture_file = f" (fixtures/{self._fixture_id}.yaml)" if self._fixture_id else ""
        what = f"switch channel {channel} on {resource}" if channel else f"switch {resource}"
        verb = "is owned by" if channel else "is in use as a whole by"
        return (
            f"{self._step_prefix()}cannot close route '{connection_name}' — {what} {verb}\n"
            f"{owner}."
            + ("" if connection_name in self._no_wait else f" Waited {self._lock_timeout:g} s.")
            + "\n"
            "Fix: wait for that step to finish, or wire the two connections to different "
            f"channels{fixture_file}."
        )

    @staticmethod
    def _is_switch(inst: Any) -> bool:
        """Check if an instrument implements the SwitchDriver protocol."""
        if isinstance(inst, SwitchDriver):
            return True
        return all(callable(getattr(inst, m, None)) for m in SWITCH_METHODS)

    def _emit_route_closed(self, connection_name: str, route: SwitchRoute) -> None:
        """Emit a RouteClosed event."""
        if self._event_log is None:
            return
        from testerkit.data.events import RouteClosed

        kwargs: dict[str, Any] = {
            "connection_name": connection_name,
            "switch_role": route.switch_role,
            "channels": route.channels,
        }
        if self._session_id is not None:
            kwargs["session_id"] = self._session_id
        self._event_log.emit(RouteClosed(**kwargs))

    def _emit_route_opened(self, connection_name: str, route: SwitchRoute) -> None:
        """Emit a RouteOpened event."""
        if self._event_log is None:
            return
        from testerkit.data.events import RouteOpened

        kwargs: dict[str, Any] = {
            "connection_name": connection_name,
            "switch_role": route.switch_role,
            "channels": route.channels,
        }
        if self._session_id is not None:
            kwargs["session_id"] = self._session_id
        self._event_log.emit(RouteOpened(**kwargs))
