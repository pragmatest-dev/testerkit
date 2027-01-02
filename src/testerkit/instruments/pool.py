"""Internal instrument lifecycle pool.

Consolidates lock → connect → verify → wrap → disconnect logic shared
by the pytest plugin's ``instruments`` fixture and ``testerkit.connect()``.
This is NOT a user-facing API.
"""

from __future__ import annotations

import contextlib
import functools
import os
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from filelock import BaseFileLock
from pydantic import ValidationError

from testerkit.config_errors import ConfigError
from testerkit.data.event_log import EventLog
from testerkit.data.events import (
    InstrumentConnected,
    InstrumentDisconnected,
    InstrumentIdentityVerified,
    InstrumentReleased,
    InstrumentReserved,
)
from testerkit.execution._state import get_current_site_name
from testerkit.instruments.lifecycle import (
    IdentityMismatch,
    check_identity,
    disconnect,
    identity_mismatch_message,
    load_and_connect,
    require_driver_class,
    verify_and_wrap,
)
from testerkit.instruments.loader import apply_asset_calibration
from testerkit.instruments.locks import (
    ReservationError,
    ResourceInUse,
    ResourceMeta,
    acquire_resource,
    disown,
    note_run,
    release_resource,
)
from testerkit.instruments.observer import DriverObserver, InstrumentEventBuilder
from testerkit.instruments.observers import detect_driver_library, get_observer_class
from testerkit.instruments.server import RemoteInstrumentProxy, connect_to_server
from testerkit.instruments.switch import (
    RouteConflictError,
    SwitchGuard,
    SwitchRecords,
    TurnSwitchGuard,
    drop_key,
    take_channels,
    take_whole_switch,
    whole_switch_key,
)
from testerkit.models.catalog import InstrumentDefinition
from testerkit.models.instrument import (
    SERVED_IDENTITIES,
    InstrumentInfo,
    InstrumentRecord,
    ServedIdentity,
)
from testerkit.models.station import StationInstrumentConfig
from testerkit.models.test_config import FixtureDefinition, is_switch
from testerkit.store import resolve_catalog_ref

# Between two tries for a switch that another run uses.
_RETRY_SECONDS = 0.05
# How long a waiting step waits for the holder's name before it says who that is.
_NAMED_SECONDS = 0.5

# How the multi-site orchestrator tells its site processes which roles an instrument server
# serves: the server's address, the served role names, and each role's identity check.
SERVER_ENV = "_TESTERKIT_INSTRUMENT_SERVER"
SHARED_ROLES_ENV = "_TESTERKIT_SHARED_ROLES"
SHARED_IDENTITY_ENV = "_TESTERKIT_SHARED_IDENTITY"


@dataclass
class Held:
    """What one :meth:`InstrumentPool.reserve_all` took, in the order it took it.

    Each entry is ``(role, channels)``: a role reserved as an instrument (or a whole switch)
    has no channels, a switch's channels come with its role. :meth:`InstrumentPool.release_all`
    gives them back in the reverse order.
    """

    taken: list[tuple[str, tuple[str, ...]]] = field(default_factory=list)

    @property
    def roles(self) -> list[str]:
        """The roles reserved as instruments or whole switches, in the order taken."""
        return [role for role, channels in self.taken if not channels]

    def __bool__(self) -> bool:
        return bool(self.taken)


