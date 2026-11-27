"""PostgreSQL wire-protocol server backed by DuckDB.

Exposes all TesterKit data stores (runs/parquet, events/IPC, channels/IPC)
as a single SQL endpoint that Grafana's built-in PostgreSQL datasource
can query directly.  No plugins, no file mounts, no data duplication.

Uses Buena Vista for the pgwire layer and PyArrow for zero-copy IPC reads.

Usage (standalone):
    python -m testerkit.grafana.server [--data-dir PATH] [--port 5433]
"""

from __future__ import annotations

import logging
import re
import threading
import warnings
from pathlib import Path
from typing import TYPE_CHECKING

import duckdb
import pyarrow as pa
import pyarrow.ipc as ipc
import pyarrow.parquet as pq

from testerkit.data.events import EVENT_CATALOG_VERSION_KEY
from testerkit.data.schema_dispatch import (
    SchemaVersionRefused,
    dispatch,
    stamp_from_arrow_metadata,
)
from testerkit.data.schema_versions import SchemaStore

_log = logging.getLogger(__name__)

if TYPE_CHECKING:
    from buenavista import postgres  # pyright: ignore[reportMissingImports]


def _sql_path(p: Path) -> str:
    """Convert a path to a forward-slash string for use in SQL queries."""
    return str(p).replace("\\", "/")


_SCHEMA_VERSION_KEY = b"schema_version"

# The stamps each IPC table's files must carry (store, metadata key).
_IPC_STAMPS: dict[str, tuple[tuple[SchemaStore, bytes], ...]] = {
    "events": (
        (SchemaStore.EVENTS_ENVELOPE, _SCHEMA_VERSION_KEY),
        (SchemaStore.EVENT_CATALOG, EVENT_CATALOG_VERSION_KEY),
    ),
    "channels": ((SchemaStore.CHANNELS, _SCHEMA_VERSION_KEY),),
}


def _stamps_readable(
    metadata: dict[bytes, bytes] | None,
    stamps: tuple[tuple[SchemaStore, bytes], ...],
    path: Path,
) -> bool:
    """True when every stamp is one this TesterKit reads; otherwise warn and say False."""
    for store, key in stamps:
        try:
            dispatch(store, stamp_from_arrow_metadata(metadata, key))
        except SchemaVersionRefused as exc:
            warnings.warn(f"Skipping {path}: {exc}", stacklevel=3)
            return False
    return True


def _current_run_files(data_dir: Path) -> list[str]:
    """Run parquet files whose schema stamp this TesterKit reads (older epochs are skipped)."""
    files: list[str] = []
    for f in sorted((data_dir / "runs").rglob("*.parquet")):
        try:
            metadata = pq.ParquetFile(f).schema_arrow.metadata
        except (OSError, pa.ArrowInvalid) as exc:
            warnings.warn(f"Skipping {f}: {exc}", stacklevel=2)
            continue
        if _stamps_readable(metadata, ((SchemaStore.RUNS, _SCHEMA_VERSION_KEY),), f):
            files.append(_sql_path(f))
    return files


def _read_ipc_files(
    directory: Path, stamps: tuple[tuple[SchemaStore, bytes], ...]
) -> pa.Table | None:
    """Read all Arrow IPC files under *directory* whose stamps are readable into one table."""
    arrow_files = sorted(directory.rglob("*.arrow"))
    if not arrow_files:
        return None
    tables: list[pa.Table] = []
    for f in arrow_files:
        try:
            reader = ipc.open_stream(pa.OSFile(str(f), "rb"))
            if not _stamps_readable(reader.schema.metadata, stamps, f):
                continue
            tables.append(reader.read_all())
        except (OSError, pa.ArrowInvalid) as exc:
            warnings.warn(f"Skipping {f}: {exc}", stacklevel=2)
    if not tables:
        return None
    return pa.concat_tables(tables, promote_options="default")


