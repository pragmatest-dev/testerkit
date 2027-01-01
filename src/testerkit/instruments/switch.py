"""Protocol for switch/relay matrix drivers, and the keys that protect one.

Channel-list style (not IviSwtch connect/disconnect) because:
- Universal: works for NI relay drivers, SCPI matrices, Pickering
- Fixture YAML specifies exact channels — no path-finding needed
- Users with IviSwtch drivers write a thin adapter

A switch is protected across processes by lock keys named after its resource
name (never a role name): one per closed channel, one command gate, and one
whole-switch key taken by a step that uses the switch role directly. A test that will route
through channels reserves each one before it starts, under a reservation key of its own (one per
channel), so the route finds its channels already held when it closes its relays.
"""

from __future__ import annotations

import os
import time
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

from filelock import BaseFileLock

from testerkit.execution._state import get_current_site_name
from testerkit.instruments.locks import (
    ResourceInUse,
    ResourceMeta,
    acquire_resource,
    describe_holder,
    owned_keys,
    release_resource,
)


class RouteConflictError(Exception):
    """Raised when a route or a whole-switch use conflicts with another owner: *holder*, when
    it is known."""

    def __init__(self, message: str, holder: ResourceMeta | None = None) -> None:
        super().__init__(message)
        self.holder = holder


def channel_key(resource_name: str, channel: str) -> str:
    """The lock key that owns *channel* on the switch at *resource_name*."""
    return f"{resource_name}#ch#{channel}"


def gate_key(resource_name: str) -> str:
    """The lock key of the per-switch command gate."""
    return f"{resource_name}#gate"


def whole_switch_key(resource_name: str) -> str:
    """The lock key a step holds while it uses the whole switch."""
    return f"{resource_name}#all"


def reserve_key(resource_name: str, channel: str) -> str:
    """The lock key a test holds from before its setup until after its teardown for *channel*."""
    return f"{resource_name}#res#{channel}"


def drop_key(key: str, lock: BaseFileLock) -> None:
    """Release a key; its final release erases the holder details."""
    release_resource(key, lock)


def other_route_owners(resource_name: str) -> list[ResourceMeta]:
    """Holder details of every channel on the switch owned by another process, by channel."""
    owners = [m for m in owned_keys(f"{resource_name}#ch#") if m.pid != os.getpid()]
    return sorted(owners, key=lambda m: m.channel)


def other_whole_switch_holders(resource_name: str) -> list[ResourceMeta]:
    """Holder details of the whole-switch key when another process holds it."""
    key = whole_switch_key(resource_name)
    return [m for m in owned_keys(key) if m.key == key and m.pid != os.getpid()]


def other_reservations(resource_name: str) -> list[ResourceMeta]:
    """Holder details of every channel on the switch reserved by another process, by channel."""
    held = [m for m in owned_keys(f"{resource_name}#res#") if m.pid != os.getpid()]
    return sorted(held, key=lambda m: m.channel)


def other_reservation_of(resource_name: str, channel: str) -> ResourceMeta | None:
    """Holder details of *channel*'s reservation when another process holds it."""
    key = reserve_key(resource_name, channel)
    for meta in owned_keys(key):
        if meta.key == key and meta.pid != os.getpid():
            return meta
    return None


def open_all_refused_message(resource_name: str, role: str, owners: list[ResourceMeta]) -> str:
    """The text of an ``open_all`` (or whole-switch use) refused for channels others own."""
    count = len(owners)
    owned = (
        "1 route is owned by another process"
        if count == 1
        else f"{count} routes are owned by other processes"
    )
    lines = "\n".join(f"  channel {m.channel} — {describe_holder(m)}" for m in owners)
    return (
        f"open_all on switch {resource_name} (role '{role}') refused: {owned}:\n{lines}\n"
        "Fix: run it when those steps have finished. To open only your own routes, "
        "no call is needed: they open at step end."
    )


def _holder_meta(
    role: str, station_definition: str, session_id: UUID | None, key_session: UUID
) -> ResourceMeta:
    return ResourceMeta(
        pid=os.getpid(),
        session_id=session_id or key_session,
        station_definition=station_definition,
        role=role,
        acquired_at=datetime.now(tz=UTC),
        site=get_current_site_name() or "",
    )


