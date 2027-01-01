"""Instrument RPC server for persistent shared instruments.

Hosts connected driver instances and exposes them to worker processes
via TCP localhost. Workers get ``RemoteInstrumentProxy`` objects that
look exactly like local drivers — tests never know the difference.

The server runs as a daemon thread in the orchestrator/owner process.
Workers connect via ``multiprocessing.connection``. Ref-counted shutdown
ensures instruments stay alive until all consumers disconnect.
"""

from __future__ import annotations

import itertools
import logging
import os
import pickle
import selectors
import socket
import threading
import time
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from multiprocessing.connection import Client, Listener
from multiprocessing.reduction import ForkingPickler
from typing import Any, Literal
from uuid import UUID

from filelock import BaseFileLock
from pydantic import BaseModel, Field

from testerkit.config_errors import ConfigError
from testerkit.instruments.locks import (
    ResourceInUse,
    ResourceMeta,
    ServedKeys,
    acquire_resource,
    describe_holder,
    lock_holder,
    note_file,
    orphaned_keys,
    owned_keys,
    release_resource,
)
from testerkit.instruments.switch import (
    RouteConflictError,
    channel_key,
    gate_key,
    open_after_failed_close,
    open_all_refused_message,
    other_reservations,
    other_route_owners,
    reserve_key,
    stuck_channels_message,
    whole_switch_key,
)
from testerkit.models.instrument import ServedIdentity

logger = logging.getLogger(__name__)

_GETATTR = "__getattr__"
_SETATTR = "__setattr__"
_DIR = "__dir__"
_DISCONNECT = "__disconnect__"
_RESERVE = "__reserve__"
_RELEASE = "__release__"
_CLOSE_ROUTE = "__close_route__"
_OPEN_ROUTE = "__open_route__"
_CONNECT = "__connect__"
_RESERVE_CHANNELS = "__reserve_channels__"
_RELEASE_CHANNELS = "__release_channels__"
_CANCEL = "__cancel__"

_DEAD_CLIENT_TIMEOUT = 15.0
# A waiting reserve checks every so often whether its client has gone (an operator Stop).
_ABANDON_CHECK_SECONDS = 0.25

# Who holds a lease: a client's (pid, session id), or its connection id when it gave none.
_Owner = tuple[int, str] | int
_RETRY_SECONDS = 0.05


class RouteRefusal(BaseModel):
    """Why a served route did not close: what blocks it, and who holds it."""

    kind: Literal["gate", "channel", "whole"]
    resource: str
    channel: str = ""
    holder: ResourceMeta | None = None


class SwitchRefusal(BaseModel):
    """Why open_all or whole-switch use of a served switch was refused."""

    resource: str
    gate: bool = False  # the command gate is held by another process
    owners: list[ResourceMeta] = Field(default_factory=list)  # other clients' channels, by channel
    holder: ResourceMeta | None = None  # the client holding the whole switch, when known


class RoleHolders(BaseModel):
    """Who holds a served role right now, and who waits for it."""

    role: str
    resource: str
    holder: ResourceMeta | None = None
    waiting: list[ResourceMeta] = Field(default_factory=list)


class ConnectRequest(BaseModel):
    """A client asks the server to connect a served role (the first ask connects it).

    *holder* names the client (its process and session): every connection of one client is
    then one owner, so a call through a role the client did not reserve by name is not refused
    while the client holds the same address under another name."""

    role: str
    holder: ResourceMeta | None = None


class ReserveRequest(BaseModel):
    """A client reserves a served role for a step, or a whole served switch."""

    role: str
    timeout: float
    holder: ResourceMeta | None = None  # who is asking, so another client's refusal can name it


class CloseRouteRequest(BaseModel):
    """A client closes channels of a served switch."""

    role: str
    channels: list[str]
    holder: ResourceMeta
    timeout: float


class ReserveChannelsRequest(BaseModel):
    """A client reserves channels of a served switch for a test, before its routes close."""

    role: str
    channels: list[str]
    holder: ResourceMeta
    timeout: float


class ReleaseChannelsRequest(BaseModel):
    """A client gives back channels it reserved."""

    role: str
    channels: list[str]


class OpenRouteRequest(BaseModel):
    """A client opens channels of a served switch."""

    role: str
    channels: list[str]
    timeout: float


def _holder_text(holder: ResourceMeta | None) -> str:
    return "a client" if holder is None else describe_holder(holder)


@dataclass
class _Hold:
    """A client's hold on the whole switch or on a reserved channel: its note, and each of the
    client's connections' own number of holds. Closing one connection ends only its share."""

    note: ResourceMeta | None
    shares: dict[int, int] = field(default_factory=dict)

    @property
    def conn(self) -> int:
        """A live connection of the holding client (for ``_same_owner``)."""
        return next(iter(self.shares))

    def add(self, conn_id: int) -> None:
        self.shares[conn_id] = self.shares.get(conn_id, 0) + 1

    def give_back(self, conn_id: int) -> bool:
        """End one hold of connection *conn_id*; True when nobody holds any more."""
        if self.shares.get(conn_id, 0) > 1:
            self.shares[conn_id] -= 1
        else:
            self.shares.pop(conn_id, None)
        return not self.shares


class _MissingAttribute(Exception):
    """The driver has no attribute of the name asked for (not an error raised inside it)."""