def create_connection(data_dir: Path) -> duckdb.DuckDBPyConnection:
    """Create an in-memory DuckDB connection with VIEWs over TesterKit data.

    - ``measurements`` / ``runs``: VIEWs over Parquet files (lazy, live)
    - ``measurement_values``: flat one-row-per-measurement VIEW (UNNEST of
      the nested ``measurements`` list) for measurement-centric dashboards
    - ``events``: registered Arrow table from IPC files (zero-copy)
    - ``channels``: registered Arrow table from IPC files (zero-copy)
    """
    conn = duckdb.connect()
    run_files = _current_run_files(data_dir)
    # No readable run file: a glob that matches nothing, so the views bind as
    # they did for an empty directory.
    runs_source = (
        "[" + ", ".join(f"'{f}'" for f in run_files) + "]"
        if run_files
        else f"'{_sql_path(data_dir)}/runs/**/*.parquet'"
    )

    # Parquet-based views (lazy — DuckDB reads on query)
    conn.execute(
        f"CREATE OR REPLACE VIEW measurements AS "
        f"SELECT * REPLACE("
        f"run_started_at AT TIME ZONE 'UTC' AS run_started_at, "
        f"run_ended_at AT TIME ZONE 'UTC' AS run_ended_at, "
        f"step_started_at AT TIME ZONE 'UTC' AS step_started_at, "
        f"step_ended_at AT TIME ZONE 'UTC' AS step_ended_at, "
        f"vector_started_at AT TIME ZONE 'UTC' AS vector_started_at, "
        f"vector_ended_at AT TIME ZONE 'UTC' AS vector_ended_at) "
        f"FROM read_parquet({runs_source}, "
        f"union_by_name=true)"
    )
    conn.execute(
        "CREATE OR REPLACE VIEW runs AS "
        "SELECT run_id, first(session_id) AS session_id, "
        "min(run_started_at) AS started_at, "
        "max(run_ended_at) AS ended_at, "
        "first(run_outcome) AS outcome, first(uut_serial_number) AS uut_serial_number, "
        "first(uut_part_number) AS part_number, first(uut_lot_number) AS lot, "
        "first(station_definition) AS station_definition, "
        "first(station_name) AS station_name, "
        "first(part_definition) AS part_definition, first(part_name) AS part_name, "
        "first(test_phase) AS phase, count(*) AS num_measurements "
        "FROM measurements GROUP BY run_id"
    )
    # Flat one-row-per-measurement view: UNNEST the nested `measurements`
    # list (schema 2.0 nests measurements under each vector row). Column
    # names match what the measurement-centric dashboards query.
    conn.execute(
        "CREATE OR REPLACE VIEW measurement_values AS "
        "SELECT v.* EXCLUDE (measurements, inputs, outputs), "
        "m.name AS measurement_name, "
        "m.value AS value, "
        "m.unit AS units, "
        "m.outcome AS outcome, "
        "m.timestamp AT TIME ZONE 'UTC' AS measurement_timestamp, "
        "m.limit_low AS limit_low, "
        "m.limit_high AS limit_high, "
        "m.limit_nominal AS nominal, "
        "m.limit_comparator AS limit_comparator, "
        "m.characteristic AS characteristic, "
        "m.spec_ref AS spec_ref, "
        "m.uut_pin AS uut_pin, "
        "m.instrument_role AS instrument_role "
        "FROM measurements AS v, UNNEST(v.measurements) AS t(m) "
        "WHERE v.record_type = 'vector'"
    )

    # Arrow IPC data — load into DuckDB tables via PyArrow.
    # We use CREATE TABLE AS (arrow_scan) for cursor visibility across
    # BuenaVista sessions (conn.register is not visible from cursors).
    _load_all_ipc_tables(conn, data_dir)

    return conn


_IPC_TABLES: list[tuple[str, str, str]] = [
    (
        "events",
        "events",
        "occurred_at AT TIME ZONE 'UTC' AS occurred_at, "
        "received_at AT TIME ZONE 'UTC' AS received_at",
    ),
    (
        "channels",
        "channels",
        "received_at AT TIME ZONE 'UTC' AS received_at, "
        "sampled_at AT TIME ZONE 'UTC' AS sampled_at",
    ),
]


def _load_all_ipc_tables(conn: duckdb.DuckDBPyConnection, data_dir: Path) -> None:
    """Load all IPC-backed tables from the results directory."""
    for subdir, table_name, replace_expr in _IPC_TABLES:
        _load_ipc_table(conn, data_dir / subdir, table_name, replace_expr)


def _replace_expr_columns(replace_expr: str) -> list[str]:
    """Extract column names from a SQL REPLACE clause (e.g. 'col AT TIME ZONE ...')."""
    return re.findall(r"\b(\w+)\s+AT\s+TIME\s+ZONE", replace_expr)


