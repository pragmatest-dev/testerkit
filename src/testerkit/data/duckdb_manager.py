"""DuckDB event index daemon manager.

Subclasses ``DaemonManager`` for the DuckDB-specific daemon.
Clients call ``acquire()`` / ``release()``.

Arrow IPC files are the crash-safe source of truth. The in-memory
DuckDB index is rebuilt from IPC files on every daemon start.
"""

from __future__ import annotations

import warnings
from pathlib import Path
from typing import Any

from testerkit.data._daemon_lifecycle import DaemonManager, _installed_version, wait_for_location
from testerkit.data._flight_query import probe_sql
from testerkit.data.schema_dispatch import cached_fingerprint
from testerkit.data.schema_versions import SchemaStore


class DuckDBDaemonManager(DaemonManager):
    """Manages the DuckDB event index daemon."""

    _state_name = "_duckdb.json"
    _lock_name = "_duckdb.lock"
    _ready_name = "_duckdb_ready"
    _pid_name = "_duckdb_pid"
    _daemon_module = "testerkit.data._duckdb_daemon"
    _port_file = "_duckdb_flight_port"

    # Events keys daemon reuse on the projection FINGERPRINT as well as the
    # testerkit version (the base-class ratchet) — parity with
    # ``RunsDuckDBManager`` (#64). ``_projection_fingerprint`` is imported
    # lazily inside the methods to break the import cycle (the daemon module
    # imports this manager).

    @staticmethod
    def _fingerprint() -> str:
        from testerkit.data._duckdb_daemon import _projection_fingerprint

        return cached_fingerprint(
            _projection_fingerprint, SchemaStore.EVENTS_ENVELOPE, SchemaStore.EVENT_CATALOG
        )

    def _daemon_identity(self) -> dict[str, Any]:
        """Stamp the projection fingerprint and the version into the state file,
        so ``_can_reuse`` can compare both."""
        return {"testerkit_version": _installed_version(), "fingerprint": self._fingerprint()}

    def _can_reuse(self, running_state: dict[str, Any]) -> bool:
        """Reuse only a daemon whose projection fingerprint matches ours AND whose
        version is the same or newer. A different or missing fingerprint means a
        different-shaped index; an older daemon runs older code, which the
        fingerprint does not see (most fixes leave the index shape unchanged)."""
        return running_state.get("fingerprint") == self._fingerprint() and super()._can_reuse(
            running_state
        )


# Module-level convenience — EventStore uses these directly.


def acquire(events_dir: Path) -> str:
    """Acquire a reference to the DuckDB daemon, starting it if needed.

    Returns the gRPC location string for Flight queries. Probes the daemon
    after acquiring: if its Flight thread is wedged or dead (PID alive but not
    responding), it's killed and respawned so callers get a working connection.
    """
    mgr = DuckDBDaemonManager(events_dir)
    mgr.acquire()
    location = wait_for_location(mgr, events_dir, "events")
    if not probe_sql(location, "events"):
        warnings.warn(
            f"Events daemon at {location} is not responding — killing and respawning.",
            stacklevel=2,
        )
        mgr.force_restart()
        mgr.acquire()
        location = wait_for_location(mgr, events_dir, "events")
    return location


def release(events_dir: Path) -> None:
    """Release our reference to the DuckDB daemon."""
    DuckDBDaemonManager(events_dir).release()
