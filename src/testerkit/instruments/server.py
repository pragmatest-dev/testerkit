"""Instrument RPC server for persistent shared instruments.

Hosts connected driver instances and exposes them to worker processes
via TCP localhost. Workers get ``RemoteInstrumentProxy`` objects that
look exactly like local drivers — tests never know the difference.

The server runs as a daemon thread in the orchestrator/owner process.
Workers connect via ``multiprocessing.connection``. Ref-counted shutdown
ensures instruments stay alive until all consumers disconnect.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from multiprocessing.connection import Client, Listener
from typing import Any, Literal

from pydantic import BaseModel, Field

from testerkit.instruments.locks import ResourceInUse, ResourceMeta, describe_holder
from testerkit.instruments.switch import (
    RouteConflictError,
    channel_key,
    open_all_refused_message,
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

_DEAD_CLIENT_TIMEOUT = 15.0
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
    owners: list[ResourceMeta] = Field(default_factory=list)  # other clients' channels, by channel
    holder: ResourceMeta | None = None  # the client holding the whole switch, when known


def _holder_text(holder: ResourceMeta | None) -> str:
    return "a client" if holder is None else describe_holder(holder)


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

    A switch role (served concurrently) is protected as a local switch is: per-channel
    route owners, a per-switch command gate, whole-switch use and ``open_all`` refusal, all
    kept in memory. A client that disconnects with routes closed has them opened at once; a
    stopping server opens routes still closed.
    """

    def __init__(
        self,
        instruments: dict[str, Any],
        resources: dict[str, str] | None = None,
        concurrent_roles: set[str] | None = None,
        connectors: dict[str, Callable[[], tuple[Any, ServedIdentity]]] | None = None,
    ) -> None:
        self._instruments = instruments
        self._concurrent_roles = set(concurrent_roles or set())
        self._resource_map = dict(resources or {})
        self._connectors = dict(connectors or {})
        self._identities: dict[str, ServedIdentity] = {}
        self._connect_lock = threading.Lock()

        self._role_to_resource: dict[str, str] = {}
        self._locks: dict[str, threading.Lock] = {}
        # Served switches: the Y48 key (the switch's resource) and the in-memory route state.
        self._switch_resource: dict[str, str] = {}
        self._switch_gates: dict[str, threading.Lock] = {}
        self._route_lock = threading.Lock()
        self._channel_owners: dict[tuple[str, str], tuple[int, ResourceMeta]] = {}
        self._whole_switch: dict[str, tuple[int, int, ResourceMeta | None]] = {}
        self._orphans: dict[tuple[str, str], tuple[str, ResourceMeta]] = {}
        self._routes_opened = False
        for role in instruments:
            self._register(role)
        self._meta_lock = threading.Lock()
        self._leases: dict[str, tuple[int, int]] = {}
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
        if role in self._concurrent_roles:
            self._switch_resource[role] = resource
            self._switch_gates.setdefault(resource, threading.Lock())
        else:
            self._role_to_resource[role] = resource
            self._locks.setdefault(resource, threading.Lock())

    def _connect_role(self, role: str) -> ServedIdentity | None:
        """Connect a served role on its first ask; return the identity check made then.

        ``None`` for a role connected before the server started (its identity travelled with
        the sites' environment) or one no connector knows.
        """
        with self._connect_lock:
            if role not in self._instruments:
                connector = self._connectors.get(role)
                if connector is None:
                    return None
                driver, identity = connector()
                self._instruments[role] = driver
                self._identities[role] = identity
                self._register(role)
            return self._identities.get(role)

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

    def start(self) -> None:
        """Start listening for connections."""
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
        logger.info("InstrumentServer started on %s", self.address_str)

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
        """Open routes still closed, then force-close the listener and stop accepting."""
        self._open_remaining_routes()
        self._stopping.set()
        if self._listener is not None:
            try:
                self._listener.close()
            except OSError:
                pass
            self._listener = None
        logger.info("InstrumentServer stopped")

    def _accept_loop(self) -> None:
        """Accept client connections until stopped."""
        while not self._stopping.is_set():
            try:
                if self._listener is None:
                    break
                conn = self._listener.accept()
            except OSError:
                break

            with self._ref_lock:
                self._ref_count += 1

            t = threading.Thread(
                target=self._handle_client,
                args=(conn,),
                name="testerkit-instrument-client",
                daemon=True,
            )
            t.start()

    def _acquire_lease(self, resource_key: str, conn_id: int, timeout: float) -> bool:
        """Acquire or increment the refcounted lease for resource_key.

        Re-entrant for the same conn_id: increments without blocking.
        Blocks up to ``timeout`` seconds (``-1`` = forever) waiting for a
        different holder to release. Returns ``False`` immediately when
        ``timeout >= 0`` and the deadline has passed.
        """
        deadline = None if timeout < 0 else time.monotonic() + timeout
        with self._lease_condition:
            while True:
                existing = self._leases.get(resource_key)
                if existing is None:
                    self._leases[resource_key] = (1, conn_id)
                    return True
                refcount, holder = existing
                if holder == conn_id:
                    self._leases[resource_key] = (refcount + 1, conn_id)
                    return True
                if deadline is not None:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        return False
                    self._lease_condition.wait(remaining)
                else:
                    self._lease_condition.wait()

    def _release_lease(self, resource_key: str, conn_id: int) -> None:
        """Decrement the lease refcount; notify waiters when it reaches zero."""
        with self._lease_condition:
            existing = self._leases.get(resource_key)
            if existing is None:
                return
            refcount, holder = existing
            if holder != conn_id:
                return
            if refcount > 1:
                self._leases[resource_key] = (refcount - 1, conn_id)
            else:
                del self._leases[resource_key]
                self._lease_condition.notify_all()

    def _release_all_leases(self, conn_id: int) -> None:
        """Release every lease held by conn_id. Called on disconnect."""
        with self._lease_condition:
            released_keys = [k for k, (_, holder) in self._leases.items() if holder == conn_id]
            for key in released_keys:
                del self._leases[key]
            if released_keys:
                self._lease_condition.notify_all()

    # -- served switches: route ownership, the command gate, crash recovery ---------------

    def _driver_for(self, resource: str, role: str = "") -> tuple[str, Any] | None:
        """The (role, driver) that talks to the switch at *resource*, preferring *role*."""
        if role in self._switch_resource and self._switch_resource[role] == resource:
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
            return
        role, driver = found
        closed_by = "still closed by" if stopping else "left closed by"
        why = "as the instrument server stopped" if stopping else "which disconnected"
        separator = "" if stopping else ","
        try:
            driver.open_channels([channel])
        except Exception as exc:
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

    def _take_switch_gate(self, resource: str, timeout: float) -> bool:
        """Take the per-switch command gate; ``False`` when it was not free in *timeout*."""
        return self._switch_gates[resource].acquire(timeout=max(timeout, 0.0))

    def _release_switch_gate(self, resource: str) -> None:
        self._switch_gates[resource].release()

    def _retry_orphans(self, resource: str) -> None:
        """Try again to open each orphaned channel of *resource* (call under the gate)."""
        for key in sorted(k for k in self._orphans if k[0] == resource):
            role, holder = self._orphans[key]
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
                continue
            del self._orphans[key]
            logger.warning(
                "Opened orphaned channel %s on switch %s (role '%s') left closed by %s",
                key[1],
                resource,
                role,
                _holder_text(holder),
            )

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
                if owner is not None and owner[0] == conn_id:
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
        while True:
            if not self._take_switch_gate(
                resource, max(deadline - time.monotonic(), _RETRY_SECONDS)
            ):
                return RouteRefusal(kind="gate", resource=resource)
            refusal: RouteRefusal | None = None
            try:
                self._retry_orphans(resource)
                with self._route_lock:
                    whole = self._whole_switch.get(resource)
                    if whole is not None and whole[0] != conn_id:
                        refusal = RouteRefusal(kind="whole", resource=resource, holder=whole[2])
                    else:
                        for channel in wanted:
                            owner = self._channel_owners.get((resource, channel))
                            if owner is not None and owner[0] != conn_id:
                                refusal = RouteRefusal(
                                    kind="channel",
                                    resource=resource,
                                    channel=channel,
                                    holder=owner[1],
                                )
                                break
                    if refusal is None:
                        for channel in wanted:
                            self._channel_owners[(resource, channel)] = (
                                conn_id,
                                holder.model_copy(
                                    update={
                                        "channel": channel,
                                        "resource": channel_key(resource, channel),
                                    }
                                ),
                            )
                if refusal is None:
                    try:
                        driver.close_channels(channels)
                    except BaseException:
                        # A half-closed relay must stay findable: record it orphaned.
                        self._orphan_channels(resource, role, wanted, conn_id, holder)
                        raise
                    return None
            finally:
                self._release_switch_gate(resource)
            if time.monotonic() >= deadline:
                return refusal
            time.sleep(_RETRY_SECONDS)

    def _open_route(self, conn_id: int, role: str, channels: list[str], timeout: float) -> None:
        """Open a route's channels for a client under the gate, then drop its ownership."""
        resource = self._switch_resource[role]
        driver = self._instruments[role]
        gated = self._take_switch_gate(resource, timeout)
        if not gated:
            # Opening a relay is the safe direction: never skip it for a busy gate.
            logger.warning("Opening channels %s without the command gate of %s", channels, resource)
        try:
            if gated:
                self._retry_orphans(resource)
            try:
                driver.open_channels(channels)
            except BaseException:
                self._orphan_channels(resource, role, sorted(channels), conn_id, None)
                raise
            with self._route_lock:
                for channel in channels:
                    owner = self._channel_owners.get((resource, channel))
                    if owner is not None and owner[0] == conn_id:
                        del self._channel_owners[(resource, channel)]
                    self._orphans.pop((resource, channel), None)
        finally:
            if gated:
                self._release_switch_gate(resource)

    def _take_whole_switch(
        self, conn_id: int, role: str, timeout: float, holder: ResourceMeta | None
    ) -> SwitchRefusal | None:
        """Take (or re-enter) the whole-switch hold for a client, as ``take_whole_switch`` does."""
        resource = self._switch_resource[role]
        if not self._take_switch_gate(resource, timeout if timeout > 0 else 30.0):
            raise RouteConflictError(
                f"switch {resource} (role '{role}'): the command gate is held by another "
                f"process. Waited {timeout if timeout > 0 else 30.0:g} s."
            )
        try:
            with self._route_lock:
                owners = self._other_owners(resource, conn_id)
                if owners:
                    return SwitchRefusal(resource=resource, owners=owners)
                whole = self._whole_switch.get(resource)
                if whole is not None and whole[0] != conn_id:
                    return SwitchRefusal(resource=resource, holder=whole[2])
                count = whole[1] if whole is not None else 0
                self._whole_switch[resource] = (conn_id, count + 1, holder)
            return None
        finally:
            self._release_switch_gate(resource)

    def _release_whole_switch(self, conn_id: int, role: str) -> None:
        resource = self._switch_resource[role]
        with self._route_lock:
            whole = self._whole_switch.get(resource)
            if whole is None or whole[0] != conn_id:
                return
            if whole[1] > 1:
                self._whole_switch[resource] = (conn_id, whole[1] - 1, whole[2])
            else:
                del self._whole_switch[resource]

    def _other_owners(self, resource: str, conn_id: int) -> list[ResourceMeta]:
        """Holder details of channels other clients own on *resource*, by channel (lock held)."""
        owners = [
            holder
            for (res, _), (owner, holder) in self._channel_owners.items()
            if res == resource and owner != conn_id
        ]
        return sorted(owners, key=lambda holder: holder.channel)

    def _open_all(self, conn_id: int, role: str) -> SwitchRefusal | None:
        """``open_all`` on a served switch: refused while another client owns a channel."""
        resource = self._switch_resource[role]
        if not self._take_switch_gate(resource, 30.0):
            raise RouteConflictError(
                f"switch {resource} (role '{role}'): the command gate is held by another "
                "process. Waited 30 s."
            )
        try:
            with self._route_lock:
                owners = self._other_owners(resource, conn_id)
            if owners:
                return SwitchRefusal(resource=resource, owners=owners)
            self._instruments[role].open_all()
            with self._route_lock:
                for key in [
                    k
                    for k, (owner, _) in self._channel_owners.items()
                    if k[0] == resource and owner == conn_id
                ]:
                    del self._channel_owners[key]
            return None
        finally:
            self._release_switch_gate(resource)

    def _open_departed_routes(self, conn_id: int) -> None:
        """A client left with routes closed: open them at once, one channel per call."""
        with self._route_lock:
            for resource, whole in list(self._whole_switch.items()):
                if whole[0] == conn_id:
                    del self._whole_switch[resource]
            owned: dict[str, list[tuple[str, ResourceMeta]]] = {}
            for (resource, channel), (owner, holder) in list(self._channel_owners.items()):
                if owner == conn_id:
                    owned.setdefault(resource, []).append((channel, holder))
                    del self._channel_owners[(resource, channel)]
        for resource, held in owned.items():
            self._open_held_channels(resource, held, stopping=False)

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

    def _open_held_channels(
        self, resource: str, held: list[tuple[str, ResourceMeta]], *, stopping: bool
    ) -> None:
        """Open *held* channels of *resource* under its gate (without it when it stays busy)."""
        if resource not in self._switch_gates:
            return
        gated = self._take_switch_gate(resource, _DEAD_CLIENT_TIMEOUT)
        if not gated:
            logger.warning("Opening channels of %s without its command gate", resource)
        try:
            for channel, holder in sorted(held, key=lambda item: item[0]):
                self._open_channel_or_orphan(
                    resource, channel, holder.role, holder, stopping=stopping
                )
        finally:
            if gated:
                self._release_switch_gate(resource)

    def _handle_client(self, conn: Any) -> None:
        """Handle requests from a single client connection."""
        conn_id = id(conn)
        try:
            while not self._stopping.is_set():
                try:
                    msg = conn.recv()
                except (EOFError, OSError):
                    break

                if msg[0] == _DISCONNECT:
                    break

                if msg[0] == _CONNECT:
                    try:
                        conn.send(("ok", self._connect_role(msg[1])))
                    except (OSError, EOFError):
                        break
                    except Exception as exc:
                        try:
                            conn.send(("error", f"{type(exc).__name__}: {exc}"))
                        except (OSError, EOFError):
                            break
                    continue

                if msg[0] in (_CLOSE_ROUTE, _OPEN_ROUTE):
                    if not self._answer_route(conn, conn_id, msg):
                        break
                    continue

                if msg[0] == _RESERVE:
                    role, timeout = msg[1], msg[2]
                    holder = msg[3] if len(msg) > 3 else None
                    if role in self._switch_resource:
                        try:
                            reply = self._reply_for_whole_switch(conn_id, role, timeout, holder)
                            conn.send(reply)
                        except (OSError, EOFError):
                            break
                        continue
                    resource_key = self._role_to_resource.get(role)
                    if resource_key is None:
                        try:
                            conn.send(("ok", None))
                        except (OSError, EOFError):
                            break
                        continue
                    granted = self._acquire_lease(resource_key, conn_id, timeout)
                    try:
                        if granted:
                            conn.send(("ok", None))
                        else:
                            conn.send(("resource_in_use", resource_key))
                    except (OSError, EOFError):
                        if granted:
                            self._release_lease(resource_key, conn_id)
                        break
                    continue

                if msg[0] == _RELEASE:
                    _, role = msg
                    resource_key = self._role_to_resource.get(role)
                    if role in self._switch_resource:
                        self._release_whole_switch(conn_id, role)
                    elif resource_key is not None:
                        self._release_lease(resource_key, conn_id)
                    try:
                        conn.send(("ok", None))
                    except (OSError, EOFError):
                        break
                    continue

                role, action, *rest = msg
                driver = self._instruments.get(role)
                if driver is None:
                    conn.send(("error", f"Unknown role: {role!r}"))
                    continue

                if role in self._switch_resource and action == "open_all":
                    try:
                        conn.send(self._reply_for_open_all(conn_id, role))
                    except (OSError, EOFError):
                        break
                    continue

                resource_key = self._role_to_resource.get(role)

                if resource_key:
                    with self._lease_condition:
                        existing = self._leases.get(resource_key)
                        refused = existing is not None and existing[1] != conn_id
                    if refused:
                        try:
                            conn.send(
                                (
                                    "error",
                                    f"ResourceInUse: {resource_key!r} reserved by another client",
                                )
                            )
                        except (OSError, EOFError):
                            break
                        continue

                lock = self._locks.get(resource_key) if resource_key else None
                try:
                    if lock is not None:
                        if not lock.acquire(timeout=_DEAD_CLIENT_TIMEOUT):
                            logger.warning(
                                "Lock for '%s' timed out after %.0fs — "
                                "possible dead client, force-proceeding",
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
                        result = self._dispatch(driver, action, rest)
                        conn.send(("ok", result))
                    finally:
                        if lock is not None:
                            lock.release()
                except Exception as exc:
                    try:
                        conn.send(("error", f"{type(exc).__name__}: {exc}"))
                    except (OSError, EOFError):
                        break
        finally:
            self._open_departed_routes(conn_id)
            self._release_all_leases(conn_id)
            try:
                conn.close()
            except OSError:
                pass

            with self._ref_lock:
                self._ref_count = max(0, self._ref_count - 1)
                remaining = self._ref_count

            if remaining == 0:
                self._shutdown()

    def _reply_for_whole_switch(
        self, conn_id: int, role: str, timeout: float, holder: ResourceMeta | None
    ) -> tuple[str, Any]:
        """The reply to a whole-switch ``_RESERVE`` of a served switch."""
        try:
            refusal = self._take_whole_switch(conn_id, role, timeout, holder)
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

    def _answer_route(self, conn: Any, conn_id: int, msg: tuple[Any, ...]) -> bool:
        """Run a close-route or open-route message and reply; ``False`` when the client is gone."""
        role = msg[1]
        try:
            if role not in self._switch_resource:
                reply: tuple[str, Any] = ("error", f"Not a served switch: {role!r}")
            elif msg[0] == _CLOSE_ROUTE:
                _, _, channels, holder, timeout = msg
                refusal = self._close_route(conn_id, role, channels, holder, timeout)
                reply = ("ok", None) if refusal is None else ("route_conflict", refusal)
            else:
                _, _, channels, timeout = msg
                self._open_route(conn_id, role, channels, timeout)
                reply = ("ok", None)
        except Exception as exc:
            reply = ("error", f"{type(exc).__name__}: {exc}")
        try:
            conn.send(reply)
        except (OSError, EOFError):
            return False
        return True

    @staticmethod
    def _dispatch(driver: Any, action: str, rest: list[Any]) -> Any:
        """Execute a single request against the driver."""
        if action == _GETATTR:
            name = rest[0]
            attr = getattr(driver, name)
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
        attr = getattr(driver, action)
        return attr(*args, **kwargs)


class RemoteInstrumentProxy:
    """Transparent proxy to an instrument hosted by an InstrumentServer.

    Looks exactly like a local driver. Method calls, property reads, and
    property writes are forwarded via RPC. Tests, RoutedProxy, and
    InstrumentProxy all interact with this transparently.

    Args:
        address: Server address as ``(host, port)`` tuple.
        role: Instrument role name on the server.
    """

    def __init__(self, address: tuple[str, int], role: str) -> None:
        object.__setattr__(self, "_address", address)
        object.__setattr__(self, "_role", role)
        object.__setattr__(self, "_conn", Client(address, family="AF_INET"))

    def __getattr__(self, name: str) -> Any:
        conn = object.__getattribute__(self, "_conn")
        role = object.__getattribute__(self, "_role")

        conn.send((role, _GETATTR, name))
        status, result = conn.recv()
        if status == "error":
            raise RuntimeError(result)

        tag, payload = result
        if tag == "callable":

            def _remote_call(*args: Any, **kwargs: Any) -> Any:
                conn.send((role, name, args, kwargs))
                st, res = conn.recv()
                if st == "error":
                    raise RuntimeError(res)
                if st == "switch_refused":
                    raise _switch_refused_error(role, res)
                return res

            return _remote_call

        return payload

    def __setattr__(self, name: str, value: Any) -> None:
        conn = object.__getattribute__(self, "_conn")
        role = object.__getattribute__(self, "_role")
        conn.send((role, _SETATTR, name, value))
        status, result = conn.recv()
        if status == "error":
            raise RuntimeError(result)

    def __dir__(self) -> list[str]:
        conn = object.__getattribute__(self, "_conn")
        role = object.__getattribute__(self, "_role")
        conn.send((role, _DIR))
        status, result = conn.recv()
        if status == "error":
            return []
        return result

    def __repr__(self) -> str:
        role = object.__getattribute__(self, "_role")
        address = object.__getattribute__(self, "_address")
        return f"<RemoteInstrumentProxy({role!r}, {address[0]}:{address[1]})>"

    def reserve(self, timeout: float = 0, holder: ResourceMeta | None = None) -> None:
        """Acquire an exclusive step-duration lease on the server.

        Re-entrant for this proxy's connection: a second call increments
        the refcount without blocking. Each call requires a matching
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
        conn = object.__getattribute__(self, "_conn")
        role = object.__getattribute__(self, "_role")
        conn.send((_RESERVE, role, timeout, holder))
        status, result = conn.recv()
        if status == "resource_in_use":
            raise ResourceInUse(result)
        if status == "switch_refused":
            raise _switch_refused_error(role, result)
        if status == "error":
            raise RuntimeError(result)

    def connect(self) -> ServedIdentity | None:
        """Ask the server to connect this role (the first ask connects it) and return the
        identity check it made then; ``None`` when the role connected before the server
        started or the server checks no identity."""
        conn = object.__getattribute__(self, "_conn")
        role = object.__getattribute__(self, "_role")
        conn.send((_CONNECT, role))
        status, result = conn.recv()
        if status == "error":
            raise RuntimeError(result)
        return result

    def close_route(
        self, channels: list[str], holder: ResourceMeta, timeout: float
    ) -> RouteRefusal | None:
        """Close *channels* of this served switch for this client.

        Returns ``None`` when closed, or why it was refused after waiting *timeout* seconds.
        """
        conn = object.__getattribute__(self, "_conn")
        role = object.__getattribute__(self, "_role")
        conn.send((_CLOSE_ROUTE, role, channels, holder, timeout))
        status, result = conn.recv()
        if status == "error":
            raise RuntimeError(result)
        return result if status == "route_conflict" else None

    def open_route(self, channels: list[str], timeout: float) -> None:
        """Open *channels* of this served switch, releasing this client's ownership."""
        conn = object.__getattribute__(self, "_conn")
        role = object.__getattribute__(self, "_role")
        conn.send((_OPEN_ROUTE, role, channels, timeout))
        status, result = conn.recv()
        if status == "error":
            raise RuntimeError(result)

    def release_reservation(self) -> None:
        """Decrement the lease refcount on the server.

        A no-op (server-side) if no lease is held by this connection.
        """
        conn = object.__getattribute__(self, "_conn")
        role = object.__getattribute__(self, "_role")
        conn.send((_RELEASE, role))
        _status, _result = conn.recv()

    def disconnect(self) -> None:
        """Public lifecycle method: release this proxy's server connection.

        Used by :func:`testerkit.instruments.lifecycle.disconnect`. Only this client's
        connection goes: the shared driver stays connected for the other sites, and the
        process that owns the server disconnects it when the run ends.
        """
        self._disconnect()

    def _disconnect(self) -> None:
        """Release the proxy's server connection (no remote call)."""
        conn = object.__getattribute__(self, "_conn")
        try:
            conn.send((_DISCONNECT,))
        except (OSError, EOFError):
            pass
        try:
            conn.close()
        except OSError:
            pass

    def __del__(self) -> None:
        try:
            self._disconnect()
        except (OSError, EOFError):
            pass


def _switch_refused_error(role: str, refusal: SwitchRefusal) -> RouteConflictError:
    """The error for open_all or whole-switch use of a served switch the server refused."""
    if refusal.owners:
        return RouteConflictError(open_all_refused_message(refusal.resource, role, refusal.owners))
    return RouteConflictError(
        f"switch {refusal.resource} (role '{role}') is already in use as a whole by "
        f"{'another process' if refusal.holder is None else describe_holder(refusal.holder)}."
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