def _take_gate(resource_name: str, meta: ResourceMeta, timeout: float) -> BaseFileLock:
    try:
        return acquire_resource(gate_key(resource_name), meta, timeout=timeout)
    except ResourceInUse as exc:
        raise RouteConflictError(
            f"switch {resource_name} (role '{meta.role}'): the command gate is held by another "
            f"process. Waited {timeout:g} s."
        ) from exc


_RETRY_SECONDS = 0.05
_GATE_POLL_SECONDS = 0.25


def _take_gate_for(resource_name: str, meta: ResourceMeta, timeout: float) -> BaseFileLock:
    """The command gate for a take with the caller's *timeout*. The gate guards one short
    command and is not a reservation: a positive timeout waits that long, ``0`` and a negative
    one wait for it as long as it is held (the channel check that follows is still answered
    at once for ``0``)."""
    if timeout > 0:
        return _take_gate(resource_name, meta, timeout)
    while True:
        try:
            return _take_gate(resource_name, meta, _GATE_POLL_SECONDS)
        except RouteConflictError:
            continue


def take_whole_switch(
    resource_name: str,
    role: str,
    *,
    station_definition: str = "",
    session_id: UUID | None = None,
    timeout: float = 30.0,
) -> BaseFileLock:
    """Take the whole-switch key.

    With ``timeout >= 0`` it refuses at once while another process owns or has reserved any
    channel (the gate waits ``timeout``; with 0 it waits for the gate as long as it is held). With
    ``timeout < 0`` it waits, without limit, until no other process owns or has reserved a
    channel or holds the whole switch.
    The check and the take happen under the command gate, so no route can close between
    them; a route that closes later waits for the key.

    Raises:
        RouteConflictError: With the open_all refusal text when channels are owned elsewhere
            (``timeout >= 0`` only).
    """
    meta = _holder_meta(role, station_definition, session_id, _KEY_SESSION)
    waiting = timeout < 0
    while True:
        gate = _take_gate_for(resource_name, meta, timeout)
        try:
            owners = other_route_owners(resource_name) + other_reservations(resource_name)
            if owners and not waiting:
                raise RouteConflictError(
                    open_all_refused_message(
                        resource_name, role, sorted(owners, key=lambda m: m.channel)
                    ),
                    owners[0],
                )
            if not owners:
                try:
                    return acquire_resource(whole_switch_key(resource_name), meta, timeout=0)
                except ResourceInUse as exc:
                    if not waiting:
                        raise RouteConflictError(
                            f"switch {resource_name} (role '{role}') is already in use as a "
                            "whole by another process.",
                            exc.holder,
                        ) from exc
        finally:
            drop_key(gate_key(resource_name), gate)
        time.sleep(_RETRY_SECONDS)


def take_channels(
    resource_name: str,
    role: str,
    channels: Iterable[str],
    *,
    station_definition: str = "",
    session_id: UUID | None = None,
    timeout: float = -1,
) -> list[tuple[str, BaseFileLock]]:
    """Reserve *channels* of a switch, all or none, waiting for other processes.

    Waits (``timeout < 0``: without limit) while another process has the whole switch or has
    reserved one of the channels. Nothing is held while it waits. Re-taking a channel this
    process already holds never waits. Returns the keys taken, to hand to :func:`drop_key`.

    Raises:
        RouteConflictError: A bounded ``timeout`` ran out.
    """
    wanted = sorted(set(channels))
    meta = _holder_meta(role, station_definition, session_id, _KEY_SESSION)
    deadline = None if timeout < 0 else time.monotonic() + timeout
    while True:
        gate = _take_gate_for(resource_name, meta, timeout)
        taken: list[tuple[str, BaseFileLock]] = []
        blocked = ""
        holder: ResourceMeta | None = None
        try:
            if whole := other_whole_switch_holders(resource_name):
                holder = whole[0]
                blocked = f"switch {resource_name} is in use as a whole by another process"
            else:
                for channel in wanted:
                    key = reserve_key(resource_name, channel)
                    try:
                        lock = acquire_resource(
                            key, meta.model_copy(update={"channel": channel}), timeout=0
                        )
                    except ResourceInUse as exc:
                        holder = exc.holder
                        whom = "another process" if holder is None else describe_holder(holder)
                        blocked = f"channel {channel} on switch {resource_name} is held by {whom}"
                        break
                    taken.append((key, lock))
            if not blocked:
                return taken
            for key, lock in reversed(taken):
                drop_key(key, lock)
        except BaseException:
            for key, lock in reversed(taken):
                drop_key(key, lock)
            raise
        finally:
            drop_key(gate_key(resource_name), gate)
        if deadline is not None and time.monotonic() >= deadline:
            raise RouteConflictError(
                f"cannot reserve switch {resource_name} (role '{role}'): {blocked}", holder
            )
        time.sleep(_RETRY_SECONDS)