class InstrumentPool:
    """Manages instrument lifecycle: lock, connect, verify, wrap, disconnect.

    Used internally by both the pytest plugin and StationConnection.
    """

    def __init__(
        self,
        session_id: UUID | None,
        event_log: EventLog | None,
        channel_store: Any | None,
        mock_all: bool = False,
        station_definition: str = "",
        run_id: UUID | None = None,
        defer_reservation_events: bool = False,
        fixture: FixtureDefinition | None = None,
    ) -> None:
        self._fixture = fixture  # the run's chosen one: what it routes through is a switch
        self._session_id = session_id or UUID(int=0)
        # A test reserves before its setup, which for the first test is before the run opens:
        # its reservation events wait here for the run id (the pytest plugin's pool).
        self._defer_reservation_events = defer_reservation_events
        self._deferred_events: list[InstrumentReserved | InstrumentReleased] = []
        # While a take that needs several things tries them, its events wait here: they go out
        # only when everything was taken, so a try that gives back leaves no trace.
        self._captured: list[InstrumentReserved | InstrumentReleased] | None = None
        self._event_log = event_log
        self._channel_store = channel_store
        self._mock_all = mock_all
        self._station_definition = station_definition
        self._run_id = run_id
        note_run(self._session_id, run_id)
        self._active: dict[str, Any] = {}
        self._ended = False  # the run is being ended (Ctrl-\\): nothing connects any more
        self._records: dict[str, InstrumentRecord] = {}
        self._locks: dict[str, BaseFileLock] = {}
        self._remote_proxies: dict[str, Any] = {}
        # Mocked roles that take turns through the server: they keep their own mock, and
        # the server only grants the turns (so they are in ``_remote_proxies`` for reserving,
        # but never reached through it).
        self._turn_roles: set[str] = set()
        self._reservation_counts: dict[str, int] = {}
        # Each role's own share of its file lock's refcount: two roles on one resource share
        # one lock, and neither may release the other's share.
        self._lock_counts: dict[str, int] = {}
        self._switch_roles: dict[str, str] = {}  # guarded switch role → resource name
        self.switch_records = SwitchRecords()
        self._whole_switch_locks: dict[str, tuple[BaseFileLock, int]] = {}
        # Channels reserved on a local switch: (resource, channel) → the keys taken, one per hold.
        self._channel_holds: dict[tuple[str, str], list[tuple[str, BaseFileLock]]] = {}
        # Channels this pool reserved by (resource, channel), served or not: how often.
        self._channel_counts: dict[tuple[str, str], int] = {}

    @property
    def session_id(self) -> UUID:
        """The session this pool's reservations belong to."""
        return self._session_id

    @property
    def active(self) -> dict[str, Any]:
        return self._active

    def refuse_connections(self) -> None:
        """The run is being ended: a connect that has not finished is undone and none starts."""
        self._ended = True

    @property
    def records(self) -> dict[str, InstrumentRecord]:
        return self._records

    @property
    def switch_roles(self) -> dict[str, str]:
        """Guarded switch roles and their resource names."""
        return dict(self._switch_roles)

    def bind_run(self, run_id: UUID) -> None:
        """Events from here on carry the run id; connects before the run carried none.

        Reservation events held back until now go out with it.
        """
        self._run_id = run_id
        note_run(self._session_id, run_id)
        held, self._deferred_events = self._deferred_events, []
        for event in held:
            self._emit_reservation(event.model_copy(update={"run_id": run_id}))

    def _emit_reservation(self, event: InstrumentReserved | InstrumentReleased) -> None:
        """Emit a reservation event, or hold it back until the run opens when the pool defers."""
        if self._event_log is None:
            return
        if self._captured is not None:
            self._captured.append(event)
            return
        if self._defer_reservation_events and self._run_id is None:
            self._deferred_events.append(event)
            return
        self._event_log.emit(event)

    def remote_proxy(self, role: str) -> Any | None:
        """The raw instrument-server proxy of a served *role*, or ``None``.

        Raw, so a call through it is not recorded as a driver command by the observer wrapper.
        A mocked role that only takes turns has none: its calls go to its own mock.
        """
        if role in self._turn_roles:
            return None
        return self._remote_proxies.get(role)

    def connect(
        self,
        role: str,
        record: InstrumentRecord,
        inst_config: StationInstrumentConfig | None = None,
        *,
        driver: Any = None,
    ) -> Any:
        """Load → connect → verify → wrap → emit InstrumentConnected. No lock acquired.

        *driver* is an already connected driver the session made earlier (an active fixture's,
        read for its serial before the run): the pool uses it instead of connecting again and
        owns its disconnect from here on.

        Idempotent: if the role is already active, returns the existing driver.
        If the role is served by a remote instrument server, delegates to
        ``_acquire_remote`` (proxy, no local connection, no lock).
        """
        if role in self._active:
            return self._active[role]
        if self._ended:
            raise RuntimeError(f"the run is being ended: instrument {role!r} does not connect")

        use_mock = self._mock_all or record.mocked
        if role in served_roles() and not use_mock:
            inst = self._acquire_remote(role, record, os.environ[SERVER_ENV])
            if is_switch(role, inst_config, self._fixture):
                self._record_switch_calls(inst)
            return inst
        record.mocked = use_mock
        mock_config = (inst_config.mock_config if inst_config else None) or {}

        # A handed-over driver is the pool's from here: a failure below disconnects it.
        try:
            definition = _resolve_definition(record) if not use_mock else None
            driver_class = _resolve_driver_class(record, definition) if not use_mock else None
        except BaseException:
            if driver is not None:
                disconnect(driver, role, record.resource_name)
            raise
        if driver is None:
            driver = load_and_connect(
                record,
                mock=use_mock,
                mock_config=mock_config,
                driver_class=driver_class,
            )

        try:
            expected = _expected_identity(record, definition)
            if not use_mock:
                try:
                    compared = check_identity(driver, role, record, expected)
                except IdentityMismatch as exc:
                    self._emit_identity(role, expected, record, exc.mismatches)
                    raise
                self._emit_identity(role, compared, record, [])
                apply_asset_calibration(record)
            observer = self._build_observer(role, record, driver, driver_class)
            inst = verify_and_wrap(
                driver, role, record, self._event_log, self._session_id, observer=observer
            )
            if is_switch(role, inst_config, self._fixture):
                self._record_switch_calls(inst)
        except BaseException:
            disconnect(driver, role, record.resource_name)
            raise

        if not use_mock and record.resource_name and is_switch(role, inst_config, self._fixture):
            inst = SwitchGuard(
                inst,
                record.resource_name,
                role,
                station_definition=self._station_definition,
                session_id=self._session_id,
            )
            self._switch_roles[role] = record.resource_name

        if use_mock and role in served_roles():
            inst = self._take_turns_through_server(role, inst, inst_config)

        self._active[role] = inst
        self._records[role] = record
        self._emit_connected(role, record)
        if self._ended:  # the end of the run listed what to disconnect before this one was in
            self.disconnect(role)
            raise RuntimeError(f"the run is being ended: instrument {role!r} was disconnected")
        return inst

    def _record_switch_calls(self, inst: Any) -> None:
        """Note what a switch's driver is told to close and open (:class:`SwitchRecords`)."""
        from testerkit.instruments.proxy import InstrumentProxy  # cycle

        if type(inst) is InstrumentProxy:
            object.__setattr__(inst, "_switch_records", self.switch_records)

    def _take_turns_through_server(
        self, role: str, stand_in: Any, inst_config: StationInstrumentConfig | None
    ) -> Any:
        """Reserve a mocked, shared role through the server like a real one, and keep using this
        site's own mock.

        The server holds the role's own reservation (`mock:<role>`, no lock file); a switch's
        ``open_all`` is first asked of the server, which refuses it while another site owns a
        channel, as for a real switch.
        """
        proxy = RemoteInstrumentProxy(connect_to_server(os.environ[SERVER_ENV]), role)
        try:
            proxy.connect(self._holder_meta(role))
        except BaseException:
            proxy.disconnect()
            raise
        self._remote_proxies[role] = proxy
        self._turn_roles.add(role)
        if is_switch(role, inst_config, self._fixture):
            return TurnSwitchGuard(stand_in, proxy)
        return stand_in

    def reservation_order_key(self, role: str) -> tuple[str, str]:
        """The sort key that orders roles by the resource they reserve, then by name.

        Every step acquires its roles in this order, so two steps that need the same pair of
        resources never wait on each other.
        """
        record = self._records.get(role)
        resource = record.resource_name if record is not None else None
        return (resource or role, role)

    def _resource_of(self, role: str) -> str:
        record = self._records.get(role)
        return (record.resource_name if record is not None else "") or role

    def _is_channel_keyed(self, role: str) -> bool:
        """True when a reservation of channels on *role* takes a key or asks the server."""
        record = self._records.get(role)
        if record is None:
            return False
        return role in self._remote_proxies or not (record.mocked or not record.resource_name)

    def reserve_all(
        self,
        roles: Iterable[str],
        switches: Iterable[str] = (),
        channels: Iterable[tuple[str, str]] = (),
        *,
        step_index: int | None = None,
        step_retry: int | None = None,
        on_wait: Callable[[str, Exception], None] | None = None,
    ) -> Held:
        """Reserve everything a step takes before it starts: all together, waiting without limit.

        *roles* are reserved as instruments, *switches* as whole switches, *channels*
        (``(switch_role, channel)``) one switch's channels at a time. Channels of a switch taken
        whole, or of a switch whose resource another role of this pool already names, are not
        taken twice.

        Re-taking something this pool holds never waits. Of what is left, the step takes either
        all or none: when something is held by another, what was already taken is given back,
        and the step waits for that one holding none of them (it keeps only what this pool held
        before). The entries are tried instruments by resource, then switches by address, a whole
        switch before the channels of the same switch, channels sorted.

        On a failure what was already taken is released and the error propagates.

        *on_wait* is told once per role the step has to wait for, before the wait: the role and
        the refusal, which names the holder when it is known.
        """
        plan: list[tuple[tuple[Any, ...], str, tuple[str, ...]]] = []
        for role in set(roles):
            plan.append(((0, self._resource_of(role), 0, "", role), role, ()))
        whole_resources = set()
        for role in set(switches):
            whole_resources.add(self._resource_of(role))
            plan.append(((1, self._resource_of(role), 0, "", role), role, ()))
        by_resource: dict[str, tuple[str, set[str]]] = {}
        for switch_role, channel in sorted(set(channels)):
            resource = self._resource_of(switch_role)
            if resource in whole_resources or not self._is_channel_keyed(switch_role):
                continue
            by_resource.setdefault(resource, (switch_role, set()))[1].add(channel)
        for resource, (switch_role, group) in by_resource.items():
            plan.append(((1, resource, 1, "", switch_role), switch_role, tuple(sorted(group))))
        entries = [(role, group) for _, role, group in sorted(plan, key=lambda entry: entry[0])]
        held = Held()
        try:
            # What this pool holds already is taken again first: it never waits.
            again = [entry for entry in entries if self._holds_entry(*entry)]
            lacking = [entry for entry in entries if not self._holds_entry(*entry)]
            for role, group in again:
                self._take_entry(role, group, -1, step_index, step_retry)
                held.taken.append((role, group))
            if len(lacking) <= 1 and on_wait is None:
                for role, group in lacking:
                    self._take_entry(role, group, -1, step_index, step_retry)
                    held.taken.append((role, group))
            else:
                self._take_together(lacking, held, step_index, step_retry, on_wait)
        except BaseException:
            self.release_all(held, step_index=step_index, step_retry=step_retry)
            raise
        return held

    def _holds_entry(self, role: str, group: tuple[str, ...]) -> bool:
        """True when this pool holds *role* (or *group* of its channels) already."""
        if group:
            return all(
                self._channel_counts.get((self._resource_of(role), channel), 0) > 0
                for channel in group
            )
        if role in self._switch_roles:
            return self._reservation_counts.get(role, 0) > 0
        return self.holds_resource(role)

    def _take_entry(
        self,
        role: str,
        group: tuple[str, ...],
        timeout: float,
        step_index: int | None,
        step_retry: int | None,
    ) -> None:
        if group:
            self.reserve_channels(role, group, timeout)
        else:
            self.reserve(role, timeout, step_index=step_index, step_retry=step_retry)

    def _take_together(
        self,
        entries: list[tuple[str, tuple[str, ...]]],
        held: Held,
        step_index: int | None,
        step_retry: int | None,
        on_wait: Callable[[str, Exception], None] | None = None,
    ) -> None:
        """Take every one of *entries* or wait holding none of them.

        Each try takes them in order without waiting. When one is held by another, everything
        taken is given back and this waits for that one alone. Once it is free it is kept,
        not given back, while the others are tried again, so a step that waited for it is not
        passed by a site that needs only that one. Reservation events go out once, when all
        were taken, and the wait is charged to the entry that blocked last.
        """
        blocker: str | None = None
        waited_since = 0.0
        carry: tuple[str, tuple[str, ...]] | None = None
        taken = Held()
        told: set[str] = set()
        try:
            self._captured = []
            while True:
                if carry is not None:
                    taken.taken.append(carry)
                    carry = None
                blocked: tuple[str, tuple[str, ...]] | None = None
                refusal: Exception | None = None
                for entry in entries:
                    if entry in taken.taken:
                        continue
                    try:
                        self._take_entry(*entry, 0, step_index, step_retry)
                    except (ResourceInUse, RouteConflictError) as exc:
                        blocked, refusal = entry, exc
                        break
                    taken.taken.append(entry)
                if blocked is None:
                    events, self._captured = self._captured, None
                    held.taken.extend(entry for entry in entries if entry in taken.taken)
                    taken.taken.clear()
                    waited_seconds = time.monotonic() - waited_since if blocker else 0.0
                    for event in events:
                        if (
                            isinstance(event, InstrumentReserved)
                            and event.instrument_role == blocker
                        ):
                            event = event.model_copy(update={"waited_seconds": waited_seconds})
                        self._emit_reservation(event)
                    return
                self.release_all(taken, step_index=step_index, step_retry=step_retry)
                self._captured = []
                if blocker is None:
                    waited_since = time.monotonic()
                blocker = blocked[0]
                if on_wait is not None and refusal is not None and blocker not in told:
                    if getattr(refusal, "holder", None) is None:
                        # Another waiter is taking it just now: its note says who a moment later.
                        try:
                            self._take_entry(*blocked, _NAMED_SECONDS, step_index, step_retry)
                            carry = blocked
                            continue
                        except (ResourceInUse, RouteConflictError) as exc:
                            refusal = exc
                            self._captured = []
                    told.add(blocker)
                    on_wait(blocker, refusal)
                self._take_entry(*blocked, -1, step_index, step_retry)
                carry = blocked
        finally:
            self._captured = None
            if carry is not None:
                taken.taken.append(carry)
            self.release_all(taken, step_index=step_index, step_retry=step_retry)

    def release_all(
        self, held: Held, *, step_index: int | None = None, step_retry: int | None = None
    ) -> None:
        """Give back what :meth:`reserve_all` took, last taken first, and empty *held*.

        Each entry is released even when one before it raised; the first error propagates.
        """
        failure: BaseException | None = None
        while held.taken:
            role, group = held.taken.pop()
            try:
                if group:
                    self.release_channels(role, group)
                else:
                    self.release_reservation(role, step_index=step_index, step_retry=step_retry)
            except Exception as exc:
                failure = failure or exc
        if failure is not None:
            raise failure

    def reserve_channels(
        self, switch_role: str, channels: Iterable[str], timeout: float = -1
    ) -> None:
        """Reserve *channels* of a switch for the holder's test; waits without limit by default.

        A switch with no resource (mocked) has nothing to reserve. A served switch is asked of
        its server, which holds the channels for this client.
        """
        wanted = sorted(set(channels))
        record = self._records.get(switch_role)
        if record is None or not wanted:
            return
        if switch_role in self._remote_proxies:
            raw = self._remote_proxies.get(switch_role)
            if raw is not None:
                raw.reserve_channels(wanted, self._holder_meta(switch_role), timeout)
                self._count_channels(switch_role, wanted, 1)
            return
        if record.mocked or not record.resource_name:
            return
        keys = take_channels(
            record.resource_name,
            switch_role,
            wanted,
            station_definition=self._station_definition,
            session_id=self._session_id,
            timeout=timeout,
        )
        for channel, taken in zip(wanted, keys, strict=True):
            self._channel_holds.setdefault((record.resource_name, channel), []).append(taken)
        self._count_channels(switch_role, wanted, 1)

    def _count_channels(self, switch_role: str, channels: Iterable[str], step: int) -> None:
        for channel in channels:
            key = (self._resource_of(switch_role), channel)
            count = self._channel_counts.get(key, 0) + step
            if count > 0:
                self._channel_counts[key] = count
            else:
                self._channel_counts.pop(key, None)

    def holds_channel(self, switch_role: str, channel: str) -> bool:
        """True when this pool has *channel* of *switch_role* reserved, or the switch has
        nothing to reserve (mocked or without a resource)."""
        return not self._is_channel_keyed(switch_role) or (
            self._channel_counts.get((self._resource_of(switch_role), channel), 0) > 0
        )

    def holds_resource(self, role: str, resource: str | None = None) -> bool:
        """True when this pool holds a reservation of *role* or of any role that names the
        same resource. A role the pool has no record of yet is looked up by its *resource*."""
        resource = resource or self._resource_of(role)
        return any(
            count > 0 and self._resource_of(other) == resource
            for other, count in self._reservation_counts.items()
        )

    def release_channels(self, switch_role: str, channels: Iterable[str]) -> None:
        """Give back one reservation of each of *channels* of a switch."""
        wanted = sorted(set(channels))
        record = self._records.get(switch_role)
        if record is None:
            return
        if switch_role in self._remote_proxies:
            raw = self._remote_proxies.get(switch_role)
            if raw is not None:
                self._count_channels(
                    switch_role, wanted, -1
                )  # first: an interrupted release is sent
                raw.release_channels(wanted)
            return
        for channel in reversed(wanted):
            holds = self._channel_holds.get((record.resource_name, channel))
            if holds:
                key, lock = holds.pop()
                drop_key(key, lock)
                if not holds:
                    del self._channel_holds[(record.resource_name, channel)]
        self._count_channels(switch_role, wanted, -1)

    def own_locks(self, roles: Iterable[str]) -> dict[str, BaseFileLock]:
        """The lock files this pool holds for *roles*, by key: addresses and whole switches."""
        found: dict[str, BaseFileLock] = {}
        for role in roles:
            if role in self._locks:
                found[self._resource_of(role)] = self._locks[role]
            if role in self._whole_switch_locks:
                found[whole_switch_key(self._switch_roles[role])] = self._whole_switch_locks[role][
                    0
                ]
        return found

    def lend_locks(self, roles: Iterable[str]) -> None:
        """An instrument server holds these roles' lock files from now on: this pool no longer
        does, and counts no reservation of them (it reserves through the server instead)."""
        roles = list(roles)
        for lock in self.own_locks(roles).values():
            disown(lock)
        for role in roles:
            for table in (self._locks, self._lock_counts, self._whole_switch_locks):
                table.pop(role, None)
            self._reservation_counts.pop(role, None)

    def connect_proxies(
        self, roles: Iterable[str], address: tuple[str, int]
    ) -> dict[str, RemoteInstrumentProxy]:
        """This session's own connections to the server it starts, one per role; each tells the
        server who this client is, as a site's does."""
        proxies: dict[str, RemoteInstrumentProxy] = {}
        try:
            for role in roles:
                proxies[role] = RemoteInstrumentProxy(address, role)
                proxies[role].connect(self._holder_meta(role))
        except BaseException:
            for proxy in proxies.values():
                proxy.disconnect()
            raise
        return proxies

    def hand_over(self, proxies: dict[str, RemoteInstrumentProxy]) -> None:
        """This process serves these roles now: it reserves them through the server like any
        other client, and the server holds their lock files. The drivers stay connected here."""
        self._remote_proxies.update(proxies)
        self.lend_locks(proxies)
        for role in proxies:
            self._switch_roles.pop(role, None)

    def _holder_meta(self, role: str) -> ResourceMeta:
        return ResourceMeta(
            pid=os.getpid(),
            session_id=self._session_id,
            station_definition=self._station_definition,
            role=role,
            acquired_at=datetime.now(UTC),
            site=get_current_site_name() or "",
            run_id=str(self._run_id or ""),
        )

    def note_record(self, role: str, record: InstrumentRecord) -> None:
        """Know *role* by its record before it connects, so that it can be reserved first."""
        self._records.setdefault(role, record)

    def holds_reservation(self, role: str) -> bool:
        """True while this process holds a reservation of *role* (any number of counts).

        Counts every :meth:`reserve` of an attached role, including mocked,
        resource-less and remote roles that take no file lock.
        """
        return self._reservation_counts.get(role, 0) > 0

    def reserve(
        self,
        role: str,
        timeout: float = 0,
        *,
        step_index: int | None = None,
        step_retry: int | None = None,
    ) -> None:
        """Reserve an attached role for a step; see :meth:`_lock_role` for the locking rules.

        A step that reserves a (non-mocked) switch role uses the whole switch: it also
        takes the switch's whole-switch key, which fails with ``RouteConflictError``
        while another process owns a channel and makes other processes' routes wait.
        """
        if role in self._switch_roles and timeout < 0:
            self._wait_for_switch(role, step_index=step_index, step_retry=step_retry)
        else:
            self._lock_role(role, timeout, step_index=step_index, step_retry=step_retry)
            if role in self._switch_roles:
                try:
                    self._take_whole_switch(role, timeout)
                except BaseException:
                    self._unlock_role(role, step_index=step_index, step_retry=step_retry)
                    raise
        if role in self._records:
            self._reservation_counts[role] = self._reservation_counts.get(role, 0) + 1

    def _wait_for_switch(
        self, role: str, *, step_index: int | None, step_retry: int | None
    ) -> None:
        """Take a switch's address and the whole switch, waiting without limit but holding neither.

        Another role can name the same address (a meter with relays). A run that kept the
        address while it waited for the whole switch, and one that kept a channel while it
        waited for the address, would wait for each other for ever. The reservation event goes
        out once, with the whole wait.
        """
        started = time.monotonic()
        outer = self._captured
        try:
            while True:
                self._captured = events = []
                self._lock_role(role, -1, step_index=step_index, step_retry=step_retry)
                try:
                    self._take_whole_switch(role, 0)
                    break
                except BaseException as exc:
                    self._unlock_role(role, step_index=step_index, step_retry=step_retry)
                    if not isinstance(exc, RouteConflictError):
                        raise
                time.sleep(_RETRY_SECONDS)
        finally:
            self._captured = outer
        waited_seconds = time.monotonic() - started
        for event in events:
            self._emit_reservation(event.model_copy(update={"waited_seconds": waited_seconds}))

    def _take_whole_switch(self, role: str, timeout: float) -> None:
        resource = self._switch_roles[role]
        lock = take_whole_switch(
            resource,
            role,
            station_definition=self._station_definition,
            session_id=self._session_id,
            timeout=timeout,
        )
        _, count = self._whole_switch_locks.get(role, (lock, 0))
        self._whole_switch_locks[role] = (lock, count + 1)

    def _release_whole_switch(self, role: str) -> None:
        lock, count = self._whole_switch_locks[role]
        key = whole_switch_key(self._switch_roles[role])
        if count > 1:
            release_resource(key, lock)
            self._whole_switch_locks[role] = (lock, count - 1)
        else:
            drop_key(key, lock)
            del self._whole_switch_locks[role]

    def _lock_role(
        self,
        role: str,
        timeout: float = 0,
        *,
        step_index: int | None = None,
        step_retry: int | None = None,
    ) -> None:
        """Acquire the exclusive file lock for an already-attached role.

        Re-entrant for the same ``(pid, session_id, role)`` holder: increments
        the refcount without contending. Each call requires a matching
        ``release_reservation``.

        For remote/shared roles the server owns arbitration: the client asks the server
        for the lease and waits there. For mocked or resource-less
        roles, no lock is taken but an event is still emitted.

        Raises:
            ResourceInUse: If the resource is held by a different process and
                ``timeout`` expires (``0`` = fail immediately; ``-1`` = wait
                forever for a live holder).
            ReservationError: If the instrument server answers with an error or goes
                away, or the lock library refuses the acquisition.
        """
        if role in self._remote_proxies:
            raw = self._remote_proxies.get(role)
            if raw is not None:
                t0 = time.monotonic()
                try:
                    raw.reserve(timeout, holder=self._holder_meta(role))
                except (RuntimeError, EOFError, ConnectionError) as exc:
                    # The server answered with an error (a served switch's gate timeout)
                    # or went away mid-wait.
                    raise ReservationError(
                        f"instrument server could not reserve role {role!r}: "
                        f"{exc or type(exc).__name__}"
                    ) from exc
                waited_seconds = time.monotonic() - t0
                record = self._records.get(role)
                if self._event_log is not None and record is not None:
                    self._emit_reservation(
                        InstrumentReserved(
                            session_id=self._session_id,
                            run_id=self._run_id,
                            instrument_role=role,
                            resource_name=record.resource_name,
                            waited_seconds=waited_seconds,
                            step_index=step_index,
                            step_retry=step_retry,
                        )
                    )
            return

        record = self._records.get(role)
        if record is None:
            return

        if record.mocked or not record.resource_name:
            if self._event_log is not None:
                self._emit_reservation(
                    InstrumentReserved(
                        session_id=self._session_id,
                        run_id=self._run_id,
                        instrument_role=role,
                        resource_name=record.resource_name,
                        waited_seconds=0.0,
                        step_index=step_index,
                        step_retry=step_retry,
                    )
                )
            return

        meta = self._holder_meta(role)
        t0 = time.monotonic()
        lock = acquire_resource(record.resource_name, meta, timeout=timeout)
        waited_seconds = time.monotonic() - t0
        self._locks[role] = lock
        self._lock_counts[role] = self._lock_counts.get(role, 0) + 1
        if self._event_log is not None:
            self._emit_reservation(
                InstrumentReserved(
                    session_id=self._session_id,
                    run_id=self._run_id,
                    instrument_role=role,
                    resource_name=record.resource_name,
                    waited_seconds=waited_seconds,
                    step_index=step_index,
                    step_retry=step_retry,
                )
            )

    def release_reservation(
        self,
        role: str,
        *,
        step_index: int | None = None,
        step_retry: int | None = None,
    ) -> None:
        """Release one reservation of *role*, leaving the driver attached."""
        if self._reservation_counts.get(role, 0) > 0:
            self._reservation_counts[role] -= 1  # first: an interrupted release is still sent
        if role in self._whole_switch_locks:
            self._release_whole_switch(role)
        self._unlock_role(role, step_index=step_index, step_retry=step_retry)

    def _unlock_role(
        self,
        role: str,
        *,
        step_index: int | None = None,
        step_retry: int | None = None,
    ) -> None:
        """Release one refcount of the file lock, leaving the driver attached.

        The underlying flock is freed only when all outstanding ``reserve``
        refcounts have been released. A no-op if no reservation is held.
        """
        if role in self._remote_proxies:
            raw = self._remote_proxies.get(role)
            if raw is not None:
                raw.release_reservation()
                record = self._records.get(role)
                if self._event_log is not None and record is not None:
                    self._emit_reservation(
                        InstrumentReleased(
                            session_id=self._session_id,
                            run_id=self._run_id,
                            instrument_role=role,
                            resource_name=record.resource_name,
                            step_index=step_index,
                            step_retry=step_retry,
                        )
                    )
            return

        record = self._records.get(role)
        if record is None:
            return

        if record.mocked or not record.resource_name:
            if self._event_log is not None:
                self._emit_reservation(
                    InstrumentReleased(
                        session_id=self._session_id,
                        run_id=self._run_id,
                        instrument_role=role,
                        resource_name=record.resource_name,
                        step_index=step_index,
                        step_retry=step_retry,
                    )
                )
            return

        lock = self._locks.get(role)
        if lock is None or self._lock_counts.get(role, 0) <= 0:
            return
        release_resource(record.resource_name, lock)
        self._lock_counts[role] -= 1
        if self._event_log is not None:
            self._emit_reservation(
                InstrumentReleased(
                    session_id=self._session_id,
                    run_id=self._run_id,
                    instrument_role=role,
                    resource_name=record.resource_name,
                    step_index=step_index,
                    step_retry=step_retry,
                )
            )
        if self._lock_counts[role] == 0:
            del self._locks[role]
            del self._lock_counts[role]

    def acquire(
        self,
        role: str,
        record: InstrumentRecord,
        inst_config: StationInstrumentConfig | None = None,
        timeout: float = 0,
        *,
        step_index: int | None = None,
        step_retry: int | None = None,
    ) -> Any:
        """Reserve *role*, then connect it: a refused reservation never opens the driver (Y294).

        A served role connects first, because the server holds its driver and arbitrates over
        this client's connection to it.

        Raises:
            ResourceInUse: another program holds the instrument and ``timeout`` expires.
        """
        if role in served_roles():
            inst = self.connect(role, record, inst_config)
            try:
                self.reserve(role, timeout, step_index=step_index, step_retry=step_retry)
            except BaseException:
                self.disconnect(role)
                raise
            return inst

        # What reserve() reads, known before the driver is: the record, and whether the role
        # is a switch, whose reservation takes the whole switch.
        record.mocked = self._mock_all or record.mocked
        self._records[role] = record
        if (
            not record.mocked
            and record.resource_name
            and is_switch(role, inst_config, self._fixture)
        ):
            self._switch_roles[role] = record.resource_name
        try:
            self.reserve(role, timeout, step_index=step_index, step_retry=step_retry)
            try:
                return self.connect(role, record, inst_config)
            except BaseException:
                self.release_reservation(role, step_index=step_index, step_retry=step_retry)
                raise
        except BaseException:
            self._records.pop(role, None)
            self._switch_roles.pop(role, None)
            raise

    def _acquire_remote(
        self,
        role: str,
        record: InstrumentRecord,
        server_addr: str,
    ) -> Any:
        """Acquire a remote instrument proxy from the instrument server.

        Skips file locks (server handles serialization) and local connection.
        Still wraps in InstrumentProxy if event log is active. When the orchestrator handed
        over the role's identity check, the site records it and stops on a mismatch (Y197).
        """
        address = connect_to_server(server_addr)
        proxy = RemoteInstrumentProxy(address, role)

        # A role connected before the sites started travels in the environment; a role the
        # server connects on its first ask answers with the check it made then.
        try:
            # The connect also tells the server who this client is (see ConnectRequest).
            asked = proxy.connect(self._holder_meta(role))
            identity = _served_identity(role) or asked
            if identity is not None:
                record.info = identity.actual.model_copy()
                record.identity_reported = identity.reported
                self._emit_identity(role, identity.expected, record, identity.mismatches)
                if identity.mismatches:
                    raise IdentityMismatch(
                        identity_mismatch_message(role, identity.mismatches, record.resource_name),
                        identity.mismatches,
                    )
                # The asset record of the reported serial, as a local connect applies it.
                apply_asset_calibration(record)
        except BaseException:
            proxy.disconnect()
            raise
        self._remote_proxies[role] = proxy

        if self._event_log is not None:
            observer = self._build_observer(role, record, proxy)
            if observer is not None:
                from testerkit.instruments.proxy import InstrumentProxy

                # The server's proxy takes any arguments: the driver class says which
                # one is the channel. A driver this site can't import just isn't checked.
                signatures = None
                with contextlib.suppress(Exception):
                    signatures = _resolve_driver_class(record, _resolve_definition(record))
                proxy = InstrumentProxy(proxy, role, observer, signatures=signatures)

        self._active[role] = proxy
        self._records[role] = record
        self._emit_connected(role, record)
        return proxy

    def _build_observer(
        self,
        role: str,
        record: InstrumentRecord,
        driver: Any,
        driver_class: type | None = None,
    ) -> DriverObserver | None:
        """Construct the appropriate observer, or None if no event log."""
        if self._event_log is None:
            return None

        driver_library = detect_driver_library(driver_class) if driver_class else "generic"
        observer_cls = get_observer_class(driver_library)

        emitter = InstrumentEventBuilder(
            event_log=self._event_log,
            session_id=self._session_id,
            role=role,
            run_id=self._run_id,
            resource_name=record.resource_name,
            channel_store=self._channel_store,
        )
        return observer_cls(
            driver_class or type(driver),
            role,
            emitter,
            driver_instance=driver,
        )

    def disconnect(self, role: str) -> None:
        """Emit InstrumentDisconnected → disconnect → drain all lock refcounts."""
        inst = self._active.pop(role, None)
        record = self._records.pop(role, None)
        proxy = self._remote_proxies.pop(role, None)
        self._turn_roles.discard(role)
        address = record.resource_name if record is not None else ""
        if proxy is not None:
            disconnect(proxy, role, address)

        if inst is not None:
            if self._event_log and record:
                self._event_log.emit(
                    InstrumentDisconnected(
                        session_id=self._session_id,
                        run_id=self._run_id,
                        instrument_role=role,
                        definition=record.definition,
                        serial_number=record.recorded_serial(),
                    )
                )
            disconnect(inst, role, address)

        lock = self._locks.pop(role, None)
        held = self._lock_counts.pop(role, 0)
        if lock is not None and record and record.resource_name:
            for _ in range(held):
                release_resource(record.resource_name, lock)

        whole = self._whole_switch_locks.pop(role, None)
        if whole is not None:
            drop_key(whole_switch_key(self._switch_roles[role]), whole[0])
        if record is not None and record.resource_name:
            for key in [k for k in self._channel_holds if k[0] == record.resource_name]:
                for lock_key, lock in reversed(self._channel_holds.pop(key)):
                    drop_key(lock_key, lock)
        self._switch_roles.pop(role, None)
        self._reservation_counts.pop(role, None)
        if record is not None and record.resource_name:
            for key in [k for k in self._channel_counts if k[0] == record.resource_name]:
                del self._channel_counts[key]

    def disconnect_all(self) -> None:
        """Disconnect all instruments in reverse acquisition order."""
        for role in reversed(list(self._active)):
            self.disconnect(role)

    def _emit_identity(
        self,
        role: str,
        expected: InstrumentInfo,
        record: InstrumentRecord,
        mismatches: list[str],
    ) -> None:
        """Record the identity check once per role; empty ``expected`` means unchecked."""
        if not self._event_log:
            return
        self._event_log.emit(
            InstrumentIdentityVerified(
                session_id=self._session_id,
                run_id=self._run_id,
                instrument_role=role,
                expected=expected.model_dump(exclude_none=True),
                actual=record.info.model_dump(exclude_none=True) if record.info else {},
                matches=not mismatches,
                mismatches=mismatches,
            )
        )

    def _emit_connected(self, role: str, record: InstrumentRecord) -> None:
        if not self._event_log:
            return
        self._event_log.emit(
            InstrumentConnected(
                session_id=self._session_id,
                run_id=self._run_id,
                instrument_role=role,
                definition=record.definition,
                driver=record.driver,
                resource_name=record.resource_name,
                protocol=record.protocol,
                manufacturer=record.info.manufacturer if record.info else None,
                model=record.info.model if record.info else None,
                serial_number=record.recorded_serial(),
                firmware=record.info.firmware if record.info else None,
                cal_due=record.cal_due_iso(),
                cal_last=(
                    record.calibration.last.isoformat()
                    if record.calibration and record.calibration.last
                    else None
                ),
                cal_certificate=(record.calibration.certificate if record.calibration else None),
                cal_lab=record.calibration.lab if record.calibration else None,
                identity_source=record.identity_source(),
                cal_source=record.cal_source(),
                mocked=record.mocked,
                connected=True,
            )
        )


