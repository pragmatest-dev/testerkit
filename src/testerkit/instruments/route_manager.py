"""Route manager for switched signal routing.

Manages the lifecycle of switch routes: the routed instrument's reservation,
per-channel ownership across processes, the per-switch command gate,
channel closure, settling time, conflict detection, and orderly teardown.
Both the ``pins[]`` transparent pattern and the ``routes.for_pin()`` explicit
pattern share this engine.

A closed route is owned per channel, keyed by the switch's resource name
(never the role name). Lock order: instrument reservation, then the switch's
command gate, then the route's channels in sorted order.
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

from filelock import BaseFileLock

from testerkit.config_errors import ConfigError
from testerkit.execution._state import (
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

_SWITCH_METHODS = ("close_channels", "open_channels", "open_all")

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
        """Activate a switch route for a fixture connection.

        Reserves the routed instrument for the step, takes the route's channel
        keys under the switch's command gate, closes the channels, and waits for
        settling. No-op if the route is already active. A pytest test reserved the
        instrument and the channels before it started, so there is nothing to wait for:
        the reservation is re-entered and the keys are free. Used without that
        reservation (a script), it waits up to ``lock_timeout`` for a busy channel.

        Raises:
            KeyError: If connection not found or has no route.
            RouteConflictError: If activation would conflict with active routes,
                another process owns a channel past ``lock_timeout``, or the
                step cannot hold the routed instrument.
        """
        if connection_name in self._active_routes:
            return  # Already active, no-op

        connection = self._connections.get(connection_name)
        if connection is None:
            raise KeyError(f"Fixture connection '{connection_name}' not found")
        route = connection.route
        if route is None:
            raise KeyError(f"Fixture connection '{connection_name}' has no switch route")

        # Check for conflicts
        self._check_conflicts(connection_name, connection, route)

        # Resolve switch instrument
        switch = self._get_switch(route.switch_role)

        # Lock order: instrument reservation → gate → channels (sorted)
        self._reserve_instrument(connection_name, connection.instrument_role)
        try:
            self._close_route(connection_name, route, switch)
        except BaseException:
            self._release_instrument(connection_name)
            raise

        # Recorded before the wait: the relays are closed now, so a stop must find the route.
        self._active_routes[connection_name] = route
        for ch in route.channels:
            self._channel_owners[(route.switch_role, ch)] = connection_name

        try:
            self._emit_route_closed(connection_name, route)
            if route.settling_seconds > 0:
                time.sleep(route.settling_seconds)
        except BaseException:
            try:
                self.deactivate(connection_name)
            except Exception as exc:  # what stopped the wait is raised, not this
                logger.error("Could not open route %s: %s", connection_name, exc)
            raise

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
        route = self._active_routes.pop(connection_name, None)
        if route is None:
            return

        try:
            switch = self._get_switch(route.switch_role)
            self._open_route(connection_name, route, switch)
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

    def deactivate_all(self) -> None:
        """Deactivate this process's active routes, releasing every key it holds.

        Called at test teardown (per-test) or session teardown. Opens only the
        routes this manager closed, one ``open_channels`` call each.
        """
        self._no_wait.clear()
        failures: list[Exception] = []
        for connection_name in list(self._active_routes):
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
        self.activate(connection_name)
        try:
            yield
        finally:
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

    def _check_conflicts(
        self,
        connection_name: str,
        connection: FixtureConnection,
        route: SwitchRoute,
    ) -> None:
        """Check for conflicts with currently active routes."""
        # Channel overlap: another connection using the same switch channels
        for ch in route.channels:
            owner = self._channel_owners.get((route.switch_role, ch))
            if owner is not None and owner != connection_name:
                raise RouteConflictError(
                    f"Cannot activate route for '{connection_name}': "
                    f"switch channel ({route.switch_role}, {ch}) is owned by '{owner}'"
                )

        # Instrument channel conflict: same instrument + channel already routed
        inst_key = (connection.instrument_role, connection.instrument_channel)
        for other_name in self._instrument_channel_map.get(inst_key, []):
            if other_name != connection_name and other_name in self._active_routes:
                raise RouteConflictError(
                    f"Cannot activate route for '{connection_name}': instrument channel "
                    f"({connection.instrument_role}, {connection.instrument_channel}) "
                    f"is already routed to '{other_name}'"
                )

    def _get_switch(self, switch_role: str) -> SwitchDriver:
        """Resolve a switch role to its driver instance."""
        inst = self._instruments.get(switch_role)
        if inst is None:
            raise KeyError(f"Switch instrument '{switch_role}' not found in active instruments")
        if not self._is_switch(inst):
            missing = [m for m in _SWITCH_METHODS if not callable(getattr(inst, m, None))]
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

    def _open_route(self, connection_name: str, route: SwitchRoute, switch: SwitchDriver) -> None:
        """Open this route's channels under the gate, then release its keys."""
        held = self._held_keys.pop(connection_name, [])
        resource = self._switch_resources.get(route.switch_role)
        if resource is None:
            remote = self._remote_switch(route.switch_role)
            if remote is None:
                switch.open_channels(route.channels)
            else:
                remote.open_route(route.channels, self._lock_timeout)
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
            switch.open_channels(route.channels)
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
        return all(callable(getattr(inst, m, None)) for m in _SWITCH_METHODS)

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