class InstrumentServer:
    """TCP-based RPC server for shared instrument access.

    Holds connected driver instances keyed by role. Each client connection
    is handled in its own thread. Locking is per-resource (driver session),
    not per-role — roles that share a resource share a lock. Roles on
    different resources run concurrently. Switches with
    ``concurrent=True`` skip the lock entirely.

    Lease arbitration is per-resource, refcounted, and re-entrant per
    connection. A client sends ``_RESERVE`` to acquire an exclusive step-
    duration lease; ``_RELEASE`` decrements the refcount. Normal RPC
    operations are refused when a *different* connection holds the lease.
    When no lease is held the per-resource ``threading.Lock`` serialises
    all callers as before, preserving existing behaviour unchanged.

    Args:
        instruments: Connected driver instances keyed by role.
        resources: Map of role → resource string (e.g., VISA address).
            Roles sharing a resource string share a lock. Roles without
            an entry get a unique lock (equivalent to per-role locking).
        concurrent_roles: Roles that allow concurrent access (e.g., switches).
            These skip both the per-resource lock and the lease table.
        connectors: Roles served but not yet connected, each a function that connects
            the role and returns its driver and identity check. A client's first
            ``connect`` message for the role runs it, once.
        standing_roles: Roles whose address the server keeps locked for as long as it runs,
            whether or not a client holds it (a session that serves its own instruments keeps
            other processes out). Taking the lock files at start refuses with ``ResourceInUse``
            when another process holds one.
        mocked_roles: Roles that are mocks. A mock stands for no real instrument, so it takes
            no lock file; its leases between this server's clients stay.

    A switch role (served concurrently) is protected as a local switch is: per-channel
    route owners, a per-switch command gate, whole-switch use and ``open_all`` refusal, all
    kept in memory. A client that disconnects with routes closed has them opened at once; a
    stopping server opens routes still closed.

    Whatever a client holds on a resource that has a ``resources`` entry, the server also holds
    as the machine's lock file under the same key a process that uses the resource through
    lock files takes (the resource, a switch's gate, whole-switch key, reserved and closed
    channels), so the two kinds of process exclude each other. The files are freed when the
    client's last share goes, when the client disconnects, when the server stops, or when the
    server's process dies.
    """

    def __init__(
        self,
        instruments: dict[str, Any],
        resources: dict[str, str] | None = None,
        concurrent_roles: set[str] | None = None,
        connectors: dict[str, Callable[[], tuple[Any, ServedIdentity]]] | None = None,
        mocked_roles: set[str] | None = None,
        standing_roles: set[str] | None = None,
    ) -> None:
        # The server's own table: a role connected on demand is added here, and handed back
        # through ``take_lazy_drivers`` for its owner to disconnect.
        self._instruments = dict(instruments)
        self._lazy_drivers: dict[str, Any] = {}
        self._concurrent_roles = set(concurrent_roles or set())
        self._resource_map = dict(resources or {})
        self._connectors = dict(connectors or {})
        self._identities: dict[str, ServedIdentity] = {}
        self._connect_locks: dict[str, threading.Lock] = {}  # one per role, so connects overlap
        self._conn_ids = itertools.count(1)
        self._handlers: list[threading.Thread] = []
        self._conns: list[Any] = []

        self._role_to_resource: dict[str, str] = {}
        self._locks: dict[str, threading.Lock] = {}
        # Served switches: the Y48 key (the switch's resource) and the in-memory route state.
        # ``_route_lock`` guards every table here (roles, resources, owners, orphans). The
        # command gates serialise driver commands; ``_route_lock`` is never held across one.
        self._switch_resource: dict[str, str] = {}
        self._switch_gates: dict[str, threading.Lock] = {}
        self._route_lock = threading.RLock()
        self._channel_owners: dict[tuple[str, str], tuple[int, ResourceMeta]] = {}
        self._whole_switch: dict[str, _Hold] = {}
        # Channels a client reserved for a test: (resource, channel) -> (connection, holds, who).
        self._channel_holds: dict[tuple[str, str], _Hold] = {}
        self._orphans: dict[tuple[str, str], tuple[str, ResourceMeta]] = {}
        self._routes_opened = False
        # The resources whose holds are also lock files: a real role that has an address. A mock
        # or a role with no resource name stands for nothing another process could reach.
        for role in mocked_roles or ():
            self._resource_map.pop(role, None)
        self._lockable = set(self._resource_map.values())
        for role in mocked_roles or ():
            self._resource_map[role] = f"mock:{role}"
        self._file_keys = ServedKeys()
        self._standing = {
            resource
            for role, resource in self._resource_map.items()
            if role in (standing_roles or ()) and resource in self._lockable
        }
        # A route takes no key of the address itself: a standing switch is kept as a whole too.
        self._standing |= {
            whole_switch_key(self._resource_map[role])
            for role in self._concurrent_roles
            if self._resource_map.get(role) in self._standing
        }
        for role in instruments:
            self._register(role)
        self._meta_lock = threading.Lock()
        # resource -> (refcount, owner). The owner is the client's (pid, session) when it says
        # who it is, so two roles of one session share a resource's lease; otherwise its
        # connection id. ``_lease_counts`` is each connection's share of the refcount.
        self._leases: dict[str, tuple[int, _Owner]] = {}
        self._lease_counts: dict[tuple[str, int], int] = {}
        self._conn_owners: dict[int, _Owner] = {}
        # Who each lease was granted to, and who waits for it, by resource (for ``holders``).
        self._lease_notes: dict[str, ResourceMeta] = {}
        self._lease_waiters: dict[str, dict[int, ResourceMeta]] = {}
        self._lease_condition = threading.Condition(threading.Lock())
        self._listener: Listener | None = None
        self._serve_thread: threading.Thread | None = None
        self._stopping = threading.Event()
        self._ref_count = 0
        self._ref_lock = threading.Lock()
        self._address: tuple[str, int] | None = None

    def _register(self, role: str) -> None:
        """Add a connected role's lock, or its switch gate, to the server's tables."""
        resource = self._resource_map.get(role, role)
        with self._route_lock:
            if role in self._concurrent_roles:
                self._switch_resource[role] = resource
                self._switch_gates.setdefault(resource, threading.Lock())
            else:
                self._role_to_resource[role] = resource
                self._locks.setdefault(resource, threading.Lock())

    def _connect_role(self, role: str) -> ServedIdentity | None:
        """Connect a served role on its first ask; return the identity check made then.

        ``None`` for a role connected before the server started (its identity travelled with
        the sites' environment) or one no connector knows. Only a role's own lock is held
        across its (slow) hardware connect, so other roles connect and serve meanwhile.
        """
        with self._route_lock:
            if role in self._instruments:
                return self._identities.get(role)
            connector = self._connectors.get(role)
            if connector is None:
                return None
            role_lock = self._connect_locks.setdefault(role, threading.Lock())
        with role_lock:
            with self._route_lock:
                if role in self._instruments:  # another client connected it while this waited
                    return self._identities.get(role)
            driver, identity = connector()
            with self._route_lock:
                # Tables first: a role in ``_instruments`` is always fully registered.
                self._register(role)
                self._identities[role] = identity
                self._lazy_drivers[role] = driver
                self._instruments[role] = driver
            return identity

    def take_lazy_drivers(self, *, wait: float = 5.0) -> dict[str, Any]:
        """The drivers this server connected on demand, for their owner to disconnect.

        Waits up to *wait* seconds for the client handlers to finish first, so no handler is
        still using a driver the caller then disconnects. The server forgets them.
        """
        deadline = time.monotonic() + wait
        with self._ref_lock:
            handlers = list(self._handlers)
        for handler in handlers:
            handler.join(timeout=max(deadline - time.monotonic(), 0.0))
        with self._route_lock:
            drivers = dict(self._lazy_drivers)
            self._lazy_drivers.clear()
        return drivers

    @property
    def address(self) -> tuple[str, int] | None:
        """Server address as ``(host, port)``."""
        return self._address

    @property
    def address_str(self) -> str:
        """Server address as ``host:port`` string."""
        if self._address is None:
            raise RuntimeError("Server not started")
        return f"{self._address[0]}:{self._address[1]}"

    def start(self, held: dict[str, BaseFileLock] | None = None) -> None:
        """Start listening for connections.

        Args:
            held: Lock files the starting process already holds, by key. The server holds the
                standing ones from now on with those very locks, so they are never free; when
                it cannot start, the process still has them.

        Raises:
            ResourceInUse: A standing role's address is held by another process.
            RouteConflictError: Another process has reserved or closed a channel of a standing
                switch.
        """
        held = held or {}
        try:
            for key in sorted(self._standing & set(held)):
                self._file_keys.adopt(key, held[key])
            for role in sorted(self._concurrent_roles):
                self._take_standing_switch(role)
            for key in sorted(self._standing):
                self._file_keys.take(key, self._note("", None, key), timeout=0)
            self._listener = Listener(("127.0.0.1", 0), family="AF_INET")
            addr = self._listener.address
            assert isinstance(addr, tuple)
            self._address = addr
            self._stopping.clear()

            with self._ref_lock:
                self._ref_count = 1

            self._serve_thread = threading.Thread(
                target=self._accept_loop,
                name="testerkit-instrument-server",
                daemon=True,
            )
            self._serve_thread.start()
        except BaseException:
            for key in held:
                self._file_keys.forget(key)  # not the server's: whoever lent it still has it
            self._drop_standing()
            if self._listener is not None:
                self._listener.close()
                self._listener = None
            raise
        logger.info("InstrumentServer started on %s", self.address_str)

    def _take_standing_switch(self, role: str) -> None:
        """Keep a standing switch whole, as a whole-switch take does: under the command gate,
        and only while no other process has a channel reserved or closed."""
        resource = self._resource_map.get(role)
        if resource is None or whole_switch_key(resource) not in self._standing:
            return
        gate = acquire_resource(
            gate_key(resource), self._note(role, None, gate_key(resource)), timeout=-1
        )
        try:
            busy = other_route_owners(resource) + other_reservations(resource)
            if busy:
                raise RouteConflictError(
                    open_all_refused_message(resource, role, sorted(busy, key=lambda m: m.channel))
                )
            key = whole_switch_key(resource)
            self._file_keys.take(key, self._note(role, None, key), timeout=0)
        finally:
            release_resource(gate_key(resource), gate)

    def give_back(self, held: dict[str, BaseFileLock]) -> None:
        """Stop, and leave the lock files in *held* to the process that lent them."""
        for key in held:
            self._file_keys.forget(key)
        self._shutdown()

    def stop(self, *, force: bool = False) -> None:
        """Unregister the owner. Server shuts down when ref_count hits 0.

        Args:
            force: If True, shut down immediately regardless of ref_count.
        """
        if force:
            self._shutdown()
            return

        with self._ref_lock:
            self._ref_count = max(0, self._ref_count - 1)
            if self._ref_count > 0:
                logger.info(
                    "Owner unregistered, %d clients remain",
                    self._ref_count,
                )
                return

        self._shutdown()

    def _shutdown(self) -> None:
        """Stop accepting clients, then open routes still closed."""
        self._stopping.set()
        if self._listener is not None:
            self._wake_accept()
            try:
                self._listener.close()
            except OSError:
                pass
            self._listener = None
        with self._ref_lock:
            conns, handlers = list(self._conns), list(self._handlers)
        for conn in conns:  # a handler waiting for its client wakes; one in a driver call ends it
            _hang_up(conn)
        me = threading.current_thread()
        deadline = time.monotonic() + 5.0
        for handler in handlers:
            if handler is not me:
                handler.join(timeout=max(deadline - time.monotonic(), 0.0))
        self._open_remaining_routes()
        self._drop_standing()
        logger.info("InstrumentServer stopped")

    def _wake_accept(self) -> None:
        """Let the accepting thread end: closing the listener does not wake an ``accept`` that
        is waiting, so every stopped server would keep its thread and its listening socket."""
        if self._address is None or threading.current_thread() is self._serve_thread:
            return
        try:
            with socket.create_connection(self._address, timeout=1.0):
                pass
        except OSError:
            return
        if self._serve_thread is not None:
            self._serve_thread.join(timeout=1.0)

    def _drop_standing(self) -> None:
        for resource in sorted(self._standing):
            self._file_keys.drop(resource)

    def _accept_loop(self) -> None:
        """Accept client connections until stopped."""
        while not self._stopping.is_set():
            try:
                if self._listener is None:
                    break
                conn = self._listener.accept()
            except OSError:
                break
            if self._stopping.is_set():  # ``_wake_accept``'s own connection
                conn.close()
                break

            t = threading.Thread(
                target=self._handle_client,
                args=(conn,),
                name="testerkit-instrument-client",
                daemon=True,
            )
            with self._ref_lock:
                self._ref_count += 1
                self._handlers = [h for h in self._handlers if h.is_alive()]
                self._handlers.append(t)
                self._conns.append(conn)
            t.start()

    def _owner_of(self, conn_id: int, holder: ResourceMeta | None = None) -> _Owner:
        """The lease owner of a connection; a reserve that names its holder sets it."""
        with self._lease_condition:
            if holder is not None:
                self._conn_owners[conn_id] = (holder.pid, str(holder.session_id))
            return self._conn_owners.get(conn_id, conn_id)

    def _same_owner(self, first: int, second: int) -> bool:
        """True when two connections belong to one client: the same process and session, so
        two roles of one session never refuse each other."""
        with self._lease_condition:
            return self._conn_owners.get(first, first) == self._conn_owners.get(second, second)

    def _note(
        self, role: str, holder: ResourceMeta | None, key: str, channel: str = ""
    ) -> ResourceMeta:
        """The holder note of a lock file the server takes for a client: the client's own
        details (site, role, pid) when it gave them, else the server's."""
        note = holder or ResourceMeta(
            pid=os.getpid(),
            session_id=UUID(int=0),
            station_definition="",
            role=role,
            acquired_at=datetime.now(UTC),
        )
        return note.model_copy(update={"key": key, "channel": channel or note.channel})

    def _others_holding(self, prefix: str) -> list[ResourceMeta]:
        """Holder details of the lock files under *prefix* a process other than this server
        holds right now."""
        mine = self._file_keys.keys()
        return [meta for meta in owned_keys(prefix) if meta.key not in mine]

    def _take_file_key(self, key: str, note: ResourceMeta) -> ResourceInUse | None:
        """Take lock file *key* without waiting; the refusal when another process holds it."""
        try:
            self._file_keys.take(key, note, timeout=0)
        except ResourceInUse as exc:
            return exc
        return None

    def _acquire_lease(
        self,
        resource_key: str,
        conn_id: int,
        timeout: float,
        abandoned: Callable[[], bool] | None = None,
        holder: ResourceMeta | None = None,
        role: str = "",
    ) -> bool:
        """Acquire the lease (see :meth:`_wait_for_lease`), listed as waiting while it waits."""
        try:
            return self._wait_for_lease(resource_key, conn_id, timeout, abandoned, holder, role)
        finally:
            with self._lease_condition:
                waiting = self._lease_waiters.get(resource_key)
                if waiting is not None:
                    waiting.pop(conn_id, None)
                    if not waiting:
                        del self._lease_waiters[resource_key]
                if resource_key not in self._lease_waiters:
                    self._file_keys.give_up_turn(resource_key)

    def holders(self) -> dict[str, RoleHolders]:
        """Who holds each served role's resource and who waits for it, by role.

        A served switch shows its whole-switch holder, and no waiting list.
        """
        found: dict[str, RoleHolders] = {}
        with self._route_lock:  # the tables are read apart: no two locks are held together
            roles = dict(self._role_to_resource)
            switches = dict(self._switch_resource)
            wholes = {resource: hold.note for resource, hold in self._whole_switch.items()}
        with self._lease_condition:
            for role, resource in roles.items():
                found[role] = RoleHolders(
                    role=role,
                    resource=resource,
                    holder=self._lease_notes.get(resource),
                    waiting=list(self._lease_waiters.get(resource, {}).values()),
                )
        for role, resource in switches.items():
            found[role] = RoleHolders(role=role, resource=resource, holder=wholes.get(resource))
        return found

    def _lease_file_busy(self, key: str, note: ResourceMeta) -> ResourceInUse | None:
        try:
            self._file_keys.take_in_turn(key, note)
        except ResourceInUse as exc:
            return exc
        return None

    def _lease_freed(self, resource_key: str) -> None:
        """The lease on *resource_key* ended: forget who had it and free its lock file."""
        self._lease_notes.pop(resource_key, None)
        if resource_key not in self._standing:
            self._file_keys.drop(resource_key)

    def _wait_for_lease(
        self,
        resource_key: str,
        conn_id: int,
        timeout: float,
        abandoned: Callable[[], bool] | None,
        holder: ResourceMeta | None,
        role: str,
    ) -> bool:
        """Acquire or increment the refcounted lease for resource_key.

        Re-entrant for the same owner (a connection, or the process and session its holder
        names): increments without blocking.
        Blocks up to ``timeout`` seconds (``-1`` = forever) waiting for a
        different holder to release. Returns ``False`` immediately when
        ``timeout >= 0`` and the deadline has passed, or when *abandoned* says the
        waiting client is gone (checked every quarter second).

        A resource with a lock file is granted only while no other process holds that file;
        the server holds it for the lease's whole life. A waiter checks the file again every
        few hundredths of a second, since a process that lets go cannot wake it.
        """
        deadline = None if timeout < 0 else time.monotonic() + timeout
        # A standing address is locked already, for as long as the server runs.
        lockable = resource_key in self._lockable and resource_key not in self._standing
        with self._lease_condition:
            owner = self._conn_owners.get(conn_id, conn_id)
            while True:
                existing = self._leases.get(resource_key)
                file_blocked = False
                if existing is None:
                    note = self._note(role, holder, resource_key)
                    busy = self._lease_file_busy(resource_key, note) if lockable else None
                    if busy is None:
                        self._grant_lease(resource_key, conn_id, owner, 1)
                        self._lease_notes[resource_key] = note.model_copy(
                            update={"acquired_at": datetime.now(UTC)}
                        )
                        return True
                    file_blocked = True
                else:
                    refcount, lease_holder = existing
                    if lease_holder == owner:
                        self._grant_lease(resource_key, conn_id, owner, refcount + 1)
                        return True
                if self._stopping.is_set():
                    return False
                self._lease_waiters.setdefault(resource_key, {})[conn_id] = self._note(
                    role, holder, resource_key
                )
                wait = _ABANDON_CHECK_SECONDS if abandoned is not None else None
                if file_blocked:
                    wait = _RETRY_SECONDS
                if deadline is not None:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        return False
                    wait = remaining if wait is None else min(wait, remaining)
                self._lease_condition.wait(wait)
                if abandoned is not None and abandoned():
                    return False

    def _grant_lease(self, resource_key: str, conn_id: int, owner: _Owner, refcount: int) -> None:
        self._leases[resource_key] = (refcount, owner)
        count_key = (resource_key, conn_id)
        self._lease_counts[count_key] = self._lease_counts.get(count_key, 0) + 1

    def _release_lease(self, resource_key: str, conn_id: int) -> None:
        """Decrement the lease refcount; notify waiters when it reaches zero."""
        with self._lease_condition:
            existing = self._leases.get(resource_key)
            if existing is None:
                return
            refcount, holder = existing
            if holder != self._conn_owners.get(conn_id, conn_id):
                return
            count_key = (resource_key, conn_id)
            if self._lease_counts.get(count_key, 0) <= 0:
                # This connection has no share left: an extra release must not lower
                # the count the other connections of its owner still rely on.
                return
            self._lease_counts[count_key] -= 1
            if refcount > 1:
                self._leases[resource_key] = (refcount - 1, holder)
            else:
                del self._leases[resource_key]
                self._lease_freed(resource_key)
                self._lease_condition.notify_all()

    def _release_all_leases(self, conn_id: int) -> None:
        """Release every lease share held by conn_id. Called on disconnect."""
        with self._lease_condition:
            freed = False
            owner = self._conn_owners.get(conn_id, conn_id)
            for (resource_key, holder_conn), count in list(self._lease_counts.items()):
                if holder_conn != conn_id:
                    continue
                del self._lease_counts[(resource_key, holder_conn)]
                existing = self._leases.get(resource_key)
                if existing is None:
                    continue
                refcount, holder = existing
                if holder != owner:
                    continue  # the lease now belongs to someone else
                if refcount > count:
                    self._leases[resource_key] = (refcount - count, holder)
                else:
                    del self._leases[resource_key]
                    self._lease_freed(resource_key)
                    freed = True
            self._conn_owners.pop(conn_id, None)
            if freed:
                self._lease_condition.notify_all()

    # -- served switches: route ownership, the command gate, crash recovery ---------------

    def _driver_for(self, resource: str, role: str = "") -> tuple[str, Any] | None:
        """The (role, driver) that talks to the switch at *resource*, preferring *role*."""
        with self._route_lock:
            if self._switch_resource.get(role) == resource and role in self._instruments:
                return role, self._instruments[role]
            for name, key in self._switch_resource.items():
                if key == resource and name in self._instruments:
                    return name, self._instruments[name]
        return None

    def _open_channel_or_orphan(
        self, resource: str, channel: str, role: str, holder: ResourceMeta, *, stopping: bool
    ) -> None:
        """Open one channel on its own (never ``open_all``); a failure stays orphaned.

        *stopping* is for the server's own shutdown; otherwise the holder disconnected.
        """
        found = self._driver_for(resource, role)
        if found is None:
            self._drop_channel_keys(resource, [channel], keep_holder=True)
            return
        role, driver = found
        closed_by = "still closed by" if stopping else "left closed by"
        why = "as the instrument server stopped" if stopping else "which disconnected"
        separator = "" if stopping else ","
        try:
            driver.open_channels([channel])
        except Exception as exc:
            self._drop_channel_keys(resource, [channel], keep_holder=True)
            with self._route_lock:
                self._orphans[(resource, channel)] = (role, holder)
            logger.warning(
                "Could not open channel %s on switch %s (role '%s') %s %s%s %s: %s.%s",
                channel,
                resource,
                role,
                closed_by,
                _holder_text(holder),
                separator,
                why,
                exc,
                ""
                if stopping
                else " It stays orphaned; the next route on this switch tries again.",
            )
            return
        self._drop_channel_keys(resource, [channel])
        with self._route_lock:
            self._orphans.pop((resource, channel), None)
        logger.warning(
            "Opened channel %s on switch %s (role '%s') %s %s%s %s",
            channel,
            resource,
            role,
            closed_by,
            _holder_text(holder),
            separator,
            why,
        )

    def _take_switch_gate(
        self, resource: str, timeout: float, role: str = "", holder: ResourceMeta | None = None
    ) -> bool:
        """Take the per-switch command gate; ``False`` when it was not free in *timeout*.

        A switch with a lock file also takes the gate's file, so a process that commands the
        switch through lock files waits for the server's clients and the other way round.
        """
        start = time.monotonic()
        wait = max(timeout, 0.0)
        if not self._switch_gates[resource].acquire(timeout=wait):
            return False
        if resource in self._lockable:
            try:
                self._file_keys.take(
                    gate_key(resource),
                    self._note(role, holder, gate_key(resource)),
                    timeout=max(wait - (time.monotonic() - start), 0.0),
                )
            except ResourceInUse:
                self._switch_gates[resource].release()
                return False
        return True

    def _release_switch_gate(self, resource: str) -> None:
        if resource in self._lockable:
            self._file_keys.drop(gate_key(resource))
        self._switch_gates[resource].release()

    def _drop_channel_keys(
        self, resource: str, channels: Iterable[str], *, keep_holder: bool = False
    ) -> None:
        """Free the closed-channel lock files of *channels*; ``keep_holder`` leaves the note
        of a relay that may still be closed, so the next process to use the switch opens it."""
        for channel in channels:
            self._file_keys.drop(channel_key(resource, channel), keep_holder=keep_holder)

    def _retry_orphans(self, resource: str) -> tuple[str, list[str], Exception] | None:
        """Try again to open each orphaned channel of *resource* (call under the gate).

        A channel a connected client holds is not touched. Returns the switch role, the
        channels that still could not be opened and why, else ``None``.
        """
        failed: tuple[str, list[str], Exception] | None = None
        if resource in self._lockable:
            # A note on disk says a channel is still left over: none is when another process
            # holds the channel now, or has opened it and taken the note away.
            left = {meta.key for meta in orphaned_keys(f"{resource}#ch#")}
            with self._route_lock:
                for k in list(self._orphans):
                    if k[0] == resource and channel_key(*k) not in left:
                        del self._orphans[k]
        with self._route_lock:
            pending = sorted(
                (k, v)
                for k, v in self._orphans.items()
                if k[0] == resource and k not in self._channel_owners
            )
        for key, (role, holder) in pending:
            found = self._driver_for(resource, role)
            if found is None:
                continue
            role, driver = found
            try:
                driver.open_channels([key[1]])
            except Exception as exc:
                logger.warning(
                    "Could not open orphaned channel %s on switch %s (role '%s') left closed "
                    "by %s: %s. The next route on this switch tries again.",
                    key[1],
                    resource,
                    role,
                    _holder_text(holder),
                    exc,
                )
                failed = (role, [*(failed[1] if failed else []), key[1]], exc)
                continue
            with self._route_lock:
                self._orphans.pop(key, None)
            logger.warning(
                "Opened orphaned channel %s on switch %s (role '%s') left closed by %s",
                key[1],
                resource,
                role,
                _holder_text(holder),
            )
        return failed

    def _orphan_channels(
        self,
        resource: str,
        role: str,
        channels: list[str],
        conn_id: int,
        holder: ResourceMeta | None,
    ) -> None:
        """Record *channels* as orphaned: a failed close or open may have left them closed."""
        with self._route_lock:
            for channel in channels:
                owner = self._channel_owners.get((resource, channel))
                known = owner[1] if owner is not None else holder
                if owner is not None and self._same_owner(owner[0], conn_id):
                    del self._channel_owners[(resource, channel)]
                if known is not None:
                    self._orphans[(resource, channel)] = (role, known)

    def _close_route(
        self, conn_id: int, role: str, channels: list[str], holder: ResourceMeta, timeout: float
    ) -> RouteRefusal | None:
        """Close a route's channels for a client, all or nothing, as ``RouteManager`` does."""
        resource = self._switch_resource[role]
        driver = self._instruments[role]
        wanted = sorted(channels)
        deadline = time.monotonic() + timeout
        self._owner_of(conn_id, holder)
        while True:
            if not self._take_switch_gate(
                resource, max(deadline - time.monotonic(), _RETRY_SECONDS), role, holder
            ):
                return RouteRefusal(kind="gate", resource=resource)
            refusal: RouteRefusal | None = None
            taken: list[str] = []
            try:
                stuck = self._retry_orphans(resource)
                if stuck is not None:
                    notes = (
                        [note_file(channel_key(resource, channel)) for channel in stuck[1]]
                        if resource in self._lockable
                        else []
                    )
                    raise RouteConflictError(stuck_channels_message(*stuck, notes))
                with self._route_lock:
                    whole = self._whole_switch.get(resource)
                    if whole is not None and not self._same_owner(whole.conn, conn_id):
                        refusal = RouteRefusal(kind="whole", resource=resource, holder=whole.note)
                    else:
                        for channel in wanted:
                            owner = self._channel_owners.get((resource, channel))
                            hold = self._channel_holds.get((resource, channel))
                            if owner is not None and not self._same_owner(owner[0], conn_id):
                                holder_of = owner[1]
                            elif hold is not None and not self._same_owner(hold.conn, conn_id):
                                holder_of = hold.note
                            else:
                                continue
                            refusal = RouteRefusal(
                                kind="channel",
                                resource=resource,
                                channel=channel,
                                holder=holder_of,
                            )
                            break
                    if refusal is None and resource in self._lockable:
                        refusal = self._take_route_files(resource, wanted, role, holder, taken)
                    if refusal is None:
                        for channel in wanted:
                            self._channel_owners[(resource, channel)] = (
                                conn_id,
                                holder.model_copy(
                                    update={
                                        "acquired_at": datetime.now(UTC),
                                        "channel": channel,
                                        "key": channel_key(resource, channel),
                                    }
                                ),
                            )
                if refusal is None:
                    try:
                        driver.close_channels(channels)
                    except BaseException as exc:
                        if open_after_failed_close(driver, role, channels, exc):
                            with self._route_lock:
                                for channel in wanted:
                                    self._channel_owners.pop((resource, channel), None)
                            self._drop_channel_keys(resource, wanted)
                            raise
                        # A relay that may be closed must stay findable: record it orphaned,
                        # and keep the note of its lock file for whoever uses the switch next.
                        self._orphan_channels(resource, role, wanted, conn_id, holder)
                        self._drop_channel_keys(resource, wanted, keep_holder=True)
                        # The client gets the text only, not the note.
                        raise RuntimeError(" ".join([str(exc), *exc.__notes__])) from exc
                    return None
                self._drop_channel_keys(resource, taken)
            finally:
                self._release_switch_gate(resource)
            if time.monotonic() >= deadline:
                return refusal
            time.sleep(_RETRY_SECONDS)

    def _take_route_files(
        self,
        resource: str,
        wanted: list[str],
        role: str,
        holder: ResourceMeta,
        taken: list[str],
    ) -> RouteRefusal | None:
        """The lock files of a route a client closes (call under the gate).

        Refused while another process has the whole switch or has reserved or closed one of the
        channels; a channel the client already has closed keeps its file. Files taken before a
        refusal are listed in *taken*, for the caller to free.
        """
        whole = whole_switch_key(resource)
        for meta in self._others_holding(whole):
            if meta.key == whole:
                return RouteRefusal(kind="whole", resource=resource, holder=meta)
        for channel in wanted:
            reserved = reserve_key(resource, channel)
            for meta in self._others_holding(reserved):
                if meta.key == reserved:
                    return RouteRefusal(
                        kind="channel", resource=resource, channel=channel, holder=meta
                    )
        for channel in wanted:
            key = channel_key(resource, channel)
            if self._file_keys.holds(key):
                continue
            exc = self._take_file_key(key, self._note(role, holder, key, channel))
            if exc is not None:
                return RouteRefusal(
                    kind="channel", resource=resource, channel=channel, holder=exc.holder
                )
            taken.append(channel)
        return None

    def _open_route(self, conn_id: int, role: str, channels: list[str], timeout: float) -> None:
        """Open a route's channels for a client under the gate, then drop its ownership."""
        resource = self._switch_resource[role]
        driver = self._instruments[role]
        gated = self._take_switch_gate(resource, timeout, role)
        if not gated:
            # Opening a relay is the safe direction: never skip it for a busy gate.
            logger.warning("Opening channels %s without the command gate of %s", channels, resource)
        try:
            if gated:
                self._retry_orphans(resource)
            with self._route_lock:
                mine = [
                    channel
                    for channel in channels
                    if (owner := self._channel_owners.get((resource, channel))) is not None
                    and self._same_owner(owner[0], conn_id)
                ]
            try:
                driver.open_channels(channels)
            except BaseException:
                self._orphan_channels(resource, role, sorted(channels), conn_id, None)
                self._drop_channel_keys(resource, mine, keep_holder=True)
                raise
            with self._route_lock:
                for channel in channels:
                    owner = self._channel_owners.get((resource, channel))
                    if owner is not None and self._same_owner(owner[0], conn_id):
                        del self._channel_owners[(resource, channel)]
                    self._orphans.pop((resource, channel), None)
            self._drop_channel_keys(resource, mine)
        finally:
            if gated:
                self._release_switch_gate(resource)

    def _take_whole_switch(
        self,
        conn_id: int,
        role: str,
        timeout: float,
        holder: ResourceMeta | None,
        abandoned: Callable[[], bool] | None = None,
    ) -> SwitchRefusal | None:
        """Take (or re-enter) the whole-switch hold for a client, as ``take_whole_switch`` does.

        A negative *timeout* waits, without limit, until no other client owns or has reserved
        a channel or holds the whole switch (or *abandoned* says the client is gone).
        """
        resource = self._switch_resource[role]
        waiting = timeout < 0
        while True:
            if waiting:
                if not self._take_switch_gate(resource, _ABANDON_CHECK_SECONDS, role, holder):
                    if self._stopping.is_set() or (abandoned is not None and abandoned()):
                        return SwitchRefusal(resource=resource)
                    continue
            else:
                # The gate guards one short command, not a reservation: a take with no wait
                # waits for it as long as it is held (a bounded wait, that long).
                while not self._take_switch_gate(
                    resource, timeout if timeout > 0 else _ABANDON_CHECK_SECONDS, role, holder
                ):
                    if (
                        timeout > 0
                        or self._stopping.is_set()
                        or (abandoned is not None and abandoned())
                    ):
                        return SwitchRefusal(resource=resource, gate=True)
            refusal: SwitchRefusal | None
            try:
                with self._route_lock:
                    owners = self._other_claims(resource, conn_id)
                    if resource in self._lockable:
                        owners = sorted(
                            [
                                *owners,
                                *self._others_holding(f"{resource}#ch#"),
                                *self._others_holding(f"{resource}#res#"),
                            ],
                            key=lambda meta: meta.channel,
                        )
                    whole = self._whole_switch.get(resource)
                    if owners:
                        refusal = SwitchRefusal(resource=resource, owners=owners)
                    elif whole is not None and not self._same_owner(whole.conn, conn_id):
                        refusal = SwitchRefusal(resource=resource, holder=whole.note)
                    elif (
                        whole is None
                        and resource in self._lockable
                        and (
                            busy := self._take_file_key(
                                whole_switch_key(resource),
                                self._note(role, holder, whole_switch_key(resource)),
                            )
                        )
                    ):
                        refusal = SwitchRefusal(resource=resource, holder=busy.holder)
                    else:
                        if whole is None:
                            # Since when the client holds the switch, not since it began waiting.
                            whole = _Hold(
                                holder.model_copy(update={"acquired_at": datetime.now(UTC)})
                                if holder is not None
                                else None
                            )
                            self._whole_switch[resource] = whole
                        whole.add(conn_id)
                        return None
            finally:
                self._release_switch_gate(resource)
            if not waiting or (abandoned is not None and abandoned()):
                return refusal
            time.sleep(_RETRY_SECONDS)

    def _release_whole_switch(self, conn_id: int, role: str) -> None:
        resource = self._switch_resource[role]
        with self._route_lock:
            whole = self._whole_switch.get(resource)
            if whole is None or not self._same_owner(whole.conn, conn_id):
                return
            if whole.give_back(conn_id):
                del self._whole_switch[resource]
                if whole_switch_key(resource) not in self._standing:
                    self._file_keys.drop(whole_switch_key(resource))

    def _other_owners(self, resource: str, conn_id: int) -> list[ResourceMeta]:
        """Holder details of channels other clients own on *resource*, by channel (lock held)."""
        owners = [
            holder
            for (res, _), (owner, holder) in self._channel_owners.items()
            if res == resource and not self._same_owner(owner, conn_id)
        ]
        return sorted(owners, key=lambda holder: holder.channel)

    def _other_claims(self, resource: str, conn_id: int) -> list[ResourceMeta]:
        """Channels other clients own or have reserved on *resource*, by channel (lock held)."""
        reserved = [
            holder
            for (res, _), hold in self._channel_holds.items()
            if res == resource and not self._same_owner(hold.conn, conn_id)
            if (holder := hold.note) is not None
        ]
        return sorted(
            [*self._other_owners(resource, conn_id), *reserved], key=lambda holder: holder.channel
        )

    def _reserve_channels(
        self,
        conn_id: int,
        role: str,
        channels: list[str],
        holder: ResourceMeta,
        timeout: float,
        abandoned: Callable[[], bool] | None,
    ) -> RouteRefusal | None:
        """Reserve channels of a served switch for a client, all or none.

        Waits (a negative *timeout*: without limit) while another client has the whole switch,
        owns one of the channels or has reserved it; nothing is held while it waits. Taking a
        channel the client already holds never waits.
        """
        resource = self._switch_resource[role]
        wanted = sorted(set(channels))
        self._owner_of(conn_id, holder)
        deadline = None if timeout < 0 else time.monotonic() + timeout
        while True:
            refusal: RouteRefusal | None = None
            # Under the command gate, as a whole-switch take is, so no whole-switch hold or
            # reservation slips in between the check and the take.
            if not self._take_switch_gate(resource, _ABANDON_CHECK_SECONDS, role, holder):
                refusal = RouteRefusal(kind="gate", resource=resource)
            else:
                try:
                    refusal = self._try_reserve_channels(conn_id, resource, role, wanted, holder)
                    if refusal is None:
                        return None
                finally:
                    self._release_switch_gate(resource)
            gate_busy = refusal is not None and refusal.kind == "gate"
            if (
                (deadline is not None and time.monotonic() >= deadline)
                and not (gate_busy and timeout == 0 and not self._stopping.is_set())
            ) or (abandoned is not None and abandoned()):
                return refusal
            time.sleep(_RETRY_SECONDS)

    def _try_reserve_channels(
        self, conn_id: int, resource: str, role: str, wanted: list[str], holder: ResourceMeta
    ) -> RouteRefusal | None:
        """One attempt to reserve *wanted*, all or none (call under the command gate)."""
        taken: list[str] = []
        with self._route_lock:
            whole = self._whole_switch.get(resource)
            if whole is not None and not self._same_owner(whole.conn, conn_id):
                return RouteRefusal(kind="whole", resource=resource, holder=whole.note)
            for channel in wanted:
                owner = self._channel_owners.get((resource, channel))
                hold = self._channel_holds.get((resource, channel))
                if owner is not None and not self._same_owner(owner[0], conn_id):
                    other = owner[1]
                elif hold is not None and not self._same_owner(hold.conn, conn_id):
                    other = hold.note
                else:
                    continue
                return RouteRefusal(
                    kind="channel", resource=resource, channel=channel, holder=other
                )
            if resource in self._lockable:
                # As a process using lock files does: the whole switch and reserved channels
                # block; a channel another process has closed does not (its route waits).
                whole_key = whole_switch_key(resource)
                for meta in self._others_holding(whole_key):
                    if meta.key == whole_key:
                        return RouteRefusal(kind="whole", resource=resource, holder=meta)
                for channel in wanted:
                    key = reserve_key(resource, channel)
                    if self._file_keys.holds(key):
                        continue
                    busy = self._take_file_key(key, self._note(role, holder, key, channel))
                    if busy is not None:
                        for done in taken:
                            self._file_keys.drop(reserve_key(resource, done))
                        return RouteRefusal(
                            kind="channel", resource=resource, channel=channel, holder=busy.holder
                        )
                    taken.append(channel)
            for channel in wanted:
                key = (resource, channel)
                existing = self._channel_holds.get(key)
                if existing is None:
                    existing = _Hold(
                        holder.model_copy(
                            update={
                                "acquired_at": datetime.now(UTC),
                                "channel": channel,
                                "key": channel_key(resource, channel),
                            }
                        )
                    )
                    self._channel_holds[key] = existing
                existing.add(conn_id)
        return None

    def _release_channels(self, conn_id: int, role: str, channels: list[str]) -> None:
        """Give back one reservation of each of *channels* for a client."""
        resource = self._switch_resource[role]
        with self._route_lock:
            for channel in set(channels):
                hold = self._channel_holds.get((resource, channel))
                if hold is None or not self._same_owner(hold.conn, conn_id):
                    continue
                if hold.give_back(conn_id):
                    del self._channel_holds[(resource, channel)]
                    self._file_keys.drop(reserve_key(resource, channel))

    def _open_all(self, conn_id: int, role: str) -> SwitchRefusal | None:
        """``open_all`` on a served switch: refused while another client owns a channel."""
        resource = self._switch_resource[role]
        if not self._take_switch_gate(resource, 30.0, role):
            raise RouteConflictError(
                f"switch {resource} (role '{role}'): the command gate is held by another "
                "process. Waited 30 s."
            )
        try:
            with self._route_lock:
                if resource in self._lockable:
                    owners = sorted(
                        [
                            *self._other_owners(resource, conn_id),
                            *self._others_holding(f"{resource}#ch#"),
                        ],
                        key=lambda meta: meta.channel,
                    )
                else:
                    # A mocked switch has no lock files: another site's reserved channels
                    # count as its use of the switch just as its closed ones do.
                    owners = self._other_claims(resource, conn_id)
            if owners:
                return SwitchRefusal(resource=resource, owners=owners)
            self._instruments[role].open_all()
            with self._route_lock:
                mine = [
                    k
                    for k, (owner, _) in self._channel_owners.items()
                    if k[0] == resource and self._same_owner(owner, conn_id)
                ]
                for key in mine:
                    del self._channel_owners[key]
            self._drop_channel_keys(resource, [channel for _, channel in mine])
            return None
        finally:
            self._release_switch_gate(resource)

    def _open_departed_routes(self, conn_id: int) -> None:
        """A client left with routes closed: open them at once, one channel per call."""
        with self._route_lock:
            if self._stopping.is_set() and not self._routes_opened:
                # The stop itself opens every route, before it returns: taking them here would
                # let the process end while this thread is still opening them.
                return
            owned: dict[str, list[tuple[str, ResourceMeta]]] = {}
            for (resource, channel), (owner, holder) in list(self._channel_owners.items()):
                if owner == conn_id:
                    owned.setdefault(resource, []).append((channel, holder))
        # The client owns its channels until they are open: nobody closes one in between.
        for resource, held in owned.items():
            self._open_held_channels(resource, held, stopping=False, conn_id=conn_id)
        with self._route_lock:
            for resource, whole in list(self._whole_switch.items()):
                if conn_id in whole.shares:
                    del whole.shares[conn_id]  # only this connection's share goes
                    if not whole.shares:
                        del self._whole_switch[resource]
                        if whole_switch_key(resource) not in self._standing:
                            self._file_keys.drop(whole_switch_key(resource))
            for key, hold in list(self._channel_holds.items()):
                if conn_id in hold.shares:
                    del hold.shares[conn_id]
                    if not hold.shares:
                        del self._channel_holds[key]
                        self._file_keys.drop(reserve_key(*key))

    def _open_remaining_routes(self) -> None:
        """The server is stopping: open every route still closed and every orphan, once."""
        with self._route_lock:
            if self._routes_opened:
                return
            self._routes_opened = True
            owned: dict[str, list[tuple[str, ResourceMeta]]] = {}
            for (resource, channel), (_, holder) in list(self._channel_owners.items()):
                owned.setdefault(resource, []).append((channel, holder))
            self._channel_owners.clear()
            for (resource, channel), (_, holder) in list(self._orphans.items()):
                owned.setdefault(resource, []).append((channel, holder))
        for resource, held in owned.items():
            self._open_held_channels(resource, held, stopping=True)

    def _owns(self, conn_id: int, resource: str, channel: str) -> bool:
        with self._route_lock:
            owner = self._channel_owners.get((resource, channel))
            return owner is not None and owner[0] == conn_id

    def _open_held_channels(
        self,
        resource: str,
        held: list[tuple[str, ResourceMeta]],
        *,
        stopping: bool,
        conn_id: int | None = None,
    ) -> None:
        """Open *held* channels of *resource* under its gate (without it when it stays busy)."""
        if resource not in self._switch_gates:
            self._drop_channel_keys(resource, [channel for channel, _ in held], keep_holder=True)
            return
        gated = self._take_switch_gate(resource, _DEAD_CLIENT_TIMEOUT, held[0][1].role, held[0][1])
        if not gated:
            logger.warning("Opening channels of %s without its command gate", resource)
        try:
            for channel, holder in sorted(held, key=lambda item: item[0]):
                if conn_id is not None and not self._owns(conn_id, resource, channel):
                    continue  # another connection of the same client took it over
                self._open_channel_or_orphan(
                    resource, channel, holder.role, holder, stopping=stopping
                )
                if conn_id is not None:
                    with self._route_lock:
                        self._channel_owners.pop((resource, channel), None)
        finally:
            if gated:
                self._release_switch_gate(resource)

    def _handle_client(self, conn: Any) -> None:
        """Handle requests from a single client connection."""
        conn_id = next(self._conn_ids)
        granted: tuple[Any, ...] | None = None  # gives back what the last request reserved
        try:
            while not self._stopping.is_set():
                try:
                    msg = conn.recv()
                except (EOFError, OSError):
                    break

                if isinstance(msg, tuple) and msg and msg[0] == _DISCONNECT:
                    break

                if isinstance(msg, tuple) and msg and msg[0] == _CANCEL:
                    if granted is not None:  # granted before the cancel came: give it back
                        self._reply_to(conn_id, granted)
                        granted = None
                    continue  # a cancel gets no reply

                try:
                    reply = self._reply_to(conn_id, msg, abandoned=lambda: _has_input(conn))
                except Exception as exc:  # a malformed message or a driver error: tell the client
                    reply = ("error", f"{type(exc).__name__}: {exc}")
                granted = _give_back(msg) if reply[0] == "ok" else None
                try:
                    conn.send(reply)
                except (OSError, EOFError):
                    break
        finally:
            self._release_client(conn, conn_id)

    def _release_client(self, conn: Any, conn_id: int) -> None:
        """A client is gone: open its routes, release its leases, close it, count it out.

        Each step runs even when the one before it raised.
        """
        try:
            self._open_departed_routes(conn_id)
        except Exception:
            logger.exception("Could not open the routes client %d left closed", conn_id)
        finally:
            self._release_all_leases(conn_id)
            try:
                conn.close()
            except OSError:
                pass

            with self._ref_lock:
                self._conns.remove(conn)
                self._ref_count = max(0, self._ref_count - 1)
                remaining = self._ref_count

            if remaining == 0:
                self._shutdown()

    def _reply_to(
        self, conn_id: int, msg: Any, abandoned: Callable[[], bool] | None = None
    ) -> tuple[str, Any]:
        """The reply to one client message; raises for a malformed one or a driver error.

        *abandoned* tells a waiting reserve that its client left (it sent more, or closed).
        """
        if not isinstance(msg, tuple) or len(msg) < 2:
            raise ValueError(f"malformed message {msg!r}")
        tag = msg[0]

        if tag == _CONNECT:
            request = ConnectRequest.model_validate(msg[1])
            if request.holder is not None:
                self._owner_of(conn_id, request.holder)
            return self._reply_for_connect(request.role)

        if tag == _CLOSE_ROUTE:
            close = CloseRouteRequest.model_validate(msg[1])
            if close.role not in self._switch_resource:
                return ("error", f"Not a served switch: {close.role!r}")
            refusal = self._close_route(
                conn_id, close.role, close.channels, close.holder, close.timeout
            )
            return ("ok", None) if refusal is None else ("route_conflict", refusal)

        if tag == _RESERVE_CHANNELS:
            reserving = ReserveChannelsRequest.model_validate(msg[1])
            if reserving.role not in self._switch_resource:
                return ("error", f"Not a served switch: {reserving.role!r}")
            refusal = self._reserve_channels(
                conn_id,
                reserving.role,
                reserving.channels,
                reserving.holder,
                reserving.timeout,
                abandoned,
            )
            return ("ok", None) if refusal is None else ("route_conflict", refusal)

        if tag == _RELEASE_CHANNELS:
            giving = ReleaseChannelsRequest.model_validate(msg[1])
            if giving.role in self._switch_resource:
                self._release_channels(conn_id, giving.role, giving.channels)
            return ("ok", None)

        if tag == _OPEN_ROUTE:
            opening = OpenRouteRequest.model_validate(msg[1])
            if opening.role not in self._switch_resource:
                return ("error", f"Not a served switch: {opening.role!r}")
            self._open_route(conn_id, opening.role, opening.channels, opening.timeout)
            return ("ok", None)

        if tag == _RESERVE:
            reserve = ReserveRequest.model_validate(msg[1])
            self._owner_of(conn_id, reserve.holder)
            if reserve.role in self._switch_resource:
                return self._reply_for_whole_switch(
                    conn_id, reserve.role, reserve.timeout, reserve.holder, abandoned
                )
            resource_key = self._role_to_resource.get(reserve.role)
            if resource_key is None:
                return ("ok", None)
            # A lease granted to a client whose reply then fails to send is released with the
            # rest of its leases when the client goes.
            self._owner_of(conn_id, reserve.holder)
            if self._acquire_lease(
                resource_key,
                conn_id,
                reserve.timeout,
                abandoned,
                holder=reserve.holder,
                role=reserve.role,
            ):
                return ("ok", None)
            held_by = lock_holder(resource_key) if resource_key in self._lockable else None
            return ("resource_in_use", (resource_key, held_by))

        if tag == _RELEASE:
            role = msg[1]
            resource_key = self._role_to_resource.get(role)
            if role in self._switch_resource:
                self._release_whole_switch(conn_id, role)
            elif resource_key is not None:
                self._release_lease(resource_key, conn_id)
            return ("ok", None)

        return self._reply_for_call(conn_id, tag, msg[1], list(msg[2:]))

    def _reply_for_connect(self, role: str) -> tuple[str, Any]:
        """The reply to a ``_CONNECT``: the identity check, or the error with its kind."""
        try:
            return ("ok", self._connect_role(role))
        except ConfigError as exc:
            return ("config_error", (exc.field, exc.problem, exc.fix))

    def _reply_for_call(
        self, conn_id: int, role: str, action: str, rest: list[Any]
    ) -> tuple[str, Any]:
        """The reply to a call on a served driver, under its resource's lock and lease."""
        driver = self._instruments.get(role)
        if driver is None:
            return ("error", f"Unknown role: {role!r}")

        if role in self._switch_resource and action == "open_all":
            return self._reply_for_open_all(conn_id, role)

        resource_key = self._role_to_resource.get(role)

        if resource_key:
            with self._lease_condition:
                existing = self._leases.get(resource_key)
                refused = existing is not None and existing[1] != self._conn_owners.get(
                    conn_id, conn_id
                )
                held_by = self._lease_notes.get(resource_key)
            if refused:
                return ("resource_in_use", (resource_key, held_by))

        lock = self._locks.get(resource_key) if resource_key else None
        if lock is not None:
            if not lock.acquire(timeout=_DEAD_CLIENT_TIMEOUT):
                logger.warning(
                    "Lock for '%s' timed out after %.0fs — possible dead client, force-proceeding",
                    role,
                    _DEAD_CLIENT_TIMEOUT,
                )
                if resource_key:
                    with self._meta_lock:
                        if self._locks.get(resource_key) is lock:
                            replacement = threading.Lock()
                            self._locks[resource_key] = replacement
                            lock = replacement
                        else:
                            lock = self._locks[resource_key]
                lock.acquire()
        try:
            return ("ok", self._dispatch(driver, action, rest))
        except _MissingAttribute as exc:
            return ("attribute_error", str(exc))
        finally:
            if lock is not None:
                lock.release()

    def _reply_for_whole_switch(
        self,
        conn_id: int,
        role: str,
        timeout: float,
        holder: ResourceMeta | None,
        abandoned: Callable[[], bool] | None = None,
    ) -> tuple[str, Any]:
        """The reply to a whole-switch ``_RESERVE`` of a served switch."""
        try:
            refusal = self._take_whole_switch(conn_id, role, timeout, holder, abandoned)
        except RouteConflictError as exc:
            return ("error", f"RouteConflictError: {exc}")
        return ("ok", None) if refusal is None else ("switch_refused", refusal)

    def _reply_for_open_all(self, conn_id: int, role: str) -> tuple[str, Any]:
        """The reply to ``open_all`` on a served switch."""
        try:
            refusal = self._open_all(conn_id, role)
        except Exception as exc:
            return ("error", f"{type(exc).__name__}: {exc}")
        return ("ok", None) if refusal is None else ("switch_refused", refusal)

    @staticmethod
    def _dispatch(driver: Any, action: str, rest: list[Any]) -> Any:
        """Execute a single request against the driver."""
        if action == _GETATTR:
            name = rest[0]
            attr = InstrumentServer._attribute(driver, name)
            if callable(attr):
                return ("callable", name)
            return ("value", attr)

        if action == _SETATTR:
            name, value = rest[0], rest[1]
            setattr(driver, name, value)
            return None

        if action == _DIR:
            return dir(driver)

        if action.startswith("_"):
            raise ValueError(f"Cannot invoke private method via RPC: {action!r}")
        args = rest[0] if rest else ()
        kwargs = rest[1] if len(rest) > 1 else {}
        attr = InstrumentServer._attribute(driver, action)
        return attr(*args, **kwargs)

    @staticmethod
    def _attribute(driver: Any, name: str) -> Any:
        """``getattr(driver, name)``, telling a missing attribute from any other error."""
        try:
            return getattr(driver, name)
        except AttributeError as exc:
            raise _MissingAttribute(str(exc)) from exc


