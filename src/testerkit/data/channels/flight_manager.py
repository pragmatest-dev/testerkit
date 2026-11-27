"""Flight server daemon manager.

Subclasses ``DaemonManager`` for the Arrow Flight channel server.
Extends the base with gRPC location tracking — the daemon writes its
actual port to a file, which ``acquire()`` reads and stores in state.
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path
from typing import Any

from testerkit.data._daemon_lifecycle import DaemonManager, _installed_version, wait_for_location
from testerkit.data._flight_query import probe_sql
from testerkit.data.channels.models import CHANNEL_SCHEMA_VERSION


class FlightDaemonManager(DaemonManager):
    """Manages the Arrow Flight channel streaming daemon."""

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
        """The testerkit version plus the channels schema stamp, so a daemon
        started under another schema epoch is not reused."""
        return {"testerkit_version": _installed_version(), "schema_version": CHANNEL_SCHEMA_VERSION}

    def _can_reuse(self, running_state: dict[str, Any]) -> bool:
        """The version ratchet, and the running daemon's schema stamp must equal
        ours. A daemon without a stamp predates the epoch and is replaced."""
        return running_state.get("schema_version") == CHANNEL_SCHEMA_VERSION and super()._can_reuse(
            running_state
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

        Probes the daemon after acquiring (via the lock-free ``__ping__`` verb —
        connectivity, not data; only an exception is dead): a wedged or dead
        Flight thread is killed and respawned so callers get a working
        connection. The ping must NOT touch the store/index — a probe that took
        ``_index_lock`` under write load would false-fail and respawn a healthy
        busy daemon. Shares ``probe_sql`` with every other store on the shared
        server, differing only in the lock-free payload.
        """
        super().acquire()
        location = wait_for_location(self, self._dir, "channels")
        if not probe_sql(location, "channels", payload="__ping__"):
            warnings.warn(
                f"Channels Flight daemon at {location} is not responding — killing and respawning.",
                stacklevel=2,
            )
            self.force_restart()
            super().acquire()
            location = wait_for_location(self, self._dir, "channels")
        return location


# Module-level convenience API


def acquire(channels_dir: Path, host: str = "127.0.0.1", port: int = 0) -> str:
    """Acquire a reference to the Flight server, starting it if needed.

    Returns the gRPC location string (e.g. ``grpc://127.0.0.1:12345``).
    """
    return FlightDaemonManager(channels_dir, host, port).acquire_location()


def release(channels_dir: Path) -> None:
    """Release our reference to the Flight server."""
    FlightDaemonManager(channels_dir).release()