def _resolve_definition(record: InstrumentRecord) -> InstrumentDefinition | None:
    """The role's instrument definition, resolved once per connect (None when it names none)."""
    return resolve_catalog_ref(record.definition) if record.definition else None


def declared_identity(record: InstrumentRecord) -> InstrumentInfo:
    """What the role declares: its definition's model and its `serial_number` pin.

    Resolved as a local connect does.
    """
    return _expected_identity(record, _resolve_definition(record))


def served_roles() -> frozenset[str]:
    """Roles this process reaches through an instrument server; empty outside a multi-site site."""
    if not os.environ.get(SERVER_ENV):
        return frozenset()
    return frozenset(name for name in os.environ.get(SHARED_ROLES_ENV, "").split(",") if name)


@functools.cache
def _parse_served_identities(raw: str) -> dict[str, ServedIdentity]:
    try:
        return SERVED_IDENTITIES.validate_json(raw)
    except ValidationError as exc:
        raise ConfigError(
            field=SHARED_IDENTITY_ENV,
            problem=f"is not a valid served-identity payload: {exc.error_count()} error(s)",
            fix="this variable is set by the multi-site orchestrator; do not set it by hand",
        ) from exc


def _served_identity(role: str) -> ServedIdentity | None:
    """The identity check the orchestrator handed over for served *role*, or ``None``."""
    raw = os.environ.get(SHARED_IDENTITY_ENV, "")
    if not raw:
        return None
    return _parse_served_identities(raw).get(role)


