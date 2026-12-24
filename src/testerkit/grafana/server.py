"""PostgreSQL wire-protocol server over TesterKit's daemons.

Exposes the run, event and channel stores as one SQL endpoint that Grafana's
built-in PostgreSQL datasource can query directly.  No plugins, no file mounts,
and no data files read here: every statement is answered by the store's daemon
from its derived index, so a query costs what the query asks for, not the size
of the history.

A statement reads from ONE store: the run tables (``runs``, ``measurements``,
``measurement_values``, ``instruments``), ``events`` or ``channels``.  The
tables Grafana sees are the same names the provisioned dashboards use; each is
defined here as a view over the daemon's own index tables (column names and
UTC timestamps shaped for the PostgreSQL wire protocol).

Usage (standalone):
    python -m testerkit.grafana.server [--data-dir PATH] [--port 5433]
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

import pyarrow as pa

from testerkit.data import duckdb_manager, runs_duckdb_manager
from testerkit.data._flight_query import FlightQueryClient
from testerkit.data.channels import flight_manager
from testerkit.data.channels.models import CHANNELS_FLIGHT_DB
from testerkit.data.channels.server import SQL_VERB_PREFIX

if TYPE_CHECKING:
    from buenavista import postgres  # pyright: ignore[reportMissingImports]

# View definitions, in dependency order (``measurement_values`` reads the daemon's
# ``measurements`` view, so it is defined before the ``measurements`` view that
# shadows it).  Timestamps are converted ``AT TIME ZONE 'UTC'`` because the
# PostgreSQL wire layer cannot serialize TIMESTAMPTZ.
_VIEW_SQL: dict[str, str] = {
    "measurement_values": (
        "SELECT * EXCLUDE (measurement_value, measurement_outcome, measurement_unit, "
        "limit_nominal, measurement_timestamp, run_started_at, run_ended_at, "
        "step_started_at, step_ended_at), "
        "measurement_value AS value, measurement_outcome AS outcome, "
        "measurement_unit AS units, limit_nominal AS nominal, "
        "measurement_timestamp AT TIME ZONE 'UTC' AS measurement_timestamp, "
        "run_started_at AT TIME ZONE 'UTC' AS run_started_at, "
        "run_ended_at AT TIME ZONE 'UTC' AS run_ended_at, "
        "step_started_at AT TIME ZONE 'UTC' AS step_started_at, "
        "step_ended_at AT TIME ZONE 'UTC' AS step_ended_at "
        "FROM measurements"
    ),
    "measurements": (
        "SELECT * REPLACE ("
        "run_started_at AT TIME ZONE 'UTC' AS run_started_at, "
        "run_ended_at AT TIME ZONE 'UTC' AS run_ended_at, "
        "step_started_at AT TIME ZONE 'UTC' AS step_started_at, "
        "step_ended_at AT TIME ZONE 'UTC' AS step_ended_at, "
        "measurement_timestamp AT TIME ZONE 'UTC' AS measurement_timestamp) "
        "FROM measurements"
    ),
    "runs": (
        "SELECT run_id, session_id, "
        "started_at AT TIME ZONE 'UTC' AS started_at, "
        "ended_at AT TIME ZONE 'UTC' AS ended_at, "
        "CAST(outcome AS VARCHAR) AS outcome, uut_serial_number, "
        "uut_part_number AS part_number, uut_lot_number AS lot, "
        "station_definition, station_name, part_definition, part_name, "
        "test_phase AS phase, num_measurements "
        "FROM runs"
    ),
    "instruments": (
        "SELECT * REPLACE ("
        "run_started_at AT TIME ZONE 'UTC' AS run_started_at, "
        "run_ended_at AT TIME ZONE 'UTC' AS run_ended_at) "
        "FROM instruments"
    ),
    "events": (
        "SELECT * REPLACE ("
        "occurred_at AT TIME ZONE 'UTC' AS occurred_at, "
        "received_at AT TIME ZONE 'UTC' AS received_at) "
        "FROM events"
    ),
    # Durable index plus the live overlay of samples not yet in a closed segment.
    "channels": (
        "SELECT channel_id, session_id, "
        "received_at AT TIME ZONE 'UTC' AS received_at, "
        "sampled_at AT TIME ZONE 'UTC' AS sampled_at, "
        "source_method, sample_interval, CASE WHEN value LIKE '{\"$numberDouble\":%' "
        "THEN TRY_CAST(split_part(value, '\"', 4) AS DOUBLE) "
        "ELSE TRY_CAST(value AS DOUBLE) END AS value, sample_offset "
        "FROM (SELECT * FROM channel_index UNION ALL SELECT * FROM live.channel_live)"
    ),
}

_STORE_OF: dict[str, str] = {
    "measurement_values": "runs",
    "measurements": "runs",
    "runs": "runs",
    "instruments": "runs",
    "events": "events",
    "channels": "channels",
}

_TABLE_REF = re.compile(r"\b(?:from|join)\s+([A-Za-z_]\w*)", re.IGNORECASE)
_LEADING_WITH = re.compile(r"^\s*with\s+", re.IGNORECASE)


def route(sql: str) -> tuple[str, str] | None:
    """Which store answers ``sql``, and the statement to send it.

    Returns ``(store, statement)`` where ``statement`` is ``sql`` preceded by the
    views for every TesterKit table it names, or ``None`` when it names none (a
    session statement such as ``SET`` or ``BEGIN``, answered locally).  Raises
    ``ValueError`` when one statement names tables of two stores.
    """
    names = {m.group(1).lower() for m in _TABLE_REF.finditer(sql)} & _STORE_OF.keys()
    if not names:
        return None
    stores = {_STORE_OF[n] for n in names}
    if len(stores) > 1:
        raise ValueError(
            f"a query can read one store; this one reads {', '.join(sorted(names))} "
            f"({' and '.join(sorted(stores))}). Run one query per store."
        )
    defs = ", ".join(f"{n} AS ({_VIEW_SQL[n]})" for n in _VIEW_SQL if n in names)
    leading = _LEADING_WITH.match(sql)
    if leading:
        return stores.pop(), f"WITH {defs}, {sql[leading.end() :]}"
    return stores.pop(), f"WITH {defs} {sql.strip()}"


class DaemonQueries:
    """One Flight client per store, started on first use."""

    def __init__(self, data_dir: Path) -> None:
        self._data_dir = data_dir
        self._clients: dict[str, FlightQueryClient] = {}

    def _client(self, store: str) -> FlightQueryClient:
        client = self._clients.get(store)
        if client is not None:
            return client
        base = self._data_dir
        if store == "runs":
            runs_dir = base / "runs"
            runs_dir.mkdir(parents=True, exist_ok=True)
            client = FlightQueryClient(
                runs_duckdb_manager.acquire(runs_dir),
                "runs",
                reacquire=lambda: runs_duckdb_manager.acquire(runs_dir),
                label="grafana runs",
            )
        elif store == "events":
            events_dir = base / "events"
            events_dir.mkdir(parents=True, exist_ok=True)
            client = FlightQueryClient(
                duckdb_manager.acquire(events_dir),
                "events",
                reacquire=lambda: duckdb_manager.acquire(events_dir),
                label="grafana events",
            )
        else:
            channels_dir = base / "channels"
            channels_dir.mkdir(parents=True, exist_ok=True)
            client = FlightQueryClient(
                flight_manager.acquire(channels_dir),
                CHANNELS_FLIGHT_DB,
                reacquire=lambda: flight_manager.acquire(channels_dir),
                label="grafana channels",
            )
        self._clients[store] = client
        return client

    def query(self, sql: str) -> pa.Table | None:
        """The Arrow result of ``sql`` from the daemon that owns its tables, or
        ``None`` when it names no TesterKit table."""
        routed = route(sql)
        if routed is None:
            return None
        store, statement = routed
        if store == "channels":
            statement = SQL_VERB_PREFIX + statement
        return self._client(store).query_arrow(statement)


def _create_server(
    queries: DaemonQueries,
    host: str = "127.0.0.1",
    port: int = 5433,
) -> postgres.BuenaVistaServer:
    """Create a Buena Vista pgwire server answering from the daemons."""
    from buenavista import bv_dialects, postgres  # pyright: ignore[reportMissingImports]
    from buenavista.examples.duckdb_postgres import (  # pyright: ignore[reportMissingImports]
        DuckDBPostgresRewriter,
    )

    from testerkit.grafana.session import DaemonConnection

    rewriter = DuckDBPostgresRewriter(bv_dialects.BVPostgres(), bv_dialects.BVDuckDB())
    return postgres.BuenaVistaServer((host, port), DaemonConnection(queries), rewriter=rewriter)


def serve(data_dir: Path, host: str = "127.0.0.1", port: int = 5433) -> None:
    """Start the pgwire server (blocks forever)."""
    server = _create_server(DaemonQueries(data_dir), host, port)
    print(f"TesterKit pgwire server listening on {host}:{port}")
    print("Connect Grafana PostgreSQL datasource to this address.")
    try:
        server.serve_forever()
    finally:
        server.shutdown()


if __name__ == "__main__":
    import sys

    from testerkit.data.data_dir import resolve_data_dir

    port = 5433
    rd = None
    args = sys.argv[1:]
    while args:
        if args[0] == "--port" and len(args) > 1:
            port = int(args[1])
            args = args[2:]
        elif args[0] == "--data-dir" and len(args) > 1:
            rd = Path(args[1])
            args = args[2:]
        else:
            args = args[1:]

    serve(resolve_data_dir(rd), port=port)