_KEY_SESSION = UUID(int=0)


_SWITCH_CALLS = frozenset({"close_channels", "open_channels", "open_all"})
_MOCK_CONTROLS = frozenset({"reset_mock_state", "set_mock_value"})


def open_after_failed_close(
    switch: Any, role: str, channels: list[str], failure: BaseException
) -> bool:
    """Try once to open what a ``close_channels`` that raised may have left closed.

    True when the opening returned. Otherwise *failure* gets a note that says so.
    """
    try:
        switch.open_channels(channels)
    except BaseException as exc:
        failure.add_note(
            f"Opening channels {channels} of `{role}` failed too ({exc}): "
            "the relay may still be closed."
        )
        return False
    return True


def stuck_channels_message(
    role: str,
    channels: Iterable[str],
    failure: BaseException,
    notes: Iterable[Path] = (),
) -> str:
    """The error for channels left closed that could not be opened. *notes* are the files
    that record them, on a switch with a resource name."""
    message = (
        f"channel(s) {', '.join(sorted(channels))} of switch `{role}` were left closed and "
        f"could not be opened ({failure}): they may still be closed, and nothing more is "
        "closed on this switch until they open."
    )
    files = ", ".join(str(note) for note in notes)
    if files:
        message += (
            " If one can never open, such as a channel the switch doesn't have: check the "
            f"relays by hand, then delete {files}."
        )
    return message


class SwitchRecords:
    """Which channels this run's switches have closed, from the calls made on their drivers.

    Only the three :class:`SwitchDriver` methods say what they close and open. After any other
    call, or a property set, nothing recorded as closed can be relied on: it is forgotten, and
    what isn't recorded as closed can't be read until the next ``open_all``.
    """

    def __init__(self) -> None:
        self._closed: dict[str, set[str]] = {}
        self._unread: set[str] = set()
        self._taken: set[str] = set()  # the switches the running test took itself

    def begin_test(self, roles: Iterable[str]) -> None:
        """Start a test that takes the instruments of *roles* itself."""
        self._taken = set(roles)

    def closed(self, role: str, channels: Iterable[str]) -> None:
        self._closed.setdefault(role, set()).update(channels)

    def opened(self, role: str, channels: Iterable[str]) -> None:
        self._closed.get(role, set()).difference_update(channels)

    def before_call(
        self,
        role: str,
        method: str,
        args: tuple[Any, ...] = (),
        kwargs: dict[str, Any] | None = None,
    ) -> None:
        """A call on the driver of *role* starts (``method`` is empty for a property set)."""
        if method in _MOCK_CONTROLS:  # TesterKit's own calls on a mock: they move no relay
            return
        if method not in _SWITCH_CALLS:  # TesterKit's routes make none of these
            self._taken.add(role)
            self._closed.pop(role, None)
            self._unread.add(role)
        elif method != "open_all":
            # Forgotten before the switch answers: a call that raises leaves them unsure.
            channels = args[0] if args else (kwargs or {}).get("channels")
            if isinstance(channels, (list, tuple, set)):
                self.opened(role, [str(channel) for channel in channels])
            else:
                self._closed.pop(role, None)

    def after_call(
        self, role: str, method: str, args: tuple[Any, ...], kwargs: dict[str, Any]
    ) -> None:
        """A call on the driver of *role* returned: note what it closed or opened."""
        if method == "open_all":
            self._closed.pop(role, None)
            self._unread.discard(role)
        elif method in _SWITCH_CALLS:
            channels = args[0] if args else kwargs.get("channels")
            if not isinstance(channels, (list, tuple, set)):
                self._unread.add(role)
                return
            note = self.closed if method == "close_channels" else self.opened
            note(role, [str(channel) for channel in channels])

    def is_closed(self, role: str, channels: Iterable[str]) -> bool:
        return set(channels) <= self._closed.get(role, set())

    def cannot_read(self, role: str) -> bool:
        """True when the running test takes switch *role* itself and drives it in a way that
        says nothing about which channels are closed."""
        return role in self._unread and role in self._taken