# What a client gives back is sent even when its caller was interrupted: it must not be lost.
_GIVE_BACK = (_RELEASE, _RELEASE_CHANNELS, _OPEN_ROUTE)


class _Request:
    """One message and its reply; the reply belongs to the request, never to the connection."""

    def __init__(self, message: bytes, cancellable: bool, gives_back: bool) -> None:
        self.message = message
        self.gives_back = gives_back  # sent even when the caller was interrupted
        self.cancellable = cancellable
        self.reply: Any = None
        self.error: BaseException | None = None
        self.abandoned = False  # nobody waits for the reply any more
        self.done = threading.Lock()  # held until the reply is in
        self.done.acquire()

    def finish(self) -> None:
        self.done.release()


class _Wire:
    """The only reader and writer of a client connection: one thread for its whole life.

    A caller queues a request and waits for it, so an interrupt can neither split a message nor
    mix up replies. An interrupted caller marks its request abandoned: one not sent yet is
    dropped, a wait for a reservation is cancelled, any other reply is read and forgotten.
    """

    def __init__(self, conn: Any) -> None:
        self._conn = conn
        self._inbox: deque[_Request] = deque()
        self._wake, self._woken = socket.socketpair()
        self._closing = False
        self._pid = os.getpid()
        self._thread = threading.Thread(
            target=self._run, name="testerkit-instrument-client", daemon=True
        )
        self._thread.start()

    def ask(self, request: _Request) -> Any:
        # Never ``is_alive()``: before Python 3.13 an interrupt inside it marks a running thread
        # as ended. The thread sets ``_closing`` before it ends; a forked child has no thread.
        if self._closing or os.getpid() != self._pid:
            raise OSError("the connection to the instrument server is closed")
        try:
            self._inbox.append(request)
            self._wake.send(b"r")
            request.done.acquire()
        except BaseException:
            self._insist(request)
            raise
        if request.error is not None:
            raise request.error
        return request.reply

    def _insist(self, request: _Request) -> None:
        """Abandon *request*, whatever further interrupts arrive meanwhile."""
        while True:
            try:
                request.abandoned = True
                self._wake.send(b"a")
                return
            except OSError:
                return
            except BaseException:
                continue

    def close(self, *, wait: bool = True) -> None:
        """Leave the server. *wait* until the connection is closed; never at interpreter exit,
        when a daemon thread no longer runs."""
        self._closing = True
        try:
            self._wake.send(b"q")
        except OSError:
            return
        if wait:
            self._thread.join()

    def _run(self) -> None:
        last: _Request | None = None  # the request sent last, answered or not
        busy = False
        conn, woken, inbox = self._conn, self._woken, self._inbox
        error: BaseException = OSError("the connection to the instrument server is closed")
        watch: selectors.BaseSelector | None = None
        try:
            # A selector, not select(): select() refuses a descriptor of 1024 or higher, which a
            # long-lived process with many open files and connections reaches.
            watch = selectors.DefaultSelector()
            watch.register(woken, selectors.EVENT_READ)
            watched = False  # is ``conn`` registered: only while a reply is awaited
            while not self._closing:
                if last is not None and last.abandoned and last.cancellable:
                    last.cancellable = False
                    conn.send((_CANCEL, None))
                if not busy and inbox:
                    last = inbox.popleft()
                    if last.abandoned and not last.gives_back:
                        last = None
                        continue
                    busy = True  # first: whatever happens now, the caller gets an answer
                    conn.send_bytes(last.message)
                if busy is not watched:
                    if busy:
                        watch.register(conn, selectors.EVENT_READ)
                    else:
                        watch.unregister(conn)
                    watched = busy
                ready = [key.fileobj for key, _ in watch.select()]
                if woken in ready:
                    woken.recv(4096)
                if busy and conn in ready and last is not None:
                    last.reply = conn.recv_bytes()
                    busy = False
                    last.finish()
        except BaseException as exc:
            error = exc
        finally:
            self._closing = True
            try:
                conn.send((_DISCONNECT,))
            except (OSError, EOFError):
                pass
            if watch is not None:
                watch.close()
            conn.close()
            woken.close()
            self._wake.close()
            for request in [*([last] if busy and last else []), *inbox]:
                request.error = error
                request.finish()


