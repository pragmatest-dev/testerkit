"""Standalone Flight server daemon.

Spawned by ``FlightDaemonManager.acquire()`` as a detached process.
Monitors ref count and exits after idle timeout.

Usage (internal — not called directly)::

    python -m testerkit.data.channels._flight_daemon <channels_dir> <host> <port>
"""

from __future__ import annotations

import sys
import threading
from pathlib import Path
from uuid import UUID

import pyarrow as pa

from testerkit.config_errors import warn
from testerkit.data._duckdb_flight_server import DuckDBFlightServer
from testerkit.data.channels.flight_manager import FlightDaemonManager
from testerkit.data.channels.server import register_channel_hooks
from testerkit.data.channels.store import ChannelStore
from testerkit.data.index_wait import INDEX_STATUS_ACTION


def daemon_run(channels_dir: Path, host: str, port: int) -> None:
    """Entry point for the daemon process. Blocks until idle timeout."""
    mgr = FlightDaemonManager(channels_dir, host, port)

    # index=True: the daemon owns the warm at-rest index and serves
    # query from it. Opt 1 — it indexes producer files + live do_put
    # rows; it does NOT persist its own segment copy.
    store = ChannelStore(channels_dir.parent, UUID(int=0), index=True)
    # scan=False: the cold build runs on the background scan thread so the daemon
    # answers immediately instead of after a full pass over every segment.
    store.open(scan=False)
    if store._index is not None:
        store._index.start_background_scan()

    location = f"grpc://{host}:{port}"
    # parallel=True: channels registers no DuckDB conn on the server, so the
    # server-wide lock would only serialize concurrent producers' do_put for
    # nothing — the store owns its own index locking. This matches the bespoke
    # server's lock-free do_put (concurrent-write capacity).
    server = DuckDBFlightServer(location, parallel=True)
    register_channel_hooks(server, store)
    if store._index is not None:
        server.register_action(INDEX_STATUS_ACTION, store._index.build.action)
    actual_location = f"grpc://{host}:{server.port}"

    # Write port file (doubles as ready signal) and PID
    (channels_dir / "_flight_port").write_text(actual_location)
    mgr.write_ready()
    mgr.update_state(location=actual_location)

    # Serve in background thread
    threading.Thread(target=server.serve, daemon=True).start()

    # Block until idle timeout
    mgr.monitor_refs()

    # Shut down — narrow catches let real bugs surface in daemon logs;
    # transport / file errors are expected during shutdown and become warnings.
    try:
        server.shutdown()
    except (OSError, RuntimeError, pa.ArrowException) as exc:
        warn(f"Failed to shut down Flight server: {exc}", stacklevel=2)
    try:
        store.close()
    except (OSError, RuntimeError, pa.ArrowException) as exc:
        warn(f"Failed to close ChannelStore: {exc}", stacklevel=2)

    mgr.cleanup_state_files()


if __name__ == "__main__":
    channels_dir = Path(sys.argv[1])
    host = sys.argv[2]
    port = int(sys.argv[3])
    daemon_run(channels_dir, host, port)
