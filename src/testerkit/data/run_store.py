"""RunStore — query API for parquet test run data.

Mirrors EventStore's pattern: parquet files are the source of truth,
a DuckDB daemon indexes them, and RunStore provides a clean query API.
ParquetBackend keeps the write path; RunStore owns reads + ref management.

Construct once and reuse across notebook cells or long-running scripts.
The analytical daemon is a separate process with its own PID-ref and idle
timeout, so forgetting to call ``close()`` does not leak it. ``close()``
and ``with`` are optional.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.flight as flight
import pyarrow.parquet as pq

from testerkit.config_errors import warn
from testerkit.data import runs_duckdb_manager
from testerkit.data._flight_query import FlightQueryClient, call_options
from testerkit.data._run_refusals import UNSAVED_PREFIX
from testerkit.data._sql_helpers import io_map_select
from testerkit.data._sql_helpers import sql_escape as _sql_escape
from testerkit.data.backends._row_helpers import _decode_io_maps
from testerkit.data.data_dir import resolve_data_dir, runs_folder
from testerkit.data.index_wait import IndexNotReadyError
from testerkit.data.models import RunSummary
from testerkit.data.old_names import upgrade_run_table
from testerkit.data.run_ids import in_run

logger = logging.getLogger(__name__)


class DataUnavailable(Exception):
    """Raised when a run's parquet data is not locally accessible.

    The run's metadata (outcome, started_at, measurement stats) remains
    queryable from the index.  Raw scalars and ref data require the file.
    """

    def __init__(self, file_path: str, *, status: str = "missing") -> None:
        self.file_path = file_path
        self.status = status
        super().__init__(f"Run data {status}: {file_path}")


class RunStore:
    """Query API for parquet test run data.

    Uses a ref-counted in-memory DuckDB service for indexed queries — same
    lifecycle pattern as EventStore. Queries go via Arrow Flight (gRPC).

    Construct once and reuse across calls. ``close()`` / ``with`` are optional
    — the service is a separate process that self-manages via PID-ref and idle
    timeout, so forgetting to close does not leak it.
    """

    def __init__(self, *, _data_dir: Path | str | None = None) -> None:
        data_dir = resolve_data_dir(_data_dir)

        self._runs_dir = runs_folder(data_dir)
        self._runs_dir.mkdir(parents=True, exist_ok=True)

        # Start daemon and get gRPC location
        self._location = runs_duckdb_manager.acquire(self._runs_dir)

        # Flight query client (shared retry logic with EventStore)
        self._flight = FlightQueryClient(
            self._location,
            "runs",
            reacquire=lambda: runs_duckdb_manager.acquire(self._runs_dir),
            label="RunStore",
        )

    def _flight_query(self, sql: str) -> list[dict[str, Any]]:
        """Execute a SQL query via Flight and return list of dicts."""
        return self._flight.query(sql)

    # --- Query API ---

    def list_runs(self, limit: int = 50) -> list[RunSummary]:
        """List recent test runs, most recent first."""
        rows = self._flight_query(f"""
            SELECT file_path, run_id, session_id, uut_serial_number, station_definition,
                   outcome, started_at, num_measurements,
                   test_phase, run_rehearsal, part_definition, operator_id,
                   project_name
            FROM runs
            ORDER BY started_at DESC
            LIMIT {limit}
        """)

        return [
            RunSummary(
                run_id=r["run_id"],
                session_id=r.get("session_id"),
                started_at=r.get("started_at"),
                uut_serial_number=r.get("uut_serial_number"),
                station_definition=r.get("station_definition"),
                outcome=r.get("outcome"),
                total_measurements=r.get("num_measurements", 0),
                test_phase=r.get("test_phase"),
                run_rehearsal=r.get("run_rehearsal"),
                part_definition=r.get("part_definition"),
                operator_id=r.get("operator_id"),
                project_name=r.get("project_name"),
                file_path=r.get("file_path"),
            )
            for r in rows
        ]

    def find_run_file(self, run_id: str) -> Path | None:
        """Find the measurements parquet for a run id, or a start of it that only one run has.

        Returns ``None`` when the runs row has no measurements
        parquet (measurement-less run — only setup / action /
        skipped steps) or when the file is missing from disk.
        """
        rows = self._flight_query(f"""
            SELECT file_path FROM runs
            WHERE {in_run(run_id, self._flight_query)}
            LIMIT 1
        """)

        if not rows or rows[0].get("file_path") is None:
            return None
        p = Path(rows[0]["file_path"])
        return p if p.exists() else None

    def get_instruments(self, run_id: str) -> list[dict[str, Any]]:
        """The instruments a run recorded (the run id, or a start only it has), one row each."""
        return self._flight_query(f"""
            SELECT * FROM instruments
            WHERE {in_run(run_id, self._flight_query)}
            ORDER BY role
        """)

    def get_run(self, run_id: str) -> RunSummary | None:
        """Get a run summary by id, or a start of it that only one run has, runs-table-first.

        The runs TABLE (or, for a not-yet-materialized run, the
        in-flight overlay row — see ``runs`` view) carries every
        run-level field needed to render the summary card, including
        ``site_index`` / ``site_name`` (denormalized onto every row at
        ingest, per ``_RUNS_PERSISTED_COLUMNS``).
        """
        rows = self._flight_query(f"""
            SELECT * FROM runs
            WHERE {in_run(run_id, self._flight_query)}
            LIMIT 1
        """)
        if not rows:
            return None
        r = rows[0]
        run_id_val = r.get("run_id")
        if not run_id_val:
            return None

        summary = RunSummary(
            run_id=run_id_val,
            session_id=r.get("session_id"),
            site_index=r.get("site_index"),
            site_name=r.get("site_name"),
            started_at=r.get("started_at"),
            ended_at=r.get("ended_at"),
            uut_serial_number=r.get("uut_serial_number"),
            uut_part_number=r.get("uut_part_number"),
            part_definition=r.get("part_definition"),
            station_definition=r.get("station_definition"),
            station_name=r.get("station_name"),
            station_hostname=r.get("station_hostname"),
            fixture_definition=r.get("fixture_definition"),
            test_phase=r.get("test_phase"),
            run_rehearsal=r.get("run_rehearsal"),
            project_name=r.get("project_name"),
            operator_id=r.get("operator_id"),
            outcome=r.get("outcome"),
            total_measurements=r.get("num_measurements", 0) or 0,
            file_path=r.get("file_path"),
        )

        return summary

    def get_measurements(self, run_id: str) -> list[dict[str, Any]]:
        """Get all measurements for a specific test run.

        Goes through the service's ``measurements`` view (a parquet glob
        with ``union_by_name=true``) instead of reading the parquet file
        directly — DuckDB does the multi-file scan in C++ with predicate
        pushdown on ``run_id`` and avoids client-side parquet decoding.

        Per-row ``inputs``/``outputs`` are derived at query time from the
        ``inputs``/``outputs`` tables (projection-normalization, 0.3.1) —
        LEFT JOINed and aggregated into a map of name to saved entry per (role, vector
        coordinate), same key the service's EAV joins have always used
        (``run_id, step_index, step_path, vector_index, vector_outer_index,
        vector_retry`` — no ``step_retry``: this is the measurement's own
        FK, matching historical behavior exactly). ``None`` when a run has no
        materialized rows for that (role, coordinate) — decodes to ``{}``.

        A running run has no materialized rows yet: its maps are on the live
        step and vector rows (``overlay.inflight_steps``), at the same coordinate.
        """
        this_run = in_run(run_id, self._flight_query)
        io_join = """
            LEFT JOIN ({io_select}) AS {alias} ON {alias}.run_id = m.run_id
                AND {alias}.step_index = m.step_index
                AND {alias}.step_path IS NOT DISTINCT FROM m.step_path
                AND {alias}.step_retry IS NOT DISTINCT FROM m.step_retry
                AND {alias}.vector_index IS NOT DISTINCT FROM m.vector_index
                AND {alias}.vector_outer_index IS NOT DISTINCT FROM m.vector_outer_index
                AND {alias}.vector_retry IS NOT DISTINCT FROM m.vector_retry
        """
        keys = (
            "run_id, step_index, step_path, step_retry, vector_index, "
            "vector_outer_index, vector_retry"
        )

        def io_select(table: str, map_col: str) -> str:
            return io_map_select(table, keys, map_col, this_run)

        live_io = f"SELECT {keys}, inputs_map, outputs_map FROM overlay.inflight_steps"
        try:
            rows = self._flight_query(f"""
                SELECT m.*,
                    COALESCE(inputs_agg.inputs_map, live.inputs_map) AS inputs_map,
                    COALESCE(outputs_agg.outputs_map, live.outputs_map) AS outputs_map
                FROM measurements m
                {io_join.format(alias="inputs_agg", io_select=io_select("inputs", "inputs_map"))}
                {io_join.format(alias="outputs_agg", io_select=io_select("outputs", "outputs_map"))}
                {io_join.format(alias="live", io_select=f"{live_io} WHERE {this_run}")}
                WHERE m.{this_run}
                ORDER BY m.step_index, m.measured_at, m.measurement_name
            """)
        except IndexNotReadyError:
            raise  # no rows would read as a run without measurements
        except Exception as exc:
            logger.debug("Failed to query measurements for %s: %s", run_id, exc)
            return []

        for row in rows:
            # pop removes the raw maps from the dict before returning it
            row["inputs"], row["outputs"] = _decode_io_maps(
                row.pop("inputs_map", None), row.pop("outputs_map", None)
            )
        return rows

    # --- Ref management (for materialize) ---

    def get_steps(self, run_id: str) -> list[dict[str, Any]]:
        """Get steps for a run from the service's ``steps`` view."""
        return self._flight_query(f"""
            SELECT step_index, step_name, step_path, outcome, message,
                   CAST(started_at AT TIME ZONE 'UTC' AS VARCHAR) AS started_at,
                   CAST(ended_at AT TIME ZONE 'UTC' AS VARCHAR) AS ended_at,
                   duration_seconds, measurement_count, step_retry, markers,
                   step_type, step_section, step_target
            FROM steps
            WHERE {in_run(run_id, self._flight_query)}
            ORDER BY step_index, step_retry, vector_index
        """)

    def find_channel_refs(self, session_shorts: set[str]) -> list[dict[str, Any]]:
        """Query measurement_refs WHERE session_short IN (...)."""
        if not session_shorts:
            return []

        quoted = ", ".join(f"'{_sql_escape(s)}'" for s in session_shorts)
        return self._flight_query(f"""
            SELECT file_path, step_index, measurement_name, col_name,
                   role, row_idx, uri, channel_id, session_short, session_id
            FROM measurement_refs
            WHERE session_short IN ({quoted})
        """)

    def get_measurement(
        self,
        file_path: str | Path,
        measurement_name: str,
        *,
        step_index: int | None = None,
    ) -> list[dict[str, Any]]:
        """Get rows for a specific measurement name, with predicate pushdown.

        Uses pyarrow row-group filters so only matching row groups are read.
        Raises DataUnavailable if the file is missing or marked non-ok in the index.
        Returns [] if the parquet file exists but lacks a measurement_name column
        (e.g. a file written by an older schema version).
        """
        pq_file = Path(file_path)
        if not pq_file.exists():
            status_rows = self._flight_query(
                f"SELECT status FROM _ingested WHERE path = '{_sql_escape(str(pq_file))}'"
            )
            status = status_rows[0]["status"] if status_rows else "missing"
            raise DataUnavailable(str(pq_file), status=status)

        filters: list[tuple] = [("measurement_name", "=", measurement_name)]
        if step_index is not None:
            filters.append(("step_index", "=", step_index))

        try:
            table = pq.read_table(pq_file, filters=filters)
            return upgrade_run_table(table).to_pylist()
        except Exception as exc:
            logger.debug(
                "Failed to read measurement %r from %s: %s", measurement_name, pq_file, exc
            )
            return []

    @staticmethod
    def ref_dir_for(file_path: Path) -> Path:
        """Return _ref/ sidecar dir path for a parquet file."""
        return file_path.parent / (file_path.stem + "_ref")

    def notify_new_run(self, parquet_path: Path, *, single_attempt: bool = False) -> None:
        """Notify the service of a new unified per-run parquet via do_put.

        ``single_attempt`` gives a briefly unreadable file one try and an answer at once,
        instead of the service's retries over about a minute; used to try a refused run again.
        """
        try:
            _put_run_file(
                self._flight.get_client(),
                parquet_path,
                call_options(),
                single_attempt=single_attempt,
            )
        except Exception:
            logger.debug("Failed to notify runs service of new run %s", parquet_path, exc_info=True)
            self._flight.reset()

    def close(self) -> None:
        """Close Flight client and release service ref."""
        try:
            self._flight.close()
        except Exception as exc:
            warn(f"FlightQueryClient close failed: {exc}", stacklevel=2)
        try:
            runs_duckdb_manager.release(self._runs_dir)
        except Exception as exc:
            warn(f"runs_duckdb_manager.release failed: {exc}", stacklevel=2)

    def __enter__(self) -> RunStore:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