class RemoteInstrumentProxy:
    """Transparent proxy to an instrument hosted by an InstrumentServer.

    Looks exactly like a local driver. Method calls, property reads, and
    property writes are forwarded via RPC. Tests, RoutedProxy, and
    InstrumentProxy all interact with this transparently.

    An interrupt while waiting for a reply (the operator's Stop) leaves the connection, and
    everything it holds, in place: the reply is read before the next request, a wait for a
    reservation is cancelled, and a reservation granted before the cancel arrived is given back.

    Args:
        address: Server address as ``(host, port)`` tuple.
        role: Instrument role name on the server.
    """

    def __init__(self, address: tuple[str, int], role: str) -> None:
        object.__setattr__(self, "_address", address)
        object.__setattr__(self, "_role", role)
        object.__setattr__(self, "_wire", _Wire(Client(address, family="AF_INET")))

    def _exchange(self, message: Any, *, cancellable: bool = False) -> Any:
        """Send *message* and return the server's reply. With *cancellable*, an interrupt ends
        the server's wait, and gives back a reservation granted first."""
        # Packed and unpacked here, by the caller: data that cannot be is the caller's error and
        # leaves the connection, and what it holds, alone.
        packed = bytes(ForkingPickler.dumps(message))
        request = _Request(packed, cancellable, message[0] in _GIVE_BACK)
        return pickle.loads(object.__getattribute__(self, "_wire").ask(request))

    def __getattr__(self, name: str) -> Any:
        role = object.__getattribute__(self, "_role")

        status, result = self._exchange((role, _GETATTR, name))
        if status == "resource_in_use":
            raise ResourceInUse(*result)
        if status == "attribute_error":
            raise AttributeError(result)
        if status == "error":
            raise RuntimeError(result)

        tag, payload = result
        if tag == "callable":

            def _remote_call(*args: Any, **kwargs: Any) -> Any:
                st, res = self._exchange((role, name, args, kwargs))
                if st == "resource_in_use":
                    raise ResourceInUse(*res)
                if st == "attribute_error":
                    raise AttributeError(res)
                if st == "error":
                    raise RuntimeError(res)
                if st == "switch_refused":
                    raise _switch_refused_error(role, res)
                return res

            return _remote_call

        return payload

    def __setattr__(self, name: str, value: Any) -> None:
        role = object.__getattribute__(self, "_role")
        status, result = self._exchange((role, _SETATTR, name, value))
        if status == "resource_in_use":
            raise ResourceInUse(*result)
        if status == "error":
            raise RuntimeError(result)

    def __dir__(self) -> list[str]:
        role = object.__getattribute__(self, "_role")
        status, result = self._exchange((role, _DIR))
        if status in ("error", "resource_in_use"):
            return []
        return result

    def __repr__(self) -> str:
        role = object.__getattribute__(self, "_role")
        address = object.__getattribute__(self, "_address")
        return f"<RemoteInstrumentProxy({role!r}, {address[0]}:{address[1]})>"

    def reserve(self, timeout: float = 0, holder: ResourceMeta | None = None) -> None:
        """Acquire an exclusive step-duration lease on the server.

        Re-entrant for the holder (the process and session ``holder`` names, so two roles
        of one session share a resource's lease; a proxy given no holder is its own):
        a second call increments the refcount without blocking. Each call requires a matching
        :meth:`release_reservation`.

        Args:
            timeout: Seconds to wait for a live holder.  ``0`` = fail
                immediately; positive = bounded wait; ``-1`` = wait forever.
            holder: Who is asking (pid, station, site), so another client's refusal
                of whole-switch use can name it.

        Raises:
            ResourceInUse: If a different connection holds the lease and
                ``timeout`` expires before it is released.
            RouteConflictError: A served switch is owned (in part or whole) by another client.
            RuntimeError: On unexpected server errors.
        """
        role = object.__getattribute__(self, "_role")
        # Interrupted while waiting (the operator's Stop): the server is told to stop waiting,
        # and a lease it granted first is given back, so nothing is left held that nobody
        # releases. What this connection already holds stays.
        status, result = self._exchange(
            (_RESERVE, ReserveRequest(role=role, timeout=timeout, holder=holder)),
            cancellable=True,
        )
        if status == "resource_in_use":
            raise ResourceInUse(*result)
        if status == "switch_refused":
            raise _switch_refused_error(role, result)
        if status == "error":
            raise RuntimeError(result)

    def connect(self, holder: ResourceMeta | None = None) -> ServedIdentity | None:
        """Ask the server to connect this role (the first ask connects it) and return the
        identity check it made then; ``None`` when the role connected before the server
        started or the server checks no identity."""
        role = object.__getattribute__(self, "_role")
        status, result = self._exchange((_CONNECT, ConnectRequest(role=role, holder=holder)))
        if status == "config_error":
            field, problem, fix = result
            raise ConfigError(field=field, problem=problem, fix=fix)
        if status == "error":
            raise RuntimeError(result)
        return result

    def close_route(
        self, channels: list[str], holder: ResourceMeta, timeout: float
    ) -> RouteRefusal | None:
        """Close *channels* of this served switch for this client.

        Returns ``None`` when closed, or why it was refused after waiting *timeout* seconds.
        """
        role = object.__getattribute__(self, "_role")
        status, result = self._exchange(
            (
                _CLOSE_ROUTE,
                CloseRouteRequest(role=role, channels=channels, holder=holder, timeout=timeout),
            )
        )
        if status == "error":
            raise RuntimeError(result)
        return result if status == "route_conflict" else None

    def reserve_channels(
        self, channels: list[str], holder: ResourceMeta, timeout: float = -1
    ) -> None:
        """Reserve *channels* of this served switch for this client, waiting for other clients.

        *timeout* is seconds, or ``-1`` to wait without limit.

        Raises:
            RouteConflictError: A bounded *timeout* ran out; the text names what blocked it.
        """
        role = object.__getattribute__(self, "_role")
        # Interrupted while waiting (the operator's Stop): see :meth:`reserve`.
        status, result = self._exchange(
            (
                _RESERVE_CHANNELS,
                ReserveChannelsRequest(
                    role=role, channels=channels, holder=holder, timeout=timeout
                ),
            ),
            cancellable=True,
        )
        if status == "error":
            raise RuntimeError(result)
        if status == "route_conflict":
            owner = "another process" if result.holder is None else describe_holder(result.holder)
            if result.kind == "whole":
                what = f"switch {result.resource} is in use as a whole by {owner}"
            elif result.kind == "gate":
                what = f"the command gate of switch {result.resource} is held by another process"
            else:
                what = f"channel {result.channel} on switch {result.resource} is held by {owner}"
            raise RouteConflictError(
                f"cannot reserve switch {result.resource} (role '{role}'): {what}", result.holder
            )

    def release_channels(self, channels: list[str]) -> None:
        """Give back one reservation of each of *channels* of this served switch."""
        role = object.__getattribute__(self, "_role")
        self._exchange((_RELEASE_CHANNELS, ReleaseChannelsRequest(role=role, channels=channels)))

    def open_route(self, channels: list[str], timeout: float) -> None:
        """Open *channels* of this served switch, releasing this client's ownership."""
        role = object.__getattribute__(self, "_role")
        status, result = self._exchange(
            (_OPEN_ROUTE, OpenRouteRequest(role=role, channels=channels, timeout=timeout))
        )
        if status == "error":
            raise RuntimeError(result)

    def release_reservation(self) -> None:
        """Decrement the lease refcount on the server.

        A no-op (server-side) if no lease is held by this connection.
        """
        role = object.__getattribute__(self, "_role")
        self._exchange((_RELEASE, role))

    def disconnect(self) -> None:
        """Public lifecycle method: release this proxy's server connection.

        Used by :func:`testerkit.instruments.lifecycle.disconnect`. Only this client's
        connection goes: the shared driver stays connected for the other sites, and the
        process that owns the server disconnects it when the run ends.
        """
        self._disconnect()

    def _disconnect(self) -> None:
        """Release the proxy's server connection (no remote call)."""
        object.__getattribute__(self, "_wire").close()

    def __del__(self) -> None:
        wire = self.__dict__.get("_wire")  # absent when the connection was refused
        if wire is not None:
            wire.close(wait=False)


