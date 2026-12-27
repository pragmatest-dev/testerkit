"""The background services of a data directory."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from testerkit.data._daemon_lifecycle import DaemonManager


def service_managers() -> dict[str, type[DaemonManager]]:
    """Every service by the name of its folder under the data directory, the one place they
    are listed. Ordered for stopping: a service comes before each one it uses (the runs
    service reads events)."""
    from testerkit.data.channels.flight_manager import FlightDaemonManager
    from testerkit.data.duckdb_manager import DuckDBDaemonManager
    from testerkit.data.files.catalog_manager import FilesCatalogManager
    from testerkit.data.runs_duckdb_manager import RunsDuckDBManager

    return {
        "runs": RunsDuckDBManager,
        "events": DuckDBDaemonManager,
        "channels": FlightDaemonManager,
        "files": FilesCatalogManager,
    }