def _expected_identity(
    record: InstrumentRecord, definition: InstrumentDefinition | None
) -> InstrumentInfo:
    """What the role declares: its definition's model and its ``serial_number`` pin.

    Nothing declared gives an empty identity (the role is not checked).
    """
    model = (definition.model or None) if definition else record.declared_model
    return InstrumentInfo(model=model, serial_number=record.serial_number)


def role_driver_class(record: InstrumentRecord) -> type | None:
    """The driver class a connect of *record* uses: the role's, else its definition's."""
    return _resolve_driver_class(record, _resolve_definition(record))


def has_driver(record: InstrumentRecord) -> bool:
    """Whether the role, or its definition, names a driver."""
    definition = _resolve_definition(record)
    return bool(record.driver or (definition is not None and definition.driver))


def _resolve_driver_class(
    record: InstrumentRecord, definition: InstrumentDefinition | None
) -> type | None:
    """Resolve driver class from record, trying explicit driver then definition."""
    # 1. Explicit driver path
    if record.driver:
        return require_driver_class(record.role, record.driver)

    # 2. Definition → catalog entry → driver field; one that does not import is as much
    # an error at run start as a role's own (Y218 (5)).
    if definition is not None and definition.driver:
        return require_driver_class(record.role, definition.driver)
    return None