def _give_back(msg: Any) -> tuple[Any, ...] | None:
    """The message that undoes a granted reserve *msg*; ``None`` for any other request."""
    if msg[0] == _RESERVE:
        return (_RELEASE, msg[1].role)
    if msg[0] == _RESERVE_CHANNELS:
        return (
            _RELEASE_CHANNELS,
            ReleaseChannelsRequest(role=msg[1].role, channels=msg[1].channels),
        )
    return None


def _hang_up(conn: Any) -> None:
    """End a connection another thread reads: its ``recv`` returns at once."""
    try:
        with socket.socket(fileno=os.dup(conn.fileno())) as sock:
            sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


def _has_input(conn: Any) -> bool:
    """True when the client sent something or closed its end (a waiting reserve is abandoned)."""
    try:
        return bool(conn.poll(0))
    except (OSError, EOFError):
        return True


def _switch_refused_error(role: str, refusal: SwitchRefusal) -> RouteConflictError:
    """The error for open_all or whole-switch use of a served switch the server refused."""
    if refusal.gate:
        return RouteConflictError(
            f"switch {refusal.resource} (role '{role}'): the command gate is held by another "
            "process."
        )
    if refusal.owners:
        return RouteConflictError(
            open_all_refused_message(refusal.resource, role, refusal.owners), refusal.owners[0]
        )
    return RouteConflictError(
        f"switch {refusal.resource} (role '{role}') is already in use as a whole by "
        f"{'another process' if refusal.holder is None else describe_holder(refusal.holder)}.",
        refusal.holder,
    )


def connect_to_server(address_str: str) -> tuple[str, int]:
    """Parse a ``host:port`` address string into a tuple.

    Args:
        address_str: Address in ``host:port`` format.

    Returns:
        ``(host, port)`` tuple for use with ``RemoteInstrumentProxy``.
    """
    host, port_str = address_str.rsplit(":", 1)
    return (host, int(port_str))