@runtime_checkable
class SwitchDriver(Protocol):
    """Protocol for switch/relay matrix drivers.

    Implementations close/open named channels (crosspoints) on a
    switch matrix. Channel names are opaque strings matching the
    fixture YAML — the driver maps them to hardware commands.

    Example implementation for SCPI matrix::

        class ScpiMatrix:
            def close_channels(self, channels: list[str]) -> None:
                self.write(f"ROUT:CLOS (@{','.join(channels)})")

            def open_channels(self, channels: list[str]) -> None:
                self.write(f"ROUT:OPEN (@{','.join(channels)})")

            def open_all(self) -> None:
                self.write("ROUT:OPEN:ALL")
    """

    def close_channels(self, channels: list[str]) -> None:
        """Close (connect) the specified switch channels."""
        ...

    def open_channels(self, channels: list[str]) -> None:
        """Open (disconnect) the specified switch channels."""
        ...

    def open_all(self) -> None:
        """Open all channels on the switch (safe state)."""
        ...


class SwitchGuard:
    """Wraps a real switch driver; forwards everything and gates ``open_all``.

    ``open_all`` opens relays other processes' routes depend on, so under the
    switch's command gate it refuses while another process owns a channel.
    Everything else (``close_channels``, ``open_channels``, any other attribute)
    passes straight through.
    """

    def __init__(
        self,
        switch: Any,
        resource_name: str,
        role: str,
        *,
        station_definition: str = "",
        session_id: UUID | None = None,
        lock_timeout: float = 30.0,
    ) -> None:
        self._switch = switch
        self._resource_name = resource_name
        self._role = role
        self._station_definition = station_definition
        self._session_id = session_id
        self._lock_timeout = lock_timeout

    def __getattr__(self, name: str) -> Any:
        return getattr(self._switch, name)

    def __setattr__(self, name: str, value: Any) -> None:
        # The guard's own state is underscore-prefixed; every other write is the driver's.
        if name.startswith("_"):
            object.__setattr__(self, name, value)
        else:
            setattr(self._switch, name, value)

    def __delattr__(self, name: str) -> None:
        if name.startswith("_"):
            object.__delattr__(self, name)
        else:
            delattr(self._switch, name)

    def __repr__(self) -> str:
        return f"SwitchGuard({self._switch!r})"

    def close_channels(self, channels: list[str]) -> None:
        self._switch.close_channels(channels)

    def open_channels(self, channels: list[str]) -> None:
        self._switch.open_channels(channels)

    def open_all(self) -> None:
        """Open every channel, unless another process owns one (``RouteConflictError``)."""
        meta = _holder_meta(self._role, self._station_definition, self._session_id, _KEY_SESSION)
        deadline = time.monotonic() + self._lock_timeout
        gate = _take_gate(self._resource_name, meta, max(deadline - time.monotonic(), 0.05))
        try:
            owners = other_route_owners(self._resource_name)
            if owners:
                raise RouteConflictError(
                    open_all_refused_message(self._resource_name, self._role, owners)
                )
            self._switch.open_all()
        finally:
            drop_key(gate_key(self._resource_name), gate)


class TurnSwitchGuard:
    """Wraps a mocked switch's own stand-in that takes turns through the instrument server.

    The server holds the switch's reservation and its channel owners; ``open_all`` is asked of
    it first, so it is refused while another site owns a channel, as for a real switch. Every
    other attribute is the stand-in's.
    """

    def __init__(self, stand_in: Any, turns: Any) -> None:
        object.__setattr__(self, "_stand_in", stand_in)
        object.__setattr__(self, "_turns", turns)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._stand_in, name)

    def __setattr__(self, name: str, value: Any) -> None:
        setattr(self._stand_in, name, value)

    def __delattr__(self, name: str) -> None:
        delattr(self._stand_in, name)

    def __repr__(self) -> str:
        return f"TurnSwitchGuard({self._stand_in!r})"

    def open_all(self) -> None:
        """Open every channel of this site's stand-in, unless another site owns one."""
        self._turns.open_all()
        self._stand_in.open_all()