def _load_ipc_table(
    conn: duckdb.DuckDBPyConnection,
    directory: Path,
    table_name: str,
    replace_expr: str,
) -> None:
    """Load Arrow IPC files from *directory* into a DuckDB table.

    *replace_expr* is a SQL REPLACE clause for AT TIME ZONE conversions
    needed for Buena Vista pgwire compatibility (TIMESTAMPTZ serialization).
    """
    if not directory.exists():
        return
    arrow_table = _read_ipc_files(directory, _IPC_STAMPS[table_name])
    if arrow_table is None:
        return

    # Filter replace_expr to only include columns present in the Arrow schema.
    # Missing columns are skipped (with a warning) rather than failing the load.
    schema_cols = set(arrow_table.schema.names)
    missing = [col for col in _replace_expr_columns(replace_expr) if col not in schema_cols]
    for col in missing:
        _log.warning(
            "IPC table '%s': column '%s' not found in Arrow schema — skipping time zone conversion",
            table_name,
            col,
        )
    if missing:
        missing_set = set(missing)
        parts = [p.strip() for p in replace_expr.split(",")]
        parts = [p for p in parts if not any(p.startswith(c) for c in missing_set)]
        replace_expr = ", ".join(parts)

    tmp = f"_{table_name}_arrow"
    conn.register(tmp, arrow_table)
    if replace_expr:
        conn.execute(
            f"CREATE OR REPLACE TABLE {table_name} AS SELECT * REPLACE({replace_expr}) FROM {tmp}"
        )
    else:
        conn.execute(f"CREATE OR REPLACE TABLE {table_name} AS SELECT * FROM {tmp}")
    conn.unregister(tmp)


def _create_server(
    conn: duckdb.DuckDBPyConnection,
    host: str = "127.0.0.1",
    port: int = 5433,
) -> postgres.BuenaVistaServer:
    """Create a Buena Vista pgwire server wrapping a DuckDB connection."""
    from buenavista import bv_dialects, postgres  # pyright: ignore[reportMissingImports]
    from buenavista.backends.duckdb import DuckDBConnection  # pyright: ignore[reportMissingImports]
    from buenavista.examples.duckdb_postgres import (  # pyright: ignore[reportMissingImports]
        DuckDBPostgresRewriter,
    )

    rewriter = DuckDBPostgresRewriter(bv_dialects.BVPostgres(), bv_dialects.BVDuckDB())
    server = postgres.BuenaVistaServer((host, port), DuckDBConnection(conn), rewriter=rewriter)
    return server


def serve(
    data_dir: Path,
    host: str = "127.0.0.1",
    port: int = 5433,
    *,
    refresh_seconds: int = 30,
) -> None:
    """Start the pgwire server (blocks forever).

    A background thread re-reads Arrow IPC files every *refresh_seconds*
    so Grafana sees new events/channels without a server restart.
    """
    conn = create_connection(data_dir)
    server = _create_server(conn, host, port)

    # Background refresh for IPC-backed tables
    stop_event = threading.Event()

    def _refresh_loop() -> None:
        consecutive_failures = 0
        while not stop_event.wait(refresh_seconds):
            try:
                _refresh_ipc_tables(conn, data_dir)
                consecutive_failures = 0
            except (OSError, pa.ArrowInvalid, duckdb.Error) as exc:
                consecutive_failures += 1
                if consecutive_failures >= 5:
                    _log.error(
                        "IPC refresh failing repeatedly (%d times): %s — "
                        "Grafana may see stale data. Restart with: testerkit grafana serve",
                        consecutive_failures,
                        exc,
                    )
                else:
                    warnings.warn(f"IPC refresh failed: {exc}", stacklevel=2)

    refresh_thread = threading.Thread(target=_refresh_loop, daemon=True, name="grafana-ipc-refresh")
    refresh_thread.start()

    print(f"TesterKit pgwire server listening on {host}:{port}")
    print("Connect Grafana PostgreSQL datasource to this address.")
    try:
        server.serve_forever()
    finally:
        stop_event.set()
        server.shutdown()
        conn.close()


def _refresh_ipc_tables(conn: duckdb.DuckDBPyConnection, data_dir: Path) -> None:
    """Re-read Arrow IPC files and replace in-memory tables."""
    _load_all_ipc_tables(conn, data_dir)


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
