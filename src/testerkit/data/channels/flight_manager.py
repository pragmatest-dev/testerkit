"""Flight server daemon manager.

Subclasses ``DaemonManager`` for the Arrow Flight channel server.
Extends the base with gRPC location tracking — the daemon writes its
actual port to a file, which ``acquire()`` reads and stores in state.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from testerkit.data._daemon_lifecycle import DaemonManager, _installed_version, _version_tuple
from testerkit.data._flight_query import probe_sql
from testerkit.data.channels.models import CHANNEL_SCHEMA_VERSION

# Raised with a change to what a query may ask, so that two checkouts of one version don't share
# a service that ignores part of it: 1 reads ``sample_count``; 2 reads ``writer_key``, and its
# live rows carry it.
_QUERY_FORMAT = 2


class FlightDaemonManager(DaemonManager):
    """Manages the Arrow Flight channel streaming service."""

    _state_name = "_flight.json"
    _lock_name = "_flight.lock"
    _ready_name = "_flight_port"  # port file doubles as ready signal
    _pid_name = "_flight_pid"

    def __init__(
        self,
        channels_dir: Path,
        host: str = "127.0.0.1",
        port: int = 0,
    ) -> None:
        super().__init__(channels_dir)
        self._host = host
        self._port = port

    def _daemon_identity(self) -> dict[str, Any]:
        """The testerkit version, the channels schema stamp, so a daemon started under another
        schema epoch is not reused, and the query format it understands."""
        return {
            "testerkit_version": _installed_version(),
            "schema_version": CHANNEL_SCHEMA_VERSION,
            "query_format": _QUERY_FORMAT,
        }

    def _is_newer(self, running_state: dict[str, Any]) -> bool:
        """The version decides; at the same version number, the higher schema stamp."""
        theirs = _version_tuple(running_state.get("testerkit_version", "0.0.0"))
        if theirs != _version_tuple(_installed_version()):
            return theirs > _version_tuple(_installed_version())
        stamp = running_state.get("schema_version", "0")
        return _version_tuple(stamp) > _version_tuple(CHANNEL_SCHEMA_VERSION)

    def _can_reuse(self, running_state: dict[str, Any]) -> bool:
        """The version ratchet, the running daemon's schema stamp must equal ours, and it must
        understand our queries. A daemon without a stamp or a query format predates it and is
        replaced."""
        return (
            running_state.get("schema_version") == CHANNEL_SCHEMA_VERSION
            and running_state.get("query_format", 0) >= _QUERY_FORMAT
            and super()._can_reuse(running_state)
        )

    def _spawn_cmd(self) -> list[str]:
        return [
            sys.executable,
            "-m",
            "testerkit.data.channels._flight_daemon",
            str(self._dir),
            self._host,
            str(self._port),
        ]

    def _post_spawn_state(self) -> dict:
        """Read the location from the port file after daemon starts."""
        port_file = self._dir / self._ready_name
        return {"location": port_file.read_text().strip()}

    def acquire_location(self) -> str:
        """Acquire a reference and return the gRPC location string.

        Probes the service after acquiring (via the lock-free ``__ping__`` verb —
        connectivity, not data; only an exception is dead): a wedged or dead
        Flight thread is killed and respawned so callers get a working
        connection. The ping must NOT touch the store/index — a probe that took
        ``_index_lock`` under write load would false-fail and respawn a healthy
        busy service. Shares ``probe_sql`` with every other store on the shared
        server, differing only in the lock-free payload.
        """
        return self.acquire_answering(
            "channels", lambda location: probe_sql(location, "channels", payload="__ping__")
        )


# Module-level convenience API


def acquire(channels_dir: Path, host: str = "127.0.0.1", port: int = 0) -> str:
    """Acquire a reference to the Flight server, starting it if needed.

    Returns the gRPC location string (e.g. ``grpc://127.0.0.1:12345``).
    """
    return FlightDaemonManager(channels_dir, host, port).acquire_location()


def release(channels_dir: Path) -> None:
    """Release our reference to the Flight server."""
    FlightDaemonManager(channels_dir).release()