# How long ``finish()`` waits for a running runs service to index its file.
_ANNOUNCE_TIMEOUT_S = 2.0


def _run_file_path(path: Path) -> str:
    """The one form a run file's path is sent in: what the runs daemon's scan of the data folder
    lists, so the same file is never indexed under two names. The data folder is made absolute
    and free of links; the date folder and file name stay as they are.

    The ledger key of a run that has no file (``unsaved:<run id>``) is sent as it is."""
    if str(path).startswith(UNSAVED_PREFIX):
        return str(path)
    return str(path.parent.parent.resolve() / path.parent.name / path.name)


def _put_run_file(
    client: flight.FlightClient,
    parquet_path: Path,
    options: flight.FlightCallOptions,
    *,
    single_attempt: bool = False,
) -> None:
    """Send one run file's path to the runs daemon and wait until it has indexed it."""
    descriptor = flight.FlightDescriptor.for_command(b"runs\0runs")
    table = pa.table(
        {"file_path": [_run_file_path(parquet_path)], "single_attempt": [single_attempt]}
    )
    batches = table.to_batches()
    writer, reader = client.do_put(descriptor, table.schema, options=options)
    for batch in batches:
        writer.write_batch(batch)
    # Drain ACKs — each ACK confirms the server committed one batch,
    # so by the time the last ACK arrives the daemon has fully ingested
    # the file into all index tables including measurements_materialized.
    for _ in batches:
        reader.read()
    writer.close()


def announce_run_file(data_dir: Path, parquet_path: Path) -> None:
    """Index a run file written without events, if a runs daemon is already up.

    A daemon that starts later reads the file itself, so none is started for it, and one that
    does not answer is left as it is, after a short wait. The run is saved by now, so a failure
    here is a warning.
    """
    location = runs_duckdb_manager.running_location(runs_folder(data_dir))
    if location is None:
        return
    try:
        with flight.connect(location) as client:
            _put_run_file(client, parquet_path, call_options(_ANNOUNCE_TIMEOUT_S))
    except Exception as exc:
        warn(
            f"The run is saved at {parquet_path}, but the running runs service was not told "
            f"of it ({exc}); it lists the run after it restarts.",
            stacklevel=2,
        )
