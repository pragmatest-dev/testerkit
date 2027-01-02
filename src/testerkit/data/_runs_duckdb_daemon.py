"""DuckDB run index daemon.

Spawned as a detached process by ``RunsDuckDBManager.acquire()``.
Maintains a persistent DuckDB index rebuilt incrementally from parquet files.
Clients push new runs via ``do_put`` and query via ``do_get``.

Startup is O(new files since last run): the daemon opens its content-addressed
``_index.<fp>.duckdb`` (see "Derived-index versioning" below), signals ready
immediately, then ingests only files not yet recorded in the ``_ingested``
table via a background thread.

Architectural rule: every storage shape that callers can query is a
**precomputed TABLE**, not a view. Views over ``read_parquet(glob)``
pay per-file footer overhead on every query (~80μs/file) — at 1k
files that's a 80ms floor; at 100k files, 8s. Tables read DuckDB's
columnar storage at constant cost regardless of file count.

API consumers can issue any aggregation or filter combination, so
we can't rely on caller discipline. Tables are the only safe answer.

Naming rule: every table materialized from the run parquet is named
``X_materialized``; its public read surface is a same-cost VIEW named
``X`` (the suffix stripped) over that table — never a view over
``read_parquet(glob)`` (the slow shape above), just a passthrough or a
join over already-materialized tables. Readers (Query API, RunStore, UI,
MCP, tests) read the ``X`` view, never ``X_materialized`` directly; only
ingest (this module) writes to ``X_materialized``. Exceptions: ``_ingested``
(the ingest ledger — file metadata, not run content) and the
``overlay.inflight_*`` tables (live, derived from events, never parquet)
are unrenamed.

Usage: python -m testerkit.data._runs_duckdb_daemon <runs_dir>
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
import json
import logging
import os
import queue
import socket
import sys
import threading
import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Any, NamedTuple, Protocol
from uuid import UUID

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import ValidationError

from testerkit.config_errors import warn
from testerkit.data import _index_epoch
from testerkit.data._accumulator_pool import (
    _EVENT_CLASSES,
    EMPTY_INFLIGHT_MEASUREMENTS,
    EMPTY_INFLIGHT_RUNS,
    EMPTY_INFLIGHT_STEPS,
    INFLIGHT_MEASUREMENTS_SCHEMA,
    INFLIGHT_RUNS_SCHEMA,
    INFLIGHT_STEPS_SCHEMA,
    AccumulatorPool,
    OpenRun,
    OverlayDelta,
    typed_from_dict,
)
from testerkit.data._daemon_lifecycle import _check_pid_liveness, _installed_version
from testerkit.data._duckdb_flight_server import (
    DuckDBFlightServer,
    shutdown_flight_server_in_daemon,
    start_flight_server_in_daemon,
)
from testerkit.data._event_json import read_event_json
from testerkit.data._events_prune import event_file_order
from testerkit.data._ipc_writer import read_ipc_batches
from testerkit.data._run_refusals import (
    DISK_IS_FULL,
    IN_MOMENT_GAPS,
    REAL_END_NOT_SAVED,
    UNSAVED_PREFIX,
    FailureKind,
    RefusalReason,
    RetryEntry,
    RetryQueue,
    RunFileFailure,
    RunIdentity,
    classify_failure,
    disk_is_full,
    identity_from_file_name,
    is_cloud_placeholder,
    next_auto_retry,
    read_file_identity,
)
from testerkit.data._runs_prune import RUNS_PRUNE_ACTION, RUNS_SCAN_ACTION, stale_run_paths
from testerkit.data._schema_keys import (
    STEPS_KEY,
    VECTORS_KEY,
    primary_key_ddl_columns,
)
from testerkit.data._sql_helpers import IO_VALUE_TYPE
from testerkit.data._sql_helpers import sql_escape as _sql_escape
from testerkit.data.backends._event_accumulator import EventAccumulator
from testerkit.data.backends._row_helpers import typed_value
from testerkit.data.backends.parquet import materialize_run_to_parquet, run_file_path
from testerkit.data.data_dir import events_folder
from testerkit.data.duckdb_manager import DuckDBDaemonManager
from testerkit.data.events import (
    KEEPS_RUN_OPEN,
    SAVE_RETRIED,
    UNSAVED,
    RunEnded,
    RunMaterialized,
    RunStarted,
)
from testerkit.data.index_wait import (
    INDEX_STATUS_ACTION,
    SCREEN,
    IndexBuild,
    build_until_done,
    set_default_policy,
)
from testerkit.data.measurement_projection import (
    IO_TABLE_COLUMNS as _IO_PERSISTED_COLUMNS,
)
from testerkit.data.measurement_projection import (
    _occurrence_index_expr,
    io_table_select,
)
from testerkit.data.models import Outcome, saved_run_outcome
from testerkit.data.read_models import (
    carrier_input_set_text_expr,
    input_set_code_expr,
    input_sets_catalog_over,
    local_measurement_rows_select,
    local_vector_attempts_select,
    measurements_day_summary_select,
    measurements_run_summary_over,
    pad_additive_columns,
)
from testerkit.data.retention import request_full_forward_check
from testerkit.data.run_ids import short_run_id
from testerkit.data.run_projection import runs_projection_with_config_select
from testerkit.data.runs_duckdb_manager import RunsDuckDBManager
from testerkit.data.schema_dispatch import (
    _ADAPTERS,
    SchemaVersionRefused,
    dispatch,
    report_schema_refusal,
    stamp_from_arrow_metadata,
)
from testerkit.data.schema_versions import (
    CURRENT_SCHEMA_VERSION,
    KNOWN_SCHEMA_VERSIONS,
    SchemaStore,
)
from testerkit.data.schemas import _SCHEMA_DICT, ADDITIVE_RUN_COLUMNS
from testerkit.models.data_options import resolve_orphan_timeout
from testerkit.models.enums import Comparator

# Columns whose semantic type is a closed enum (Pydantic StrEnum), not
# a free string. DuckDB ENUM types validate at insert and store as
# int8 — keeps types end-to-end with the data models.

logger = logging.getLogger(__name__)


class _EventSequenceMonitor:
    """Per-writer emit-sequence contiguity check on ingested event rows.

    Each EventLog writer stamps a per-instance ``writer_key`` and a
    monotonic ``event_offset`` on every row it appends. The runs daemon
    consumes those rows; a hole in a writer's offset stream means records
    were truncated or lost in transit. This detect-and-flags: it logs and
    counts gaps, never drops/blocks/crashes. Rows lacking the columns (the
    in-process live emit path, which carries neither) are ignored.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._last: dict[str, int] = {}  # writer_key → last-seen event_offset
        self.gap_count = 0
        self.out_of_order_count = 0

    def check(self, evt: dict[str, Any]) -> None:
        writer_key = evt.get("writer_key")
        offset = evt.get("event_offset")
        if writer_key is None or offset is None:
            return
        offset = int(offset)
        with self._lock:
            last = self._last.get(writer_key)
            if last is None or offset == last + 1:
                self._last[writer_key] = offset
                return
            if offset <= last:
                self.out_of_order_count += 1
                logger.warning(
                    "Event out-of-order for writer %s: offset %d arrived after %d",
                    writer_key,
                    offset,
                    last,
                )
                return
            # offset > last + 1: a hole.
            self.gap_count += 1
            self._last[writer_key] = offset
            logger.warning(
                "Event sequence gap for writer %s: expected offset %d, got %d "
                "(%d record(s) missing)",
                writer_key,
                last + 1,
                offset,
                offset - last - 1,
            )


# ── Schema management ────────────────────────────────────────────────


# ``_index_file_is_the_cause`` is store-agnostic (#64) — moved to
# ``_index_epoch.py``; kept here as a thin re-export because ``_open_index``
# injects it into ``_index_epoch.open_index``.
_index_file_is_the_cause = _index_epoch.index_file_is_the_cause


# ── Derived-index versioning (#47, widened by #53 P1) ───────────────
#
# See docs/_internal/explorations/derived-index-versioning.md §3/§10/§11.
# The derived index is versioned by content-addressing the FILENAME, not by
# comparing an in-file stamp on open:
#
#   * the FILENAME (``_index.<fp>.duckdb``) is the coexistence gate — ``fp``
#     is a single widened fingerprint = sha256(projection DDL + the
#     registered adapter-registry keys + the schema whitelist) for
#     ``SchemaStore.RUNS``. A daemon computes its own fingerprint and opens
#     ONLY the file named after it; every other ``_index.*.duckdb`` in the
#     dir is left untouched (another version's file, or none yet).
#   * the in-file ``_index_meta`` is PROVENANCE + a build-complete marker,
#     not a shape gate — because the filename already encodes the exact
#     read-path this code produces, a file at this path can only ever be
#     shaped like this code's projection. What's left to guard is a crash
#     mid-build (a correctly-named but incomplete file): the build-complete
#     marker (``built_at``, written last) is absent → discard + rebuild.
#   * the CORRUPT-FILE self-heal (Path 1 below, gated by
#     ``_index_file_is_the_cause``) is unchanged — a DuckDB storage-format
#     problem is orthogonal to fingerprinting.


# Bump when ingest changes how index VALUES are computed in a way the hashed SQL
# templates cannot show (Python-side derivation, a dependency's behaviour, a
# value-preserving-looking rewrite that is not). The golden-corpus test
# (tests/test_data/test_derivation_golden.py) tells you when it is needed.
DERIVATION_VERSION = 1

# Stand-in "file" the ingest SQL templates are rendered against when fingerprinted:
# no parquet is read and no path reaches the hash.
_TEMPLATE_PATH = "<ingest-template>"


def _shape_ddl_prefixes() -> tuple[str, ...]:
    return ("CREATE TABLE", "CREATE OR REPLACE VIEW", "ALTER TABLE", "CREATE INDEX", "CREATE TYPE")


def _ingest_sql_templates() -> list[str]:
    """Every ingest ``INSERT`` that computes index values, rendered against a stand-in
    file by running the real ingest functions on a recording connection (so the hash
    cannot drift from what ingest runs). Whitespace-normalized; file paths and bound
    parameters never appear."""
    recorded: list[str] = []

    class _Sink:
        def execute(self, sql: str, *args: Any, **kwargs: Any) -> None:
            recorded.append(sql)

    sink: Any = _Sink()
    paths = [_TEMPLATE_PATH]
    _bulk_insert_runs(sink, paths)
    _bulk_insert_steps(sink, paths)
    _bulk_insert_measurements(sink, paths)
    _bulk_insert_measurement_rows(sink, _TEMPLATE_PATH)
    _bulk_insert_instrument_rows(sink, _TEMPLATE_PATH)
    _index_io_and_refs(sink, _TEMPLATE_PATH)
    _batch_index_io_and_refs(sink, paths)
    _batch_insert_measurement_rows(sink, paths)
    _batch_insert_instrument_rows(sink, paths)
    normalized = (" ".join(sql.split()) for sql in recorded)
    return [sql for sql in normalized if sql.upper().startswith("INSERT")]


def _projection_fingerprint() -> str:
    """Deterministic content-address of the daemon's full read-path.

    Single-sourced from the SAME strings :func:`_ensure_schema` +
    :func:`_create_views` run — a recording proxy captures every ``execute()``
    SQL as those functions build the schema on a throwaway ``:memory:`` DB, so
    the DDL half of the hash CANNOT drift from the real schema. Only
    shape-defining DDL (``CREATE TABLE`` / ``CREATE OR REPLACE VIEW`` /
    ``ALTER TABLE`` / ``CREATE INDEX`` / ``CREATE TYPE``) is hashed,
    whitespace-normalized so indentation is irrelevant; nothing volatile
    (timestamps, paths) appears in that DDL.

    Widened (#53 P1) beyond DDL to a true read-path content-address: folds in
    the registered adapter-registry keys and the schema whitelist for
    ``SchemaStore.RUNS`` (both sorted, so the hash is order-independent and
    reproducible). Widened again (decision 166) with the whitespace-normalized
    ingest ``INSERT`` templates that compute index values
    (:func:`_ingest_sql_templates`; no paths or parameters) and
    :data:`DERIVATION_VERSION`, so a change to HOW a value is computed forks the
    index too. This makes the fingerprint — and the index filename it
    names (:func:`_index_file_name`) — fork on any read-*semantics* change,
    not just a DDL change: registering a new adapter (which also adds its
    version to the whitelist, see ``register_adapter``) changes the
    fingerprint even when the projection DDL is untouched.

    Residual edge (accepted pre-1.0): an adapter *code* change that does NOT
    change its registered ``source_version`` key (e.g. a bugfix to an
    existing adapter's transform) is invisible to this hash — the DDL,
    adapter keys, and whitelist are all unchanged, so the fingerprint (and
    the file it names) do not fork. Bump :data:`DERIVATION_VERSION` for it.

    ``_create_inflight_tables`` runs on the raw connection (its DROP/ATTACH and
    Arrow-API table creation are NOT projection shape and NOT recorded) purely
    so ``_create_views`` can resolve its ``overlay.*`` references and execute.
    """
    recorded: list[str] = []

    class _Recorder:
        def __init__(self, real: duckdb.DuckDBPyConnection) -> None:
            self._real = real

        def execute(self, sql: str, *args: Any, **kwargs: Any) -> Any:
            recorded.append(sql)
            return self._real.execute(sql, *args, **kwargs)

        def __getattr__(self, name: str) -> Any:
            return getattr(self._real, name)

    scratch = duckdb.connect(":memory:")
    try:
        _ensure_schema(_Recorder(scratch))  # type: ignore[arg-type]
        _create_inflight_tables(scratch)  # raw: attach overlay + inflight tables (not recorded)
        _create_views(_Recorder(scratch))  # type: ignore[arg-type]
    finally:
        scratch.close()

    prefixes = _shape_ddl_prefixes()
    ddl = [norm for sql in recorded if (norm := " ".join(sql.split())).upper().startswith(prefixes)]
    payload = "\n".join(["--ddl--", *ddl, *_derivation_payload()])
    return hashlib.sha256(payload.encode()).hexdigest()


def _derivation_payload() -> list[str]:
    """The lines that decide the VALUES the runs index stores: adapter keys,
    schema whitelist, ingest ``INSERT`` templates and :data:`DERIVATION_VERSION`.

    Shared by :func:`_projection_fingerprint` (which adds the table and view
    shape) and :func:`_derivation_fingerprint` (which does not), so the two
    cannot drift.
    """
    return [
        "--adapters--",
        *sorted(_ADAPTERS[SchemaStore.RUNS]),
        "--whitelist--",
        *sorted(KNOWN_SCHEMA_VERSIONS[SchemaStore.RUNS]),
        "--ingest-sql--",
        *_ingest_sql_templates(),
        f"--derivation-version--{DERIVATION_VERSION}",
    ]


def _derivation_fingerprint() -> str:
    """Hash of what decides the values stored in the runs index, without its
    table or view shape. Recorded in ``_index_meta`` so a later release can tell
    whether an old index holds the values a new build would compute."""
    return hashlib.sha256("\n".join(_derivation_payload()).encode()).hexdigest()


# ``_index_file_name`` is store-agnostic (#64) — moved to ``_index_epoch.py``;
# kept importable here under its original name as a thin re-export.
_index_file_name = _index_epoch.index_file_name


def _current_provenance() -> tuple[str, str, str]:
    """The ``(testerkit_version, schema_version, projection_fingerprint)`` a
    fresh build of this code would stamp."""
    return (
        _installed_version(),
        CURRENT_SCHEMA_VERSION[SchemaStore.RUNS],
        _projection_fingerprint(),
    )


def _stamp_index_meta(conn: duckdb.DuckDBPyConnection) -> None:
    """Write this build's provenance into ``_index_meta`` and mark it complete.

    Thin runs-specific wrapper (#64) around the store-agnostic
    :func:`testerkit.data._index_epoch.stamp_index_meta` — supplies the runs
    daemon's own ``(testerkit_version, schema_version, fingerprint)`` triple via
    :func:`_current_provenance`. See that shared function's docstring for the
    build-complete-marker-written-last rationale.
    """
    testerkit_version, schema_version, fingerprint = _current_provenance()
    _index_epoch.stamp_index_meta(
        conn,
        testerkit_version=testerkit_version,
        schema_version=schema_version,
        fingerprint=fingerprint,
        extra={"derivation_fingerprint": _derivation_fingerprint()},
    )


# ``_read_index_meta`` is store-agnostic (#64) — moved to ``_index_epoch.py``;
# kept importable here under its original name as a thin re-export.
_read_index_meta = _index_epoch.read_index_meta


def _open_index(index_path: Path) -> tuple[duckdb.DuckDBPyConnection, bool]:
    """Open the content-addressed derived index at *index_path* (named
    ``_index.<fp>.duckdb`` by the caller, see :func:`_index_file_name`) and
    ensure its schema is current.

    Thin runs-specific wrapper (#64) around the store-agnostic
    :func:`testerkit.data._index_epoch.open_index`, injecting this store's own
    :func:`_ensure_schema`, :func:`_stamp_index_meta`, and
    :func:`_index_file_is_the_cause`. See the shared function's docstring for
    the full two-path self-heal rationale (unreadable file vs. build-incomplete).
    """
    return _index_epoch.open_index(
        index_path,
        ensure_schema=_ensure_schema,
        stamp_meta=_stamp_index_meta,
        index_file_is_the_cause=_index_file_is_the_cause,
    )


# ``_stamp_epochs_ledger`` / ``_read_epochs_ledger`` / ``_remove_epochs_ledger_entries``
# are store-agnostic (#64) — moved to ``_index_epoch.py``; kept importable here
# under their original names as thin re-exports.
_stamp_epochs_ledger = _index_epoch.stamp_epochs_ledger
_read_epochs_ledger = _index_epoch.read_epochs_ledger
_remove_epochs_ledger_entries = _index_epoch.remove_epochs_ledger_entries


def _ensure_schema(conn: duckdb.DuckDBPyConnection) -> None:
    """Idempotently align the on-disk schema with the code.

    Storage layering:

    - ``runs_materialized`` / ``steps_materialized`` / ``vectors_materialized``
      / ``measurements_materialized`` / ``instruments_materialized`` /
      ``inputs_materialized`` / ``outputs_materialized`` /
      ``measurement_stats_materialized`` / ``measurement_io_schema_materialized``
      / ``measurement_refs_materialized`` — TABLES populated by parquet ingest
      (the ``X_materialized`` naming rule, see module docstring), each
      carrying only its own grain's columns + the ``run_id`` FK (star
      schema, 0.3.1 — run identity lives once, in ``runs_materialized``).
      ``runs`` / ``steps`` / ``vectors`` / ``measurements`` / ``instruments``
      / ``inputs`` / ``outputs`` / ``measurement_stats`` /
      ``measurement_io_schema`` / ``measurement_refs`` are VIEWS (created in
      :func:`_create_views`) named after their ``_materialized`` table with
      the suffix stripped. The five grain-explicit surfaces JOIN
      ``runs_materialized`` back in for identity and splice in the
      in-memory ``AccumulatorPool`` snapshot; the ``inputs``/``outputs``/
      ``measurement_stats``/``measurement_io_schema``/``measurement_refs``
      views are plain passthroughs (no in-flight overlay for these today).
    - ``inputs_materialized`` / ``outputs_materialized`` — long/EAV
      projections of the nested IO lists, one honestly-named table per role.
      Aggregates for the hot path live in ``measurement_stats_materialized``.
    - ``measurement_stats_materialized`` — TABLE of per-(file, step,
      measurement) aggregates for cardinality / pareto / Cpk queries.
    - ``measurement_io_schema_materialized``, ``measurement_refs_materialized``
      — secondary per-file indexes.
    - ``_ingested`` — TABLE ledger of files seen, for incremental
      sweep. Persistent across launches. Exempt from the ``_materialized``
      rule (file metadata, not run content — see module docstring).

    Idempotent strategy:
    * ``CREATE TABLE IF NOT EXISTS`` for every table — fresh DBs
      get the full current schema; existing DBs are untouched.
    * ``ALTER TABLE ... ADD COLUMN IF NOT EXISTS`` for every
      column — fresh DBs no-op (column already created), existing
      DBs gain the missing column with NULL for old rows.
    * Same for indexes: ``CREATE INDEX IF NOT EXISTS``.

    Adding a new column = add it to the DDL below. This idempotent path keeps
    a *given* index file self-migrating (no special migration code) across
    additive DDL changes made before that file's fingerprint was computed
    from it — e.g. re-running an already-current daemon after an in-place
    code edit. It does NOT retrofit an already-built file after a real
    release: a new column changes ``_projection_fingerprint()``, so the next
    daemon opens a new, distinct ``_index.<fp>.duckdb`` and rebuilds from
    parquet rather than ``ALTER``-ing the old file in place (content-address
    isolation, see "Derived-index versioning" above; cheap copy-seed birth
    instead of a full rescan is P2, not yet built).
    """
    # ENUM types — DuckDB has no CREATE TYPE IF NOT EXISTS. Try
    # to create; treat the "already exists" CatalogException as a
    # no-op. If the enum's value list ever changes, that needs a
    # dedicated migration (drop columns using the type, drop type,
    # recreate, re-add columns) — out of scope for the additive
    # changes this idempotent path supports.
    for type_name, members in (
        ("outcome_kind", Outcome),
        ("comparator_kind", Comparator),
    ):
        values = ", ".join(f"'{m.value}'" for m in members)
        try:
            conn.execute(f"CREATE TYPE {type_name} AS ENUM ({values})")
        except duckdb.CatalogException as exc:
            if "already exists" not in str(exc).lower():
                raise

    # ── runs_materialized ──────────────────────────────────────────────
    # Single-column inline PK — matches `_schema_keys.RUNS_KEY` (`("run_id",)`)
    # exactly; not worth the indirection of deriving a one-column clause, but
    # `test_schema_keys.py` asserts the two never drift apart.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS runs_materialized (
            run_id VARCHAR PRIMARY KEY,
            file_path VARCHAR,
            session_id VARCHAR,
            site_index BIGINT,
            site_name VARCHAR,
            uut_serial_number VARCHAR,
            uut_part_number VARCHAR,
            uut_revision VARCHAR,
            uut_lot_number VARCHAR,
            station_definition VARCHAR,
            station_name VARCHAR,
            station_hostname VARCHAR,
            fixture_definition VARCHAR,
            outcome outcome_kind,
            started_at TIMESTAMPTZ,
            ended_at TIMESTAMPTZ,
            num_measurements INTEGER,
            num_steps INTEGER,
            test_phase VARCHAR,
            part_definition VARCHAR,
            operator_id VARCHAR,
            project_name VARCHAR
        )
    """)
    for col, sql_type in _RUNS_PERSISTED_COLUMNS:
        conn.execute(f"ALTER TABLE runs_materialized ADD COLUMN IF NOT EXISTS {col} {sql_type}")

    # ── steps_materialized (LOGICAL steps only) ────────────────────────
    # Star schema: step's OWN columns + the run_id FK only. NO run identity
    # (session_id / site_index / site_name / uut_serial_number / station_definition) —
    # that lives once in runs_materialized; the ``steps`` VIEW (see
    # _create_views) reconstructs it via JOIN. Same for the step's
    # inputs/outputs — no ``dynamic_attrs`` column; the view derives
    # ``inputs_map``/``outputs_map`` from the ``inputs``/``outputs`` tables.
    # Full snowflake (0.3.1 phase 6): the swept vectors ('vector'
    # rows) SPLIT OUT into ``vectors_materialized`` — this table now holds ONE
    # row per LOGICAL step (record_type='step', vector_index always NULL at
    # rest), never a vector. PK includes ``vector_outer_index`` because a
    # method step run under different outer class-sweep iterations is a
    # distinct execution (its own inputs/outcome) — the contract's stated
    # 3-col steps PK omits it; see progress log.
    # vector_outer_index_key = COALESCE(vector_outer_index, -1): PK cannot be
    # NULL, -1 is the top-level (no enclosing outer sweep) sentinel. The PK
    # clause itself is DERIVED from `_schema_keys.STEPS_KEY` (not hand-typed)
    # so this DDL and the canonical grain the cloud's MERGE backends import
    # cannot drift apart.
    steps_pk = ", ".join(primary_key_ddl_columns(STEPS_KEY))
    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS steps_materialized (
            run_id VARCHAR NOT NULL,
            step_path VARCHAR NOT NULL,
            step_target VARCHAR,
            step_target_key VARCHAR NOT NULL DEFAULT '',
            step_retry BIGINT NOT NULL DEFAULT 0,
            vector_outer_index BIGINT,
            vector_outer_index_key BIGINT NOT NULL DEFAULT -1,
            step_index INTEGER,
            file_path VARCHAR,
            step_name VARCHAR,
            outcome outcome_kind,
            started_at TIMESTAMPTZ,
            ended_at TIMESTAMPTZ,
            duration_seconds DOUBLE,
            measurement_count INTEGER,
            markers VARCHAR,
            PRIMARY KEY ({steps_pk})
        )
    """)
    for col, sql_type in _STEPS_PERSISTED_COLUMNS:
        conn.execute(f"ALTER TABLE steps_materialized ADD COLUMN IF NOT EXISTS {col} {sql_type}")

    # ── vectors_materialized (swept vectors only) ─────────────
    # Full snowflake (0.3.1 phase 6): SPLIT OUT of the old dual-grain
    # steps table. One row per vector ('vector' at rest — a sweep
    # variant / in-body loop iteration). PK = the enclosing step's key +
    # (vector_index, vector_retry), both always concrete on a vector. NO
    # step-grain data (step_name / step_index) — the ``vectors`` VIEW
    # joins ``steps_materialized`` for those; NO run identity — joined from
    # ``runs`` in the view.
    # PK clause DERIVED from `_schema_keys.VECTORS_KEY` (see steps_materialized's
    # identical note above) — `vector_index`/`vector_retry` pass through
    # unchanged (both `NOT NULL` here, so no `_key` sentinel needed); only
    # `vector_outer_index` is genuinely NULL-able and gets one.
    vectors_pk = ", ".join(primary_key_ddl_columns(VECTORS_KEY))
    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS vectors_materialized (
            run_id VARCHAR NOT NULL,
            step_path VARCHAR NOT NULL,
            step_target VARCHAR,
            step_target_key VARCHAR NOT NULL DEFAULT '',
            step_retry BIGINT NOT NULL DEFAULT 0,
            vector_outer_index BIGINT,
            vector_outer_index_key BIGINT NOT NULL DEFAULT -1,
            vector_index BIGINT NOT NULL,
            vector_retry BIGINT NOT NULL DEFAULT 0,
            file_path VARCHAR,
            outcome outcome_kind,
            started_at TIMESTAMPTZ,
            ended_at TIMESTAMPTZ,
            duration_seconds DOUBLE,
            measurement_count INTEGER,
            PRIMARY KEY ({vectors_pk})
        )
    """)
    for col, sql_type in _VECTORS_PERSISTED_COLUMNS:
        conn.execute(f"ALTER TABLE vectors_materialized ADD COLUMN IF NOT EXISTS {col} {sql_type}")

    # ── measurement_stats / io_schema / refs (materialized; see module
    # docstring's X_materialized naming rule — public views created in
    # _create_views) ─────────────────────────────────────────────────
    conn.execute("""
        CREATE TABLE IF NOT EXISTS measurement_stats_materialized (
            file_path VARCHAR NOT NULL,
            run_id VARCHAR,
            session_id VARCHAR,
            step_index INTEGER,
            step_name VARCHAR,
            measurement_name VARCHAR NOT NULL,
            measurement_unit VARCHAR,
            limit_low DOUBLE,
            limit_high DOUBLE,
            limit_nominal DOUBLE,
            count INTEGER NOT NULL,
            pass_count INTEGER NOT NULL,
            fail_count INTEGER NOT NULL,
            min_value DOUBLE,
            max_value DOUBLE,
            mean_value DOUBLE
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS measurement_io_schema_materialized (
            file_path VARCHAR NOT NULL,
            step_index INTEGER,
            role VARCHAR NOT NULL,
            name VARCHAR NOT NULL,
            value_type VARCHAR
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS measurement_refs_materialized (
            file_path VARCHAR NOT NULL,
            step_index INTEGER,
            measurement_name VARCHAR,
            col_name VARCHAR NOT NULL,
            role VARCHAR NOT NULL DEFAULT 'output',
            row_idx INTEGER NOT NULL,
            uri VARCHAR NOT NULL,
            channel_id VARCHAR NOT NULL,
            session_short VARCHAR NOT NULL,
            session_id VARCHAR
        )
    """)
    # Schema migrations for measurement_refs_materialized: pre-existing
    # DuckDB files may be missing columns added since. ALTER TABLE … ADD
    # COLUMN IF NOT EXISTS is a no-op when the column already exists.
    conn.execute(
        "ALTER TABLE measurement_refs_materialized ADD COLUMN IF NOT EXISTS session_id VARCHAR"
    )
    conn.execute(
        "ALTER TABLE measurement_refs_materialized "
        "ADD COLUMN IF NOT EXISTS role VARCHAR DEFAULT 'output'"
    )
    # measurement_io_schema_materialized migration: older builds stored
    # ``column_name`` (prefixed, e.g. ``out_v_rail``) + ``category``. New
    # schema stores ``(role, name, value_type)`` directly. Add the new
    # columns; old rows keep NULL values for them (pre-1b data, harmless).
    # TODO(post-0.2.0): DROP COLUMN column_name, category once installs are upgraded.
    for col_def in (
        "role VARCHAR",
        "name VARCHAR",
        "value_type VARCHAR",
    ):
        conn.execute(
            f"ALTER TABLE measurement_io_schema_materialized ADD COLUMN IF NOT EXISTS {col_def}"
        )
    conn.execute("""
        CREATE TABLE IF NOT EXISTS _ingested (
            path VARCHAR PRIMARY KEY,
            mtime DOUBLE NOT NULL,
            size BIGINT NOT NULL,
            row_count BIGINT NOT NULL DEFAULT 0,
            status VARCHAR NOT NULL DEFAULT 'ok',
            error VARCHAR,
            last_attempted_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    # Why a file was refused, as data (never parsed back out of ``error``'s wording):
    # ``older_format`` (with the stamp it carried) or ``damaged_file``. NULL on ``ok`` rows.
    conn.execute("ALTER TABLE _ingested ADD COLUMN IF NOT EXISTS reason VARCHAR")
    conn.execute("ALTER TABLE _ingested ADD COLUMN IF NOT EXISTS refused_version VARCHAR")
    # Who a refused run is, recorded once at refusal so pages read only the record
    # (Y218 162), and the saved backoff for start-time automatic tries (Y218 160):
    # ``attempts`` automatic tries so far, ``next_retry_at`` NULL when not to be retried
    # automatically. ``reason`` is one of RefusalReason (older_format / newer_format /
    # damaged_file / other).
    for col_def in (
        "run_id VARCHAR",
        "started_at TIMESTAMPTZ",
        "uut_serial_number VARCHAR",
        "project_name VARCHAR",
        "station_name VARCHAR",
        "station_definition VARCHAR",
        "station_serial_number VARCHAR",
        "station_hostname VARCHAR",
        "attempts INTEGER DEFAULT 0",
        "next_retry_at TIMESTAMPTZ",
    ):
        conn.execute(f"ALTER TABLE _ingested ADD COLUMN IF NOT EXISTS {col_def}")
    # Entries saved under the codes these had before (Y430).
    for old, new in (
        ("unreadable", RefusalReason.DAMAGED_FILE),
        ("not_stored", RefusalReason.OTHER),
    ):
        conn.execute("UPDATE _ingested SET reason = ? WHERE reason = ?", [str(new), old])
    # The daemon's FLAT measurement-fact projection — built at ingest by
    # UNNESTing the nested ``measurements`` list off each at-rest step/vector
    # row. The at-rest parquet has NO ``record_type='measurement'`` rows (only
    # run/step/vector); the default below stamps the projected fact rows.
    # Full snowflake (0.3.1 phase 7): measurement's OWN fields ONLY, plus its
    # grain key. NO run identity, NO step DATA (step_name/outcome/timing), NO
    # vector_outcome — the ``measurements`` VIEW reconstructs all of those by
    # joining ``runs`` / ``steps`` / ``vectors`` (see _create_views). The
    # coordinate columns (step_index / step_path / step_retry / vector coords)
    # STAY: they ARE the grain key (and the EAV-join key + the index-window
    # sort key). ``ordinal`` = the UNNEST-WITH-ORDINALITY position within the
    # carrier's nested measurements list (the true PK discriminator — a name
    # can repeat on one carrier: two measure("v_rail")). ``index`` = the
    # run-wide, per-name, retry-stable occurrence ordinal, MATERIALIZED once at
    # ingest (a window during the UNNEST) instead of a query-time DENSE_RANK.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS measurements_materialized (
            file_path             VARCHAR NOT NULL,
            run_id                VARCHAR,
            step_index            INTEGER,
            step_path             VARCHAR,
            step_target           VARCHAR,
            step_retry            BIGINT,
            vector_index          BIGINT,
            vector_outer_index    BIGINT,
            vector_retry        BIGINT,
            ordinal               BIGINT,
            index                 BIGINT,
            measurement_name      VARCHAR,
            measurement_value     DOUBLE,
            measurement_outcome   VARCHAR,
            measurement_unit     VARCHAR,
            measured_at TIMESTAMPTZ,
            limit_low             DOUBLE,
            limit_high            DOUBLE,
            limit_nominal         DOUBLE,
            limit_comparator      VARCHAR,
            characteristic        VARCHAR,
            spec_ref              VARCHAR,
            uut_pin               VARCHAR,
            fixture_connection    VARCHAR,
            instrument_role       VARCHAR,
            instrument_channel    VARCHAR,
            input_set             VARCHAR,
            input_set_code        VARCHAR
        )
    """)
    for col, sql_type in _MEASUREMENTS_PERSISTED_COLUMNS:
        conn.execute(
            f"ALTER TABLE measurements_materialized ADD COLUMN IF NOT EXISTS {col} {sql_type}"
        )

    # Long/EAV projection of the nested inputs/outputs IO lists, split into two
    # honestly-named ``_materialized`` tables (the table IS the role — no
    # ``role`` column, no UNION-able ambiguity a bare query could issue; public
    # views ``inputs``/``outputs`` over them are created in _create_views). One
    # row per (vector, name), keyed on the natural vector identity PLUS
    # ``step_path`` (``step_index`` alone resets per parent bucket — see
    # ``_collection_indices.assign_indices`` — so two unswept steps at
    # step_index=0 with NULL vector coords would otherwise collide and
    # cross-join their dynamic values) PLUS ``step_retry`` (needed so the
    # ``steps``/``vectors`` views' query-time inputs_map/outputs_map
    # join — see _create_views — doesn't fan-out across pytest-rerunfailures
    # reruns of the same step; the OLD ingest-time ``dynamic_attrs`` computation
    # scoped by step_retry for free by reading straight off each raw parquet
    # row, a property the new query-time join must preserve explicitly).
    # ``value_type`` is the value-type tag selecting which value_* field holds
    # the value (see _row_helpers). Index only ``name`` — high-cardinality ART
    # indexes (the vector key) don't spill and OOM at scale; hash joins don't
    # use them anyway (benched: bench_index_scale.py). file_path pruning is via
    # zonemaps (file-clustered ingest), not an index.
    io_cols = ", ".join(f"{col} {sql_type}" for col, sql_type in _IO_PERSISTED_COLUMNS)
    conn.execute(f"CREATE TABLE IF NOT EXISTS inputs_materialized ({io_cols})")
    conn.execute(f"CREATE TABLE IF NOT EXISTS outputs_materialized ({io_cols})")

    # ── instruments_materialized ──────────────────────────────────────
    # Grain: one row per instrument per run. UNNESTed from the run row's
    # ``instruments`` LIST<STRUCT> at ingest. Powers the /instruments page
    # via the Query API instead of ad-hoc parquet array scans. Star schema:
    # instrument's OWN struct fields + the run_id FK only — NO run identity
    # (lives once in runs_materialized; the ``instruments`` VIEW joins it
    # back — see _create_views).
    conn.execute("""
        CREATE TABLE IF NOT EXISTS instruments_materialized (
            file_path         VARCHAR NOT NULL,
            run_id            VARCHAR,
            role              VARCHAR,
            definition        VARCHAR,
            driver            VARCHAR,
            resource_name     VARCHAR,
            protocol          VARCHAR,
            manufacturer      VARCHAR,
            model             VARCHAR,
            serial_number     VARCHAR,
            firmware          VARCHAR,
            cal_due           VARCHAR,
            cal_last          VARCHAR,
            cal_certificate   VARCHAR,
            cal_lab           VARCHAR,
            mocked            BOOLEAN,
            identity_source   VARCHAR,
            cal_source        VARCHAR,
            connected         BOOLEAN
        )
    """)
    for col, sql_type in _INSTRUMENTS_PERSISTED_COLUMNS:
        conn.execute(
            f"ALTER TABLE instruments_materialized ADD COLUMN IF NOT EXISTS {col} {sql_type}"
        )

    # ── indexes ─────────────────────────────────────────────────────
    for index_sql in (
        "CREATE INDEX IF NOT EXISTS idx_runs_run_id ON runs_materialized(run_id)",
        "CREATE INDEX IF NOT EXISTS idx_runs_session ON runs_materialized(session_id)",
        "CREATE INDEX IF NOT EXISTS idx_runs_started ON runs_materialized(started_at)",
        "CREATE INDEX IF NOT EXISTS idx_runs_fp ON runs_materialized(file_path)",
        "CREATE INDEX IF NOT EXISTS idx_steps_run ON steps_materialized(run_id)",
        "CREATE INDEX IF NOT EXISTS idx_steps_fp ON steps_materialized(file_path)",
        "CREATE INDEX IF NOT EXISTS idx_vectors_run ON vectors_materialized(run_id)",
        "CREATE INDEX IF NOT EXISTS idx_vectors_fp ON vectors_materialized(file_path)",
        "CREATE INDEX IF NOT EXISTS idx_meas_name "
        "ON measurement_stats_materialized(measurement_name)",
        "CREATE INDEX IF NOT EXISTS idx_meas_run ON measurement_stats_materialized(run_id)",
        "CREATE INDEX IF NOT EXISTS idx_meas_fp ON measurement_stats_materialized(file_path)",
        "CREATE INDEX IF NOT EXISTS idx_mrefs_name "
        "ON measurement_refs_materialized(measurement_name)",
        "CREATE INDEX IF NOT EXISTS idx_mrefs_session "
        "ON measurement_refs_materialized(session_short)",
        "CREATE INDEX IF NOT EXISTS idx_mio_fp ON measurement_io_schema_materialized(file_path)",
        "CREATE INDEX IF NOT EXISTS idx_mp_fp   ON measurements_materialized(file_path)",
        "CREATE INDEX IF NOT EXISTS idx_mp_run  ON measurements_materialized(run_id)",
        "CREATE INDEX IF NOT EXISTS idx_mp_name ON measurements_materialized(measurement_name)",
        "CREATE INDEX IF NOT EXISTS idx_inputs_name ON inputs_materialized(name)",
        "CREATE INDEX IF NOT EXISTS idx_outputs_name ON outputs_materialized(name)",
        "CREATE INDEX IF NOT EXISTS idx_instr_run_id ON instruments_materialized(run_id)",
        "CREATE INDEX IF NOT EXISTS idx_instr_fp ON instruments_materialized(file_path)",
        "CREATE INDEX IF NOT EXISTS idx_instr_id ON instruments_materialized(definition)",
    ):
        conn.execute(index_sql)


# Columns that should exist on ``runs_materialized`` / ``steps_materialized``
# regardless of when the on-disk DB was created. ``CREATE TABLE IF NOT
# EXISTS`` covers the fresh case; ``ALTER TABLE ADD COLUMN IF NOT
# EXISTS`` (driven from these lists) covers the upgrade case where an
# older DB is missing a column added since.
_RUNS_PERSISTED_COLUMNS: tuple[tuple[str, str], ...] = (
    ("run_id", "VARCHAR"),
    ("file_path", "VARCHAR"),
    ("session_id", "VARCHAR"),
    ("site_index", "BIGINT"),
    ("site_name", "VARCHAR"),
    ("uut_serial_number", "VARCHAR"),
    ("uut_part_number", "VARCHAR"),
    ("uut_revision", "VARCHAR"),
    ("uut_lot_number", "VARCHAR"),
    ("uut_identity_source", "VARCHAR"),
    ("station_definition", "VARCHAR"),
    ("station_name", "VARCHAR"),
    ("station_hostname", "VARCHAR"),
    ("station_serial_number", "VARCHAR"),
    ("station_manufacturer", "VARCHAR"),
    ("station_model", "VARCHAR"),
    ("station_utc_offset_minutes", "INTEGER"),
    ("station_timezone", "VARCHAR"),
    ("machine_id", "VARCHAR"),
    ("config_hash", "VARCHAR"),
    ("run_config_uri", "VARCHAR"),
    ("fixture_definition", "VARCHAR"),
    ("fixture_serial_number", "VARCHAR"),
    ("fixture_manufacturer", "VARCHAR"),
    ("fixture_model", "VARCHAR"),
    ("outcome", "outcome_kind"),
    ("started_at", "TIMESTAMPTZ"),
    ("ended_at", "TIMESTAMPTZ"),
    ("num_measurements", "INTEGER"),
    ("num_steps", "INTEGER"),
    ("test_phase", "VARCHAR"),
    ("run_rehearsal", "BOOLEAN"),
    ("sequence_id", "VARCHAR"),
    ("profile_id", "VARCHAR"),
    ("part_definition", "VARCHAR"),
    ("part_name", "VARCHAR"),
    ("part_revision", "VARCHAR"),
    ("station_location", "VARCHAR"),
    ("operator_id", "VARCHAR"),
    ("operator_name", "VARCHAR"),
    ("project_name", "VARCHAR"),
    ("git_commit", "VARCHAR"),
    ("git_branch", "VARCHAR"),
    ("git_remote", "VARCHAR"),
    ("python_version", "VARCHAR"),
    ("testerkit_version", "VARCHAR"),
    ("env_fingerprint", "VARCHAR"),
    ("message", "VARCHAR"),
)
_STEPS_PERSISTED_COLUMNS: tuple[tuple[str, str], ...] = (
    ("run_id", "VARCHAR"),
    ("step_index", "INTEGER"),
    ("file_path", "VARCHAR"),
    ("step_name", "VARCHAR"),
    ("step_path", "VARCHAR"),
    ("outcome", "outcome_kind"),
    ("started_at", "TIMESTAMPTZ"),
    ("ended_at", "TIMESTAMPTZ"),
    ("duration_seconds", "DOUBLE"),
    # 0-based outer (item) retry — pytest-rerunfailures rerun count of this
    # step. Part of the PK so a rerun is a distinct row (the de-fuse), never
    # overwriting the prior attempt.
    ("step_retry", "BIGINT"),
    # vector_outer_index: which enclosing outer (class) sweep iteration this
    # step ran under (part of the PK); vector_index is GONE — logical steps
    # are always NULL there, and swept points moved to vectors_materialized.
    ("vector_outer_index", "BIGINT"),
    ("measurement_count", "INTEGER"),
    ("markers", "VARCHAR"),
    ("step_type", "VARCHAR"),
    ("step_section", "VARCHAR"),
    ("step_target", "VARCHAR"),
    ("message", "VARCHAR"),
)

_VECTORS_PERSISTED_COLUMNS: tuple[tuple[str, str], ...] = (
    ("run_id", "VARCHAR"),
    ("step_path", "VARCHAR"),
    ("step_target", "VARCHAR"),
    ("step_retry", "BIGINT"),
    ("vector_outer_index", "BIGINT"),
    ("vector_index", "BIGINT"),
    ("vector_retry", "BIGINT"),
    ("file_path", "VARCHAR"),
    ("outcome", "outcome_kind"),
    ("started_at", "TIMESTAMPTZ"),
    ("ended_at", "TIMESTAMPTZ"),
    ("duration_seconds", "DOUBLE"),
    ("measurement_count", "INTEGER"),
    ("message", "VARCHAR"),
)

_MEASUREMENTS_PERSISTED_COLUMNS: tuple[tuple[str, str], ...] = (
    ("file_path", "VARCHAR"),
    ("run_id", "VARCHAR"),
    ("step_index", "INTEGER"),
    ("step_path", "VARCHAR"),
    ("step_target", "VARCHAR"),
    ("step_retry", "BIGINT"),
    ("vector_index", "BIGINT"),
    ("vector_outer_index", "BIGINT"),
    ("vector_retry", "BIGINT"),
    ("ordinal", "BIGINT"),
    ("index", "BIGINT"),
    ("measurement_name", "VARCHAR"),
    ("measurement_value", "DOUBLE"),
    ("measurement_outcome", "VARCHAR"),
    ("measurement_unit", "VARCHAR"),
    ("measured_at", "TIMESTAMPTZ"),
    ("limit_low", "DOUBLE"),
    ("limit_high", "DOUBLE"),
    ("limit_nominal", "DOUBLE"),
    ("limit_comparator", "VARCHAR"),
    ("characteristic", "VARCHAR"),
    ("spec_ref", "VARCHAR"),
    ("uut_pin", "VARCHAR"),
    ("fixture_connection", "VARCHAR"),
    ("instrument_role", "VARCHAR"),
    ("instrument_channel", "VARCHAR"),
    # D28: the carrier's canonical input set (text) and its short code, computed once at
    # ingest from the carrier's own nested inputs (``read_models.input_set_text_expr``).
    ("input_set", "VARCHAR"),
    ("input_set_code", "VARCHAR"),
)

_INSTRUMENTS_PERSISTED_COLUMNS: tuple[tuple[str, str], ...] = (
    ("file_path", "VARCHAR"),
    ("run_id", "VARCHAR"),
    ("role", "VARCHAR"),
    ("definition", "VARCHAR"),
    ("driver", "VARCHAR"),
    ("resource_name", "VARCHAR"),
    ("protocol", "VARCHAR"),
    ("manufacturer", "VARCHAR"),
    ("model", "VARCHAR"),
    ("serial_number", "VARCHAR"),
    ("firmware", "VARCHAR"),
    ("cal_due", "VARCHAR"),
    ("cal_last", "VARCHAR"),
    ("cal_certificate", "VARCHAR"),
    ("cal_lab", "VARCHAR"),
    ("mocked", "BOOLEAN"),
    ("identity_source", "VARCHAR"),
    ("cal_source", "VARCHAR"),
    ("connected", "BOOLEAN"),
)

# Canonical column list for ``inputs``/``outputs`` (both tables share this
# DDL — the table IS the role). FK coordinates + the IO entry's own fields
# (``IO_FIELDS`` from _row_helpers, unaliased — splitting the EAV by role
# renames nothing). Exposed for test_ingestion_drift's per-nested-struct-
# table uniform rule. Single-sourced in ``measurement_projection.IO_TABLE_COLUMNS``
# (imported above as ``_IO_PERSISTED_COLUMNS``) — the cloud read models build
# the SAME two tables from the SAME tuple, docs/44 §1.


# ── Ingest helpers ──────────────────────────────────────────────────


def _file_list_sql(paths: list[str]) -> str:
    """Build a DuckDB list literal from file paths."""
    return "[" + ", ".join(f"'{_sql_escape(p)}'" for p in paths) + "]"


# SQL type of each Arrow type an additive run column can have.
_SQL_OF_ARROW: dict[pa.DataType, str] = {
    pa.string(): "VARCHAR",
    pa.int32(): "INTEGER",
    pa.bool_(): "BOOLEAN",
    pa.int64(): "BIGINT",
}


def _runs_parquet_source(
    paths: list[str],
    *,
    filename: bool = False,
    footer_names: dict[str, frozenset[str]] | None = None,
) -> str:
    """The relation every ingest reads the run Parquet files of `paths` through.

    ``union_by_name`` pads a column missing from SOME files, but a batch made only of files
    written before an additive column existed has no such column at all; those are added here
    as typed NULLs (`ADDITIVE_RUN_COLUMNS`), read from the file footers. `filename` adds the
    per-row source path column. `footer_names` holds footers a batch already read, so they are
    not read again."""
    flist = _file_list_sql(paths)
    options = "filename=true, union_by_name=true" if filename else "union_by_name=true"
    present: set[str] = set()
    for path in paths:
        if path == _TEMPLATE_PATH:  # fingerprint rendering reads no file
            continue
        known = footer_names.get(path) if footer_names is not None else None
        present.update(known if known is not None else pq.read_schema(path).names)
    missing = [name for name in ADDITIVE_RUN_COLUMNS if name not in present]
    if not missing:
        return f"read_parquet({flist}, {options})"
    nulls = ", ".join(
        f"CAST(NULL AS {_SQL_OF_ARROW[_SCHEMA_DICT[name]]}) AS {name}" for name in missing
    )
    return f"(SELECT *, {nulls} FROM read_parquet({flist}, {options}))"


def _stage_run_files(
    conn: duckdb.DuckDBPyConnection,
    paths: list[str],
    *,
    stamps: dict[str, str | None],
    footer_names: dict[str, frozenset[str]] | None = None,
) -> None:
    """Read the run files of *paths* once into the temp table ``_stage``, with each row's
    ``filename``. A file of an earlier format (``stamps``) is read and renamed first: SQL
    cannot rename the fields of its nested lists."""
    older = [path for path in paths if stamps.get(path) != CURRENT_SCHEMA_VERSION[SchemaStore.RUNS]]
    current = [path for path in paths if path not in older]
    sources: list[str] = []
    if current:
        sources.append(_runs_parquet_source(current, filename=True, footer_names=footer_names))
    if older:
        tables = []
        for path in older:
            with pq.ParquetFile(path) as parquet_file:
                table = parquet_file.read()
            table = pad_additive_columns(dispatch(SchemaStore.RUNS, stamps.get(path))(table))
            names = pa.array([path] * table.num_rows, pa.string())
            tables.append(table.append_column("filename", names))
        conn.register("_older_runs", pa.concat_tables(tables, promote_options="permissive"))
        sources.append("_older_runs")
    conn.execute("DROP TABLE IF EXISTS _stage")
    conn.execute(
        "CREATE TEMP TABLE _stage AS "
        + " UNION ALL BY NAME ".join(f"SELECT * FROM {source}" for source in sources)
    )
    if older:
        conn.unregister("_older_runs")


def _identity_of(conn: duckdb.DuckDBPyConnection, path_str: str, stat: _Stamp) -> RunIdentity:
    """Who a file being refused is: its own run row, else what the ledger already knows of
    this same file (same time and size), else its name.

    A retry that fails because the file will not open must not replace an identity read from
    the file with the thinner one its name gives.
    """
    from_file = read_file_identity(path_str)
    if from_file is not None:
        return from_file
    row = conn.execute(
        "SELECT run_id, started_at, uut_serial_number, project_name, station_name, "
        "station_definition, station_serial_number, station_hostname "
        "FROM _ingested WHERE path = ? AND mtime = ? AND size = ? AND status = 'quarantined' "
        "AND (run_id IS NOT NULL OR uut_serial_number IS NOT NULL OR started_at IS NOT NULL)",
        [path_str, stat.st_mtime, stat.st_size],
    ).fetchone()
    if row is not None:
        return RunIdentity(
            run_id=row[0],
            started_at=row[1],
            uut_serial_number=row[2],
            project_name=row[3],
            station_name=row[4],
            station_definition=row[5],
            station_serial_number=row[6],
            station_hostname=row[7],
        )
    return identity_from_file_name(path_str)


def _mark_ingested(
    conn: duckdb.DuckDBPyConnection,
    path_str: str,
    stat: _Stamp,
    status: str,
    error: str | None = None,
    *,
    refusal: SchemaVersionRefused | None = None,
    reason: RefusalReason | None = None,
    identity: RunIdentity | None = None,
    attempts: int = 0,
    next_retry_at: datetime | None = None,
) -> None:
    """Record a file's ingest status in _ingested.

    A quarantined file records why (``reason``, one of :class:`RefusalReason`) and which run
    it is (``identity``, read from the file or its name at refusal). An explicit ``reason``
    wins; otherwise a ``refusal`` (the data-format stamp was refused) is ``newer_format`` when
    deferrable and ``older_format`` when not, and any other quarantine is ``damaged_file``.
    ``attempts`` / ``next_retry_at`` are the saved backoff for the automatic start-time retry.
    """
    resolved: str | None = None
    ident = RunIdentity()
    if status == "quarantined":
        if reason is not None:
            resolved = str(reason)
        elif refusal is None:
            resolved = str(RefusalReason.DAMAGED_FILE)
        elif refusal.deferrable:
            resolved = str(RefusalReason.NEWER_FORMAT)
        else:
            resolved = str(RefusalReason.OLDER_FORMAT)
        ident = identity if identity is not None else _identity_of(conn, path_str, stat)
    conn.execute(
        "INSERT INTO _ingested "
        "(path, mtime, size, row_count, status, error, reason, refused_version, last_attempted_at, "
        "run_id, started_at, uut_serial_number, project_name, station_name, "
        "station_definition, station_serial_number, station_hostname, "
        "attempts, next_retry_at) "
        "VALUES (?, ?, ?, 0, ?, ?, ?, ?, now(), ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT (path) DO UPDATE SET "
        "mtime=excluded.mtime, size=excluded.size, row_count=excluded.row_count, "
        "status=excluded.status, error=excluded.error, reason=excluded.reason, "
        "refused_version=excluded.refused_version, last_attempted_at=now(), "
        "run_id=excluded.run_id, started_at=excluded.started_at, "
        "uut_serial_number=excluded.uut_serial_number, project_name=excluded.project_name, "
        "station_name=excluded.station_name, "
        "station_definition=excluded.station_definition, "
        "station_serial_number=excluded.station_serial_number, "
        "station_hostname=excluded.station_hostname, attempts=excluded.attempts, "
        "next_retry_at=excluded.next_retry_at",
        [
            path_str,
            stat.st_mtime,
            stat.st_size,
            status,
            error,
            resolved,
            refusal.version if refusal is not None else None,
            ident.run_id,
            ident.started_at,
            ident.uut_serial_number,
            ident.project_name,
            ident.station_name,
            ident.station_definition,
            ident.station_serial_number,
            ident.station_hostname,
            attempts,
            next_retry_at,
        ],
    )


def _mark_ingested_ok(
    conn: duckdb.DuckDBPyConnection, entries: list[tuple[str, float, int, os.stat_result]]
) -> None:
    """Record many files as ingested ``ok`` in one statement.

    The same row :func:`_mark_ingested` writes for ``status='ok'`` (no error, reason or
    identity, ``attempts`` 0), for a whole batch at once instead of one INSERT per file."""
    if not entries:
        return
    conn.execute(
        "INSERT INTO _ingested "
        "(path, mtime, size, row_count, status, error, reason, refused_version, last_attempted_at, "
        "run_id, started_at, uut_serial_number, project_name, station_name, "
        "station_definition, station_serial_number, station_hostname, "
        "attempts, next_retry_at) "
        "SELECT path, mtime, size, 0, 'ok', NULL, NULL, NULL, now(), "
        "NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, 0, NULL "
        "FROM (SELECT unnest(?::VARCHAR[]) AS path, unnest(?::DOUBLE[]) AS mtime, "
        "unnest(?::BIGINT[]) AS size) "
        "ON CONFLICT (path) DO UPDATE SET "
        "mtime=excluded.mtime, size=excluded.size, row_count=excluded.row_count, "
        "status=excluded.status, error=excluded.error, reason=excluded.reason, "
        "refused_version=excluded.refused_version, last_attempted_at=now(), "
        "run_id=excluded.run_id, started_at=excluded.started_at, "
        "uut_serial_number=excluded.uut_serial_number, project_name=excluded.project_name, "
        "station_name=excluded.station_name, "
        "station_definition=excluded.station_definition, "
        "station_serial_number=excluded.station_serial_number, "
        "station_hostname=excluded.station_hostname, attempts=excluded.attempts, "
        "next_retry_at=excluded.next_retry_at",
        [
            [e[0] for e in entries],
            [e[3].st_mtime for e in entries],
            [e[3].st_size for e in entries],
        ],
    )


# ── IO schema / refs SQL (shared by bulk and per-file paths) ────────
#
# Both source from the nested ``inputs``/``outputs`` IO lists (the at-rest
# EAV form). The catalog stores ``(role, name, value_type)`` pairs —
# the query client reads these directly to build FieldRef-based selectors.
# Distinct from _DYNAMIC_ROLES (same values, different use): _IO_ROLES drives
# io_schema/refs indexing; _DYNAMIC_ROLES drives the EAV unnest.
_IO_ROLES: tuple[tuple[str, str], ...] = (
    ("inputs", "input"),
    ("outputs", "output"),
)


def _index_io_and_refs(
    conn: duckdb.DuckDBPyConnection, fkey: str, *, staged: str | None = None
) -> None:
    """Index measurement_io_schema_materialized and measurement_refs_materialized
    for one file.

    Reads the nested ``inputs``/``outputs`` IO lists. ``io_schema`` records
    ``(role, name, value_type)`` per step_index; ``refs`` extracts
    ``channel://`` URIs from the outputs' ``uri``-value_type values. A failed statement
    raises with its real cause: the caller owns the transaction, and swallowing the error
    here would leave it aborted and hide the cause behind a later statement's error.
    """
    src = staged or _runs_parquet_source([fkey])
    io_parts = [
        f"SELECT DISTINCT step_index, '{role}' AS role, "
        f"u.name AS name, u.value_type AS value_type "
        f"FROM {src}, UNNEST({col}) AS t(u) "
        "WHERE u.name IS NOT NULL"
        for col, role in _IO_ROLES
    ]
    conn.execute(
        f"""
        INSERT INTO measurement_io_schema_materialized
        SELECT ? AS file_path, step_index, role, name, value_type
        FROM ({" UNION ALL ".join(io_parts)})
    """,
        [fkey],
    )

    # refs: channel:// URIs ride in the outputs' value_str (kind='uri').
    conn.execute(
        f"""
        INSERT INTO measurement_refs_materialized
            (file_path, step_index, measurement_name, col_name, role,
             row_idx, uri, channel_id, session_short, session_id)
        SELECT ? AS file_path, step_index, NULL AS measurement_name,
               u.name AS col_name, 'output' AS role,
               (row_number() OVER ()) - 1 AS row_idx,
               u.value_str AS uri,
               regexp_extract(u.value_str, 'channel://([^?]+)', 1) AS channel_id,
               left(regexp_extract(u.value_str, '[?&]session=([^&]+)', 1), 8)
                   AS session_short,
               regexp_extract(u.value_str, '[?&]session=([^&]+)', 1) AS session_id
        FROM {src}, UNNEST(outputs) AS t(u)
        WHERE u.value_str IS NOT NULL
          AND u.value_str LIKE 'channel://%'
          AND regexp_extract(u.value_str, 'channel://([^?]+)', 1) != ''
    """,
        [fkey],
    )


def _batch_index_io_and_refs(
    conn: duckdb.DuckDBPyConnection, paths: list[str], *, staged: str | None = None
) -> None:
    """Batched io_schema + refs indexing — one ``read_parquet([...])`` for the
    whole batch (``filename`` carries each row's file_path), instead of opening
    each parquet per file. Same rows as ``_index_io_and_refs``; this is the
    dominant catchup phase, so batching it is the big startup-drain win. The
    caller already holds the batch transaction and, on a raised error, rolls back and
    ingests per file to isolate a corrupt file in the set.
    """
    if not paths:
        return
    src = staged or _runs_parquet_source(paths, filename=True)
    io_parts = [
        f"SELECT DISTINCT filename, step_index, '{role}' AS role, "
        f"u.name AS name, u.value_type AS value_type "
        f"FROM {src}, UNNEST({col}) AS t(u) "
        "WHERE u.name IS NOT NULL"
        for col, role in _IO_ROLES
    ]
    conn.execute(f"""
        INSERT INTO measurement_io_schema_materialized
        SELECT filename AS file_path, step_index, role, name, value_type
        FROM ({" UNION ALL ".join(io_parts)})
    """)

    conn.execute(f"""
        INSERT INTO measurement_refs_materialized
            (file_path, step_index, measurement_name, col_name, role,
             row_idx, uri, channel_id, session_short, session_id)
        SELECT filename AS file_path, step_index, NULL AS measurement_name,
               u.name AS col_name, 'output' AS role,
               (row_number() OVER (PARTITION BY filename)) - 1 AS row_idx,
               u.value_str AS uri,
               regexp_extract(u.value_str, 'channel://([^?]+)', 1) AS channel_id,
               left(regexp_extract(u.value_str, '[?&]session=([^&]+)', 1), 8)
                   AS session_short,
               regexp_extract(u.value_str, '[?&]session=([^&]+)', 1) AS session_id
        FROM {src}, UNNEST(outputs) AS t(u)
        WHERE u.value_str IS NOT NULL
          AND u.value_str LIKE 'channel://%'
          AND regexp_extract(u.value_str, 'channel://([^?]+)', 1) != ''
    """)


# ── Cascade delete when a parquet file vanishes ─────────────────────

_INDEX_TABLES_BY_FILE_PATH = (
    "measurement_stats_materialized",
    "measurement_io_schema_materialized",
    "measurement_refs_materialized",
    "measurements_materialized",
    "inputs_materialized",
    "outputs_materialized",
    "instruments_materialized",
)


def _run_prune_action(
    conn: duckdb.DuckDBPyConnection, write_lock: threading.Lock, body: bytes
) -> bytes:
    """The daemon's ``prune_runs`` action: delete the index rows of the run files named in the
    JSON *body*, serialized with ingest under the write lock."""
    request = json.loads(body)
    paths = list(request["paths"])
    with write_lock:
        if request.get("runs_dir"):
            paths += stale_run_paths(conn, Path(request["runs_dir"]))
        freed: list[str] = []
        for path in paths:
            freed.extend(_delete_file_rows(conn, path))
        # A copy refused as a duplicate of a run whose stored file is gone gets its turn.
        _retry_refused_duplicates(conn, sorted(set(freed)))
    return json.dumps({"runs_removed": len(paths)}).encode()


def _delete_file_rows(conn: duckdb.DuckDBPyConnection, path_str: str) -> list[str]:
    """Delete rows associated with a vanished parquet file from all tables; returns the run
    ids that were stored from it.

    The unified per-run parquet is referenced as ``file_path`` in
    every persistent index table (runs / steps / measurements /
    measurement_stats_materialized / measurement_io_schema_materialized /
    measurement_refs_materialized — the ``_materialized`` tables, never
    the public views over them).
    One DELETE per table is enough; no separate sidecar to clean up.
    """
    run_ids = [
        str(r[0])
        for r in conn.execute(
            "SELECT run_id FROM runs_materialized WHERE file_path = ?", [path_str]
        ).fetchall()
    ]
    conn.execute("DELETE FROM runs_materialized WHERE file_path = ?", [path_str])
    conn.execute("DELETE FROM steps_materialized WHERE file_path = ?", [path_str])
    conn.execute("DELETE FROM vectors_materialized WHERE file_path = ?", [path_str])
    for table in _INDEX_TABLES_BY_FILE_PATH:
        conn.execute(f"DELETE FROM {table} WHERE file_path = ?", [path_str])
    conn.execute("DELETE FROM _ingested WHERE path = ?", [path_str])
    return run_ids


def _retry_refused_duplicates(conn: duckdb.DuckDBPyConnection, run_ids: list[str]) -> None:
    """Try again the files refused as "not added" for the run ids whose stored file is gone:
    one of them can now be stored. Caller holds the write lock, outside any transaction."""
    for i in range(0, len(run_ids), 200):
        part = run_ids[i : i + 200]
        marks = ",".join("?" * len(part))
        paths = [
            str(r[0])
            for r in conn.execute(
                "SELECT path FROM _ingested WHERE status = 'quarantined' AND reason = ? "
                f"AND run_id IN ({marks}) ORDER BY path",
                [str(RefusalReason.OTHER), *part],
            ).fetchall()
        ]
        for path_str in paths:
            try:
                stat = os.stat(path_str)
            except OSError:
                continue  # its own file is gone too; the next scan clears the record
            _ingest_run_file_atomic(conn, Path(path_str), stat)


# ── Bulk ingest ─────────────────────────────────────────────────────


# The nested IO columns (parquet) → the honestly-named ``_materialized`` table
# each UNNESTs into (public views ``inputs``/``outputs`` over these are
# created in _create_views). No role tag/column — the table IS the role
# (measurements_dynamic's ``role`` column is gone; a role-scoped query
# selects the matching table).
_IO_TABLES: tuple[tuple[str, str], ...] = (
    ("inputs", "inputs_materialized"),
    ("outputs", "outputs_materialized"),
)


def _io_insert(
    conn: duckdb.DuckDBPyConnection,
    table: str,
    col: str,
    source: str,
    *,
    file_path_expr: str,
    with_filename: bool = False,
) -> None:
    """INSERT one IO column (``inputs`` or ``outputs``) UNNESTed from ``source``
    into its ``_materialized`` destination ``table`` (``inputs_materialized``/
    ``outputs_materialized`` — see ``_IO_TABLES``).

    The SELECT itself is ``measurement_projection.io_table_select`` — single-
    sourced so the cloud read models (``inputs_projection_select``/
    ``outputs_projection_select``) run literally the same SQL as this table
    (docs/44 §1 parity); see that function's docstring for the shape/
    normalization details (``ordinal``, ``index``, ``step_retry``/
    ``vector_retry`` normalization).
    """
    select_sql = io_table_select(
        source, col=col, file_path_expr=file_path_expr, with_filename=with_filename
    )
    # ``BY NAME`` (not positional): an UPGRADED on-disk index has the columns
    # added since (``ordinal`` / ``index``) ALTER-appended at the END, so a
    # positional INSERT would misalign them; matching by output-column NAME is
    # order-independent.
    conn.execute(f"INSERT INTO {table} BY NAME {select_sql}")


# Empty ``MAP(VARCHAR, VARCHAR)`` literal — the constant the ``steps`` /
# ``vectors`` views emit for ``inputs_map`` / ``outputs_map`` on their
# MATERIALIZED side. The finalized inputs/outputs live in the ``inputs`` /
# ``outputs`` views and are joined in by the step-detail query
# (``steps_query._step_io_joins``) — keeping the shared views free of the
# aggregation so metrics reads (yield/pareto over ``steps``) aren't taxed.
# The INFLIGHT side passes its own ``inputs_map`` / ``outputs_map`` through, so
# a LIVE run's inputs/outputs render before its parquet exists (the finalized
# join yields nothing until ingest; StepsQuery COALESCEs the two).
_EMPTY_MAP = f"MAP([]::VARCHAR[], []::{IO_VALUE_TYPE}[])"


# Nested measurement-struct field → flat fact column for the measurement
# UNNEST. Sourced from the nested struct ``m`` (not from the carrier row's
# context columns).
_MEAS_STRUCT_TO_FACT: tuple[tuple[str, str], ...] = (
    ("name", "measurement_name"),
    ("value", "measurement_value"),
    ("outcome", "measurement_outcome"),
    ("unit", "measurement_unit"),
    ("measured_at", "measured_at"),
    ("limit_low", "limit_low"),
    ("limit_high", "limit_high"),
    ("limit_nominal", "limit_nominal"),
    ("limit_comparator", "limit_comparator"),
    ("characteristic", "characteristic"),
    ("spec_ref", "spec_ref"),
    ("uut_pin", "uut_pin"),
    ("fixture_connection", "fixture_connection"),
    ("instrument_role", "instrument_role"),
    ("instrument_channel", "instrument_channel"),
)


def _measurement_unnest_insert(src: str, *, file_path_expr: str) -> str:
    """INSERT that UNNESTs nested measurements from step AND vector rows.

    Coordinate columns come from the carrier row ``v`` (a vector row for a
    vector-scope measurement, a step row for a step-scope one); measurement
    payload from the nested struct ``m``. ``INSERT BY NAME`` aligns the SELECT
    output names with ``measurements_materialized`` (full snowflake, 0.3.1
    phase 7: no step DATA / vector_outcome — the view joins steps/vectors).

    ``vector_index`` carries two roles, kept apart here: a vector row stamps its
    OWN leaf index; a step row stamps NULL (literal — never the step's enclosing
    index, which is a chain-walk selector, not the fact's own coordinate). NULL
    is the load-bearing "belongs to the step itself" marker the NULL-safe joins
    key on. ``ordinal`` (0-based UNNEST-WITH-ORDINALITY position) discriminates
    repeats of a name on one carrier; ``index`` is the materialized occurrence
    ordinal (see :func:`_occurrence_index_expr`).

    ``input_set`` / ``input_set_code`` (D28) are the carrier's canonical input set and its
    short code, computed ONCE per carrier from its own nested ``inputs`` (before the
    UNNEST), so the measurement summary views read them instead of recomputing.
    """
    meas = ", ".join(f"m.{s} AS {f}" for s, f in _MEAS_STRUCT_TO_FACT)
    proj_vi = "CASE WHEN v.record_type = 'vector' THEN v.vector_index END"
    index_expr = _occurrence_index_expr(
        run_id="v.run_id",
        name="m.name",
        step_index="v.step_index",
        step_path="v.step_path",
        vector_index=proj_vi,
    )
    return f"""
        INSERT INTO measurements_materialized BY NAME
        SELECT
            {file_path_expr} AS file_path,
            v.run_id, v.step_index, v.step_path, v.step_target,
            COALESCE(v.step_retry, 0) AS step_retry,
            {proj_vi} AS vector_index,
            v.vector_outer_index AS vector_outer_index,
            CASE WHEN v.record_type = 'vector' THEN COALESCE(v.vector_retry, 0) END AS vector_retry,
            CAST(ord AS BIGINT) - 1 AS ordinal,
            {index_expr} AS index,
            {meas},
            v.input_set, v.input_set_code
        FROM (
            SELECT *, {input_set_code_expr("input_set")} AS input_set_code
            FROM (
                SELECT *, {carrier_input_set_text_expr()} AS input_set
                FROM {src}
                WHERE record_type IN ('step', 'vector')
            )
        ) AS v, UNNEST(v.measurements) WITH ORDINALITY AS t(m, ord)
    """


def _bulk_insert_measurements(
    conn: duckdb.DuckDBPyConnection, meas_paths: list[str], *, staged: str | None = None
) -> None:
    """Bulk INSERT per-(file, step, measurement_name) aggregates into
    ``measurement_stats_materialized``.

    The raw ``measurements`` view reads parquet on every query — this
    table is the precomputed aggregate side used by analytics queries
    that don't need raw values (yield, pareto, distinct measurement
    names per file, etc.).
    """
    source = staged or _runs_parquet_source(meas_paths, filename=True)

    # ``INSERT BY NAME`` matches SELECT output column names to destination
    # column names — aliases are load-bearing. Measurements are UNNESTed from
    # the vector row's nested ``measurements`` list.
    conn.execute(f"""
        INSERT INTO measurement_stats_materialized BY NAME
        SELECT
            v.filename AS file_path,
            v.run_id,
            v.session_id,
            v.step_index,
            v.step_name,
            m.name AS measurement_name,
            m.unit AS measurement_unit,
            m.limit_low AS limit_low,
            m.limit_high AS limit_high,
            m.limit_nominal AS limit_nominal,
            COUNT(*) AS count,
            SUM(CASE WHEN m.outcome = 'passed' THEN 1 ELSE 0 END) AS pass_count,
            SUM(CASE WHEN m.outcome = 'failed' THEN 1 ELSE 0 END) AS fail_count,
            MIN(m.value) FILTER (WHERE isfinite(m.value)) AS min_value,
            MAX(m.value) FILTER (WHERE isfinite(m.value)) AS max_value,
            AVG(m.value) FILTER (WHERE isfinite(m.value)) AS mean_value
        FROM {source} AS v,
             UNNEST(v.measurements) AS t(m)
        WHERE v.record_type = 'vector'
        GROUP BY
            v.filename, v.run_id, v.session_id, v.step_index, v.step_name,
            m.name, m.unit, m.limit_low, m.limit_high, m.limit_nominal
    """)


def _bulk_insert_measurement_rows(
    conn: duckdb.DuckDBPyConnection, fkey: str, *, staged: str | None = None
) -> None:
    """Insert measurement rows from one parquet into the core + IO tables.

    Fixed columns go to ``measurements_materialized`` (``INSERT BY NAME`` aligns
    them with ``RUN_ROW_SCHEMA``). The nested ``inputs``/``outputs`` IO lists are
    UNNESTed into the honestly-named ``inputs``/``outputs`` tables at vector
    grain (``DISTINCT`` collapses the per-measurement-row denormalization).
    One-time cost at ingest; subsequent queries hit native tables instead of
    re-scanning parquet footers.
    """
    escaped = _sql_escape(fkey)
    src = staged or _runs_parquet_source([fkey])

    # DELETE first so re-ingest is idempotent (file granularity — measurement
    # rows have no single-column unique key across files).
    conn.execute("DELETE FROM measurements_materialized WHERE file_path = ?", [fkey])
    conn.execute("DELETE FROM inputs_materialized WHERE file_path = ?", [fkey])
    conn.execute("DELETE FROM outputs_materialized WHERE file_path = ?", [fkey])

    conn.execute(_measurement_unnest_insert(src, file_path_expr=f"'{escaped}'"))

    # Long EAV projections — vector grain, one honestly-named table per role.
    # Drawn from step + vector rows (the IO carriers); DISTINCT (inside
    # _io_insert) collapses any duplication back to one row per (vector, name).
    for col, table in _IO_TABLES:
        _io_insert(conn, table, col, src, file_path_expr=f"'{escaped}'")


def _instrument_unnest_insert(src: str, *, file_path_expr: str) -> str:
    """INSERT that UNNESTs nested instruments from the run row into the fact.

    Instruments are stored on the run row (``WHERE record_type='run'``) as a
    ``LIST<STRUCT>``; the grain is one row per instrument per run. Struct fields
    map to same-named columns. ``INSERT BY NAME``
    aligns the SELECT output names with ``instruments_materialized`` (instrument's
    own fields + the run_id FK — no run identity; the ``instruments`` view joins
    ``runs`` for that — see _create_views).
    """
    return f"""
        INSERT INTO instruments_materialized BY NAME
        SELECT
            {file_path_expr} AS file_path,
            r.run_id,
            i.role,
            i.definition,
            i.driver,
            i.resource_name,
            i.protocol,
            i.manufacturer,
            i.model,
            i.serial_number,
            i.firmware,
            i.cal_due,
            i.cal_last,
            i.cal_certificate,
            i.cal_lab,
            i.mocked,
            i.identity_source,
            i.cal_source,
            i.connected
        FROM {src} AS r, UNNEST(r.instruments) AS t(i)
        WHERE r.record_type = 'run'
    """


def _bulk_insert_instrument_rows(
    conn: duckdb.DuckDBPyConnection, fkey: str, *, staged: str | None = None
) -> None:
    """Insert instrument rows from one parquet into ``instruments_materialized``.

    Grain: one row per instrument per run. Idempotent: DELETE by file_path first
    so re-ingest is safe.
    """
    escaped = _sql_escape(fkey)
    src = staged or _runs_parquet_source([fkey])
    conn.execute("DELETE FROM instruments_materialized WHERE file_path = ?", [fkey])
    conn.execute(_instrument_unnest_insert(src, file_path_expr=f"'{escaped}'"))


def _done_when_ended_sql(outcome: str, ended_at: str) -> str:
    """:func:`saved_run_outcome` in ingest SQL, for a saved run, step or vector."""
    done = saved_run_outcome(None, ended=True)
    return f"COALESCE({outcome}, CASE WHEN {ended_at} IS NOT NULL THEN '{done}' END)"


def _bulk_insert_runs(
    conn: duckdb.DuckDBPyConnection, parquet_paths: list[str], *, staged: str | None = None
) -> None:
    """Populate ``runs_materialized`` from the unified per-run parquet files.

    Every parquet conforms to ``RUN_ROW_SCHEMA``. Run-level context is
    denormalized onto every row, so the GROUP BY just lists those
    columns — they're constant within a (filename, run_id) group by
    construction. Aggregates are only the actual rollups
    (``num_measurements``, ``num_steps``).
    """
    source = staged or _runs_parquet_source(parquet_paths, filename=True)
    # Projection SELECT is shared with the cloud query service (run_projection.py),
    # so the bench and the cloud can never derive a different runs shape.
    # The outcome of a run saved without one is this index's own rule. The views copy
    # it from here onto measurement rows as ``run_outcome``.
    conn.execute(f"""
        INSERT INTO runs_materialized BY NAME
        SELECT * REPLACE (
            {_done_when_ended_sql("outcome", "ended_at")} AS outcome,
            NULLIF(station_definition, '') AS station_definition
        )
        FROM ({runs_projection_with_config_select(source)})
        WHERE true
        ON CONFLICT (run_id) DO UPDATE SET
            file_path = excluded.file_path,
            session_id = excluded.session_id,
            site_index = excluded.site_index,
            site_name = excluded.site_name,
            uut_serial_number = excluded.uut_serial_number,
            uut_part_number = excluded.uut_part_number,
            uut_revision = excluded.uut_revision,
            uut_lot_number = excluded.uut_lot_number,
            uut_identity_source = excluded.uut_identity_source,
            station_definition = excluded.station_definition,
            station_name = excluded.station_name,
            station_hostname = excluded.station_hostname,
            station_serial_number = excluded.station_serial_number,
            station_manufacturer = excluded.station_manufacturer,
            station_model = excluded.station_model,
            station_utc_offset_minutes = excluded.station_utc_offset_minutes,
            station_timezone = excluded.station_timezone,
            machine_id = excluded.machine_id,
            config_hash = excluded.config_hash,
            run_config_uri = excluded.run_config_uri,
            fixture_definition = excluded.fixture_definition,
            fixture_serial_number = excluded.fixture_serial_number,
            fixture_manufacturer = excluded.fixture_manufacturer,
            fixture_model = excluded.fixture_model,
            outcome = excluded.outcome,
            message = excluded.message,
            started_at = excluded.started_at,
            ended_at = excluded.ended_at,
            num_measurements = excluded.num_measurements,
            num_steps = excluded.num_steps,
            test_phase = excluded.test_phase,
            run_rehearsal = excluded.run_rehearsal,
            sequence_id = excluded.sequence_id,
            profile_id = excluded.profile_id,
            part_definition = excluded.part_definition,
            operator_id = excluded.operator_id,
            project_name = excluded.project_name,
            part_name = excluded.part_name,
            part_revision = excluded.part_revision,
            station_location = excluded.station_location,
            operator_name = excluded.operator_name,
            git_commit = excluded.git_commit,
            git_branch = excluded.git_branch,
            git_remote = excluded.git_remote,
            python_version = excluded.python_version,
            testerkit_version = excluded.testerkit_version,
            env_fingerprint = excluded.env_fingerprint
    """)


# Rounds EPOCH-difference seconds to microseconds — timestamps are
# ``timestamp("us")``, so duration is only meaningful to 6 decimals. Rounding
# also erases the float64 tail from EPOCH()'s large-double subtraction,
# matching the overlay's Python ``total_seconds()`` exactly (the inflight↔
# materialized equivalence guard).
_DURATION_S_EXPR = """ROUND(
            CASE
                WHEN ended_at IS NOT NULL AND started_at IS NOT NULL
                THEN EPOCH(ended_at) - EPOCH(started_at)
                ELSE NULL
            END, 6
        ) AS duration_seconds"""

# Worst-wins collapse of `step_outcome` across a swept step's grouped variant
# rows (a swept step can emit multiple `record_type='step'` rows sharing the
# same grain key, one per sweep variant). `ANY_VALUE` picked an arbitrary
# variant's outcome, so a PASSED variant could hide a FAILED one. This ranks
# each outcome by severity and keeps the worst — the SQL twin of
# `models.escalate_outcome` / `models._OUTCOME_SEVERITY`
# (ABORTED=7 > TERMINATED=6 > ERRORED=5 > FAILED=4 > PASSED=3 > DONE=2 >
# SKIPPED=1; unjudged/NULL ranks below everything). Kept in lockstep with
# `measurement_projection.WORST_STEP_OUTCOME_EXPR` (drift-guarded) — keep
# both in sync with `models._OUTCOME_SEVERITY` if that ladder ever changes.
_WORST_STEP_OUTCOME_EXPR = """CASE MAX(CASE step_outcome
                WHEN 'aborted' THEN 7
                WHEN 'terminated' THEN 6
                WHEN 'errored' THEN 5
                WHEN 'failed' THEN 4
                WHEN 'passed' THEN 3
                WHEN 'done' THEN 2
                WHEN 'skipped' THEN 1
                ELSE 0
            END)
                WHEN 7 THEN 'aborted'
                WHEN 6 THEN 'terminated'
                WHEN 5 THEN 'errored'
                WHEN 4 THEN 'failed'
                WHEN 3 THEN 'passed'
                WHEN 2 THEN 'done'
                WHEN 1 THEN 'skipped'
                ELSE NULL
            END AS outcome"""


def _bulk_insert_steps(
    conn: duckdb.DuckDBPyConnection, parquet_paths: list[str], *, staged: str | None = None
) -> None:
    """Populate ``steps_materialized`` + ``vectors_materialized`` from the parquets.

    Full snowflake (0.3.1 phase 6): the two grains that used to share the
    dual-grain steps table are now SPLIT into two disjoint inserts —

      * ``steps_materialized`` — one row per LOGICAL step, drawn ONLY from
        ``record_type='step'`` rows (vector_index always NULL at rest). Its
        ``measurement_count`` is the step row's own nested measurements PLUS
        the summed ``measurement_count`` of every vector nested under it (a
        swept step's measurements ride its ``record_type='vector'`` rows, not
        its own row — landed 0 for any swept step before this fix, docs/36
        P1a). ``started_at``/``ended_at`` are ``MIN``/``MAX`` over a swept
        step's grouped variant rows, not ``ANY_VALUE`` (same fix, same
        reasoning as `measurement_projection.steps_projection_select` — kept
        in lockstep with that shared-projection SQL so the two stay parity-
        tested rather than silently diverging).
      * ``vectors_materialized`` — one row per vector, drawn ONLY from
        ``record_type='vector'`` rows, each carrying its own timing / outcome.

    No run identity, no step-grain data on vectors, no ``dynamic_attrs`` (star
    schema) — the ``steps``/``vectors`` views join ``runs`` for identity,
    ``steps`` for step_name/step_index (on the vectors side), and the
    ``inputs``/``outputs`` views for the inline maps (see _create_views).
    ``step_retry`` stays in each grain key so a rerun is a distinct row.
    """
    source = staged or _runs_parquet_source(parquet_paths, filename=True)
    conn.execute(f"""
        INSERT INTO steps_materialized BY NAME
        WITH vector_counts AS (
            SELECT
                run_id,
                step_path,
                COALESCE(step_target, '') AS step_target_key,
                COALESCE(step_retry, 0) AS step_retry,
                COALESCE(vector_outer_index, -1) AS vector_outer_index_key,
                CAST(COALESCE(SUM(len(measurements)), 0) AS INTEGER) AS vector_measurement_count
            FROM {source}
            WHERE run_id IS NOT NULL AND record_type = 'vector'
            GROUP BY
                run_id, step_path, COALESCE(step_target, ''), COALESCE(step_retry, 0),
                COALESCE(vector_outer_index, -1)
        ),
        grain AS (
            SELECT
                run_id,
                step_path,
                step_target,
                COALESCE(step_target, '') AS step_target_key,
                COALESCE(step_retry, 0) AS step_retry,
                vector_outer_index,
                COALESCE(vector_outer_index, -1) AS vector_outer_index_key,
                step_index,
                filename AS file_path,
                step_name,
                {_WORST_STEP_OUTCOME_EXPR},
                MIN(step_started_at) AS started_at,
                MAX(step_ended_at) AS ended_at,
                CAST(COALESCE(SUM(len(measurements)), 0) AS INTEGER) AS own_measurement_count,
                ANY_VALUE(step_markers) AS markers,
                ANY_VALUE(step_type) AS step_type,
                ANY_VALUE(step_section) AS step_section,
                ANY_VALUE(step_message) AS message
            FROM {source}
            WHERE run_id IS NOT NULL AND record_type = 'step'
            GROUP BY
                filename, run_id, step_path, step_target, COALESCE(step_retry, 0),
                vector_outer_index, step_index, step_name
        )
        SELECT
            g.run_id, g.step_path, g.step_target_key, g.step_retry, g.vector_outer_index,
            g.vector_outer_index_key, g.step_index, g.file_path, g.step_name,
            {_done_when_ended_sql("g.outcome", "g.ended_at")} AS outcome,
            g.started_at, g.ended_at,
            {_DURATION_S_EXPR},
            g.own_measurement_count + COALESCE(vc.vector_measurement_count, 0)
                AS measurement_count,
            g.markers, g.step_type, g.step_section, g.step_target, g.message
        FROM grain g
        LEFT JOIN vector_counts vc
            ON vc.run_id = g.run_id AND vc.step_path = g.step_path
            AND vc.step_target_key = g.step_target_key
            AND vc.step_retry = g.step_retry
            AND vc.vector_outer_index_key = g.vector_outer_index_key
        ON CONFLICT (run_id, step_path, step_target_key, step_retry, vector_outer_index_key)
        DO UPDATE SET
            step_index = excluded.step_index,
            file_path = excluded.file_path,
            step_name = excluded.step_name,
            outcome = excluded.outcome,
            started_at = excluded.started_at,
            ended_at = excluded.ended_at,
            duration_seconds = excluded.duration_seconds,
            measurement_count = excluded.measurement_count,
            markers = excluded.markers,
            step_type = excluded.step_type,
            step_section = excluded.step_section,
            step_target = excluded.step_target,
            message = excluded.message
    """)
    conn.execute(f"""
        INSERT INTO vectors_materialized BY NAME
        WITH grain AS (
            SELECT
                run_id,
                step_path,
                step_target,
                COALESCE(step_target, '') AS step_target_key,
                COALESCE(step_retry, 0) AS step_retry,
                vector_outer_index,
                COALESCE(vector_outer_index, -1) AS vector_outer_index_key,
                vector_index,
                COALESCE(vector_retry, 0) AS vector_retry,
                filename AS file_path,
                ANY_VALUE(vector_outcome) AS outcome,
                ANY_VALUE(vector_message) AS message,
                ANY_VALUE(vector_started_at) AS started_at,
                ANY_VALUE(vector_ended_at) AS ended_at,
                CAST(COALESCE(SUM(len(measurements)), 0) AS INTEGER) AS measurement_count
            FROM {source}
            WHERE run_id IS NOT NULL AND record_type = 'vector'
            GROUP BY
                filename, run_id, step_path, step_target, COALESCE(step_retry, 0),
                vector_outer_index, vector_index, COALESCE(vector_retry, 0)
        )
        SELECT * REPLACE ({_done_when_ended_sql("outcome", "ended_at")} AS outcome),
            {_DURATION_S_EXPR}
        FROM grain
        ON CONFLICT (run_id, step_path, step_target_key, step_retry, vector_outer_index_key,
                     vector_index, vector_retry)
        DO UPDATE SET
            file_path = excluded.file_path,
            outcome = excluded.outcome,
            message = excluded.message,
            started_at = excluded.started_at,
            ended_at = excluded.ended_at,
            duration_seconds = excluded.duration_seconds,
            measurement_count = excluded.measurement_count
    """)


# ── Background ingest ────────────────────────────────────────────────


def _ingest_parquet_files(
    conn: duckdb.DuckDBPyConnection,
    runs_dir: Path,
    lock: threading.Lock,
    on_ingested: Callable[[list[str]], None] | None = None,
    retries: RetryQueue | None = None,
    *,
    every_folder: bool = False,
    build: IndexBuild | None = None,
) -> None:
    """Ingest new/changed parquet files into the runs index, newest first.

    ``every_folder`` reads every date folder instead of catching up from the watermark: what
    ``testerkit data index build`` asks for, so a run file copied into an older folder is
    indexed too.

    Uses the daemon's main DuckDB connection — protected by ``lock`` —
    so all DuckDB writes (Flight queries, ingest, _on_put) are
    serialized through one connection. This eliminates the catalog-lock
    deadlock that occurred when the background ingest opened its own
    connection and competed with the Flight server's query handlers
    on DuckDB's global catalog lock.

    Per-file: each ``_ingest_one_file`` acquires the lock, ingests one
    file, releases. Flight queries get the lock between files (~30ms
    slots); during fresh-install ingest (1100 files, ~30s) queries see
    bounded latency, no hangs.

    Order: newest mtime first. The most recent runs are what operators
    actually want to see; old data backfills behind. If the daemon
    idle-shuts-down mid-ingest, the next spawn picks up where we left
    off via the ``_ingested`` ledger.
    """
    # Catch-up from the scan watermark: the newest reconciled date folder (one day
    # back) and everything newer; every folder once for an index with no watermark
    # (fresh/rebuilt epoch). New runs normally arrive by the daemon's own notify /
    # materialise path; this covers files written while no daemon ran. A file in an
    # older folder is picked up only by the explicit rebuild. The ledger is probed
    # per path — never loaded whole.
    # The cascade-delete candidates (used at the bottom) are FROZEN here, before the disk is
    # listed: only rows already in _ingested now (and under a scanned folder) can be deleted, so
    # a run a concurrent notify ingests during the sweep is never wrongly pruned and stays
    # live-served (issue 141). Refused rows are candidates too, so deleting a refused file
    # clears its entry from the notice.
    build = build or IndexBuild(built=True)  # nobody waits for this scan
    with lock:
        watermark = None if every_folder else _index_epoch.get_scan_watermark(conn)
        folders, full = _index_epoch.runs_folders_to_scan(runs_dir, watermark)
        frozen: dict[str, str] = {}
        if full:
            frozen.update(
                (str(r[0]), str(r[1]))
                for r in conn.execute("SELECT path, status FROM _ingested").fetchall()
            )
        else:
            for folder in folders:
                frozen.update(
                    (str(r[0]), str(r[1]))
                    for r in conn.execute(
                        "SELECT path, status FROM _ingested WHERE starts_with(path, ?)",
                        [_index_epoch.folder_prefix(folder)],
                    ).fetchall()
                )
    disk_entries: list[tuple[str, float, int, os.stat_result]] = []
    found: list[Path] = []
    for folder in folders:
        listed = _index_epoch.run_files(folder, seen=build.look)
        build.found(len(listed))
        found += listed
    for root in _index_epoch.runs_scan_roots(runs_dir):
        listed = _index_epoch.loose_run_files(root, seen=build.look)
        build.found(len(listed))
        found += listed
    for pq_file in build.looking(found):
        try:
            stat = pq_file.stat()
            disk_entries.append((str(pq_file), stat.st_mtime, stat.st_size, stat))
        except OSError:
            continue

    # Ledger rows for exactly the files under the scanned folders, read under the lock.
    with lock:
        known = _index_epoch.ledger_rows(
            conn, "_ingested", [e[0] for e in disk_entries], "mtime, size, status"
        )
    needs_ingest = sorted(
        (e for e in disk_entries if known.get(e[0], (None, None))[:2] != (e[1], e[2])),
        key=lambda e: e[1],  # sort by mtime
        reverse=True,  # newest first so operators see recent runs fast
    )

    # Batched ingest — one ``read_parquet([...])`` per table per batch (runs,
    # steps, measurement_stats_materialized, raw measurement rows), instead
    # of opening each parquet ~4× per file. One lock hold per batch; reads
    # stay lock-free (parallel=True) so a longer write hold never blocks a
    # query. A batch that hits a corrupt file rolls back and retries
    # per-file to isolate it.
    _BATCH = 500
    build.listed(total=len(disk_entries), already_read=len(disk_entries) - len(needs_ingest))
    new_run_ids: list[str] = []
    for i in range(0, len(needs_ingest), _BATCH):
        batch = needs_ingest[i : i + _BATCH]
        with lock:
            new_run_ids.extend(
                _ingest_file_batch(
                    conn,
                    batch,
                    collect_run_ids=on_ingested is not None,
                    retries=retries,
                    looked=build.look,
                )
            )
        build.advance(len(batch))
    if on_ingested is not None and new_run_ids:
        try:
            on_ingested(new_run_ids)
        except Exception as exc:  # noqa: BLE001
            logger.debug("on_ingested callback failed: %s", exc)

    # Cascade-delete rows whose source parquet is gone from disk. The
    # candidate set is FROZEN to the sweep-start _ingested snapshot (read
    # above, before this sweep listed the disk), so a run a concurrent
    # notify ingested mid-sweep is never a candidate — it can't be wrongly
    # pruned, and live/warm serving is never disrupted. Same cost as a plain
    # set-difference; no per-candidate stat.
    disk_paths = {e[0] for e in disk_entries}
    with lock:
        freed: list[str] = []
        for path_str, status in frozen.items():
            if path_str in disk_paths or path_str.startswith(UNSAVED_PREFIX):
                continue
            freed.extend(_delete_file_rows(conn, path_str))
            if status == "ok":
                warn(
                    f"Indexed run file gone from disk: {Path(path_str).name}",
                    stacklevel=2,
                )
        # A copy refused as a duplicate of a run whose stored file is gone gets its turn.
        _retry_refused_duplicates(conn, sorted(set(freed)))
        _index_epoch.bump_after_scan(conn, folders)
        build.done()

        # Flush WAL → main file so next daemon start opens instantly
        # without replaying a large WAL.
        try:
            conn.execute("CHECKPOINT")
        except Exception:  # noqa: BLE001 — best-effort
            pass

    _retry_not_added_runs(conn, lock)


def _retry_not_added_runs(conn: duckdb.DuckDBPyConnection, lock: threading.Lock) -> None:
    """Try "not added" runs again when the runs data process starts (Y218 160).

    Only runs whose cause was temporary (``next_retry_at`` saved on the record), and only
    when their saved next-try time has come: at most one try per run per gap, the gap
    doubling from 5 minutes to a 1-day cap; after seven days the run stays listed and is
    no longer tried. Cloud-only placeholder files are skipped (opening one would download
    it). A run that still fails keeps its record with the new error text and no new warning.
    """
    with lock:
        due = conn.execute(
            "SELECT path, attempts FROM _ingested WHERE status = 'quarantined' "
            "AND reason = ? AND next_retry_at IS NOT NULL AND next_retry_at <= ?",
            [str(RefusalReason.OTHER), datetime.now(UTC)],
        ).fetchall()
    for path_str, attempts in due:
        if is_cloud_placeholder(path_str):
            continue
        with lock:
            try:
                stat = os.stat(path_str)
            except OSError:
                conn.execute("DELETE FROM _ingested WHERE path = ? AND status <> 'ok'", [path_str])
                continue
            outcome = _ingest_run_file_atomic(
                conn, Path(path_str), stat, attempts=int(attempts or 0) + 1
            )
            logger.debug("Automatic retry of %s: %s", path_str, outcome)


class IngestOutcome(StrEnum):
    """What happened to one run file."""

    ADDED = "added"  # rows stored (or already stored)
    REFUSED = "refused"  # recorded in the ledger as refused, with its reason
    RETRY_LATER = "retry_later"  # queued for another in-the-moment attempt; nothing recorded yet
    GONE = "gone"  # no longer on disk; nothing recorded


def _drain_retries(
    stop_event: threading.Event,
    retries: RetryQueue,
    retry_one: Callable[[RetryEntry], None],
    *,
    poll: float = 0.25,
) -> None:
    """Drain the in-the-moment retry queue: a briefly unreadable run file gets another
    attempt at its due time (about 10 over a minute) while other runs keep ingesting.
    One failing entry never ends the loop."""
    while not stop_event.is_set():
        stop_event.wait(poll)
        for entry in retries.pop_due():
            try:
                retry_one(entry)
            except Exception as exc:  # noqa: BLE001 — never kill the retry thread
                logger.warning("Retry of %s failed: %s", entry.path, exc)


_STILL_READING = (
    "the events service is still reading its event files; "
    "run `testerkit runs recover` again in a moment"
)


def _accumulate(rows: list[dict[str, Any]]) -> EventAccumulator:
    """The state of one run from its events."""
    acc = EventAccumulator()
    for row in rows:
        typed = typed_from_dict(row)
        if typed is not None:
            acc.on_event(typed)
    return acc


class RunQueue(queue.Queue[str]):
    """The runs that may be ready to save, each waiting once however many of its events
    said so: a re-read index sends every event of a run again."""

    def _init(self, maxsize: int) -> None:
        self.queue: dict[str, None] = {}  # in the order they were put

    def _put(self, item: str) -> None:
        if item in self.queue:
            self.unfinished_tasks -= 1  # ``put`` counts one more after this
        self.queue[item] = None

    def _get(self) -> str:
        run_id = next(iter(self.queue))
        del self.queue[run_id]
        return run_id


class _NotNow(Exception):
    """The events index can't be read now; the run waits."""


def _emit_order(row: dict[str, Any]) -> tuple[str, int]:
    offset = row.get("event_offset")
    return str(row.get("writer_key") or ""), -1 if offset is None else int(offset)


def _unreadable(row: dict[str, Any]) -> bool:
    """Whether a run file can't hold what this event of its run says: a type that goes
    into the file, whose stored payload can't be read."""
    kind = row.get("event_type")
    if kind == "run.materialized" or kind not in _EVENT_CLASSES:
        return False
    # A row whose payload didn't parse comes back as the index row, ``json`` and all.
    return "json" in row or typed_from_dict(row) is None


def _real_end_after_abort(ends: list[dict[str, Any]]) -> bool:
    """Whether these ``run.ended`` events hold both the service's abort and a real end."""
    return len({bool(end.get("derived")) for end in ends}) == 2


def _replaces_abort(acc: EventAccumulator, saved: tuple[str, str | None, datetime | None]) -> bool:
    """Whether *acc* ends with a real end and the saved run is an abort from another one."""
    end = acc._run_ended
    _, outcome, ended_at = saved
    return (
        end is not None and not end.derived and outcome == "aborted" and ended_at != end.occurred_at
    )


def _put_run_files(
    conn: duckdb.DuckDBPyConnection,
    write_lock: threading.Lock,
    rows: list[dict[str, Any]],
    saver: RunSaver,
    retries: RetryQueue,
    try_attach: Callable[[], object],
) -> None:
    """What the runs service does with the rows of one ``do_put``: add each run file, or
    write an unsaved run again from its events (outside ``write_lock``, which saving takes
    itself)."""
    for row in rows:
        fpath = str(row.get("file_path", ""))
        if fpath.startswith(UNSAVED_PREFIX):
            if _events_daemon_alive(events_folder(saver._runs_dir.parent)):
                try_attach()
            saver.save(fpath.removeprefix(UNSAVED_PREFIX))
    with write_lock:
        for row in rows:
            fpath = row.get("file_path", "")
            if not fpath or str(fpath).startswith(UNSAVED_PREFIX):
                continue
            try:
                stat = Path(fpath).stat()
            except OSError:
                # The file is gone: a refusal recorded for it goes with it.
                conn.execute("DELETE FROM _ingested WHERE path = ? AND status <> 'ok'", [fpath])
                continue
            recorded = conn.execute(
                "SELECT attempts FROM _ingested WHERE path = ?", [fpath]
            ).fetchone()
            _ingest_run_file_atomic(
                conn,
                Path(fpath),
                stat,
                retries=None if row.get("single_attempt") else retries,
                attempts=int(recorded[0] or 0) if recorded else 0,
            )


class RunSaver:
    """Write a finished run's file, add it to the index, and say what became of it.

    Every end is announced with ``RunMaterialized``: the run is saved (``parquet``), had
    nothing to save (``empty``), has a file the index refused (``refused``), or has no file
    because it could not be written (``unsaved``). An unsaved run is listed with the refused
    runs, and its events stay open so the next attach tries it again.
    """

    def __init__(
        self,
        conn: duckdb.DuckDBPyConnection,
        write_lock: threading.Lock,
        runs_dir: Path,
        pool: AccumulatorPool,
        retries: RetryQueue,
        *,
        event_store: Callable[[], Any],
        changed: Callable[[], None] = lambda: None,
    ) -> None:
        self._conn = conn
        self._write_lock = write_lock
        self._runs_dir = runs_dir
        self._pool = pool
        self._retries = retries
        self._event_store = event_store
        self._changed = changed
        # One save at a time: the worker and ``recover`` must not write one file at once.
        self._lock = threading.RLock()
        self._waiting: set[str] = set()  # runs waiting for the events index
        self._causes: dict[str, str] = {}  # why each listed run was not saved
        self.awaiting = AwaitingIngest(
            announce=self._announce_saved,
            mark_failed=lambda acc, run_id: self._give_up(acc, run_id, "refused"),
        )
        for path, cause in conn.execute(
            "SELECT path, error FROM _ingested WHERE reason = ?", [str(RefusalReason.NOT_SAVED)]
        ).fetchall():
            run_id = str(path).removeprefix(UNSAVED_PREFIX)
            pool.hide(run_id)
            self._causes[run_id] = str(cause)

    def _emit(self, acc: EventAccumulator, run_id: str, why: str, destination: str) -> bool:
        es = self._event_store()
        started = acc._run_started
        if es is None or started is None:
            return False
        try:
            es.emit(
                RunMaterialized(
                    session_id=started.session_id,
                    run_id=started.run_id,
                    materializer=why,
                    destination=destination,
                    materialized_at=datetime.now(UTC),
                    derived=True,  # daemon completion — exempt from the terminal fence
                )
            )
        except Exception as exc:  # noqa: BLE001 — best-effort emit
            logger.warning("RunMaterialized(%s) emit failed for %s: %s", why, run_id, exc)
            return False
        return True

    def _give_up(self, acc: EventAccumulator, run_id: str, why: str) -> None:
        """Announce a run that gets no rows, and drop it from the pool (the announcement
        does that unless the run stays open, or can't be sent)."""
        if not self._emit(acc, run_id, why, "") or why in KEEPS_RUN_OPEN:
            self._pool.evict(run_id)
            self._changed()

    def _announce_saved(self, acc: EventAccumulator, run_id: str, destination: str) -> None:
        if not self._emit(acc, run_id, "parquet", destination):
            self._pool.evict(run_id)  # so the pool doesn't leak
            self._changed()
        self._have_forward_look(destination)

    def _have_forward_look(self, destination: str) -> None:
        """A run saved into an older date folder is outside what ``testerkit forward`` reads:
        ask it to check every folder."""
        try:
            day = date.fromisoformat(Path(destination).parent.name)
        except ValueError:
            return
        if day >= datetime.now(UTC).date() - timedelta(days=1):
            return
        try:
            request_full_forward_check(self._runs_dir.parent)
        except OSError as exc:
            logger.warning("Could not ask for a full forward check: %s", exc)

    def take(self, evt: dict[str, Any]) -> bool:
        """Act on what one subscribed event says about saving; ``True`` when the pool should
        have it too.

        A ``run.materialized`` that closes the run drops it. One that keeps the run open
        is replayed beside the run's events and only keeps it out of the live view, as does
        the :data:`SAVE_RETRIED` mark on those events (the saver drops the state
        itself when saving fails)."""
        rid = str(evt.get("run_id") or "")
        if evt.get("event_type") == "run.materialized":
            if rid and evt.get("materializer") in KEEPS_RUN_OPEN:
                self._pool.hide(rid)
            elif rid:
                self._pool.evict(rid)
                self._pool.unhide(rid)
                self._changed()  # remove this run's inflight overlay rows
            return False
        if rid and evt.get(SAVE_RETRIED):
            self._pool.hide(rid)
        if rid and evt.get("event_type") == "run.started":
            self._check_start(evt, rid)
        return True

    def _check_start(self, evt: dict[str, Any], run_id: str) -> None:
        """List a run whose ``run.started`` can't be read: nothing can be saved without it."""
        try:
            RunStarted.model_validate(evt)
            return
        except ValidationError as exc:
            first = exc.errors()[0]
            where = ".".join(str(part) for part in first["loc"])
            cause = f"run.started can't be read: {where}: {first['msg']}"
        serial = evt.get("uut_serial_number")
        identity = RunIdentity(
            run_id=run_id, uut_serial_number=serial if isinstance(serial, str) else None
        )
        with contextlib.suppress(ValidationError):
            identity = RunIdentity.model_validate(
                {**identity.model_dump(), "started_at": evt.get("occurred_at")}
            )
        logger.warning("Run %s could not be saved: %s", run_id, cause)
        self._list_unsaved(run_id, cause, identity)

    def _clear_unsaved(self, run_id: str) -> None:
        """Take the run off the list of unsaved runs. Caller holds the write lock, and calls
        the pool only after releasing it."""
        self._conn.execute("DELETE FROM _ingested WHERE path = ?", [UNSAVED_PREFIX + run_id])
        self._causes.pop(run_id, None)

    def _list_unsaved(self, run_id: str, cause: str, identity: RunIdentity) -> bool:
        """Put a run on the list of unsaved runs; ``False`` when *cause* is the one it was
        listed with. Its row may say meanwhile that the events are still being read."""
        known = self._causes.get(run_id) == cause
        try:
            with self._write_lock:
                _mark_ingested(
                    self._conn,
                    UNSAVED_PREFIX + run_id,
                    _FileStamp(0.0, 0),
                    "quarantined",
                    cause,
                    reason=RefusalReason.NOT_SAVED,
                    identity=identity,
                )
        except duckdb.Error as write_exc:
            logger.warning("Could not record that run %s was not saved: %s", run_id, write_exc)
        self._causes[run_id] = cause
        return not known

    def _record_unsaved(self, acc: EventAccumulator, run_id: str, exc: BaseException) -> None:
        """List a run whose file could not be written, with the cause, and leave it open."""
        lines = str(exc).strip().splitlines()
        cause = f"{type(exc).__name__}: {lines[0]}" if lines else type(exc).__name__
        cause = "".join(f"{where}: " for where in getattr(exc, "__notes__", [])) + cause
        if disk_is_full(exc):
            cause = f"{DISK_IS_FULL}: {cause}"
        if self._indexed(run_id) is not None:  # listed as aborted: only its end is missing
            cause = f"{REAL_END_NOT_SAVED}: {cause}"
        logger.warning("Run %s could not be saved: %s", run_id, cause)
        started = acc._run_started
        identity = RunIdentity(run_id=run_id)
        if started is not None:
            identity = RunIdentity(
                run_id=run_id,
                started_at=started.occurred_at,
                uut_serial_number=started.uut_serial_number,
                project_name=started.project_name,
                station_name=started.station_name,
                station_definition=started.station_definition,
                station_serial_number=started.station_serial_number,
                station_hostname=started.station_hostname,
            )
        self._pool.hide(run_id)
        if self._list_unsaved(run_id, cause, identity):
            self._give_up(acc, run_id, UNSAVED)
        else:  # announced when it was first listed with this cause
            self._pool.evict(run_id)
            self._changed()

    def _file_of(self, acc: EventAccumulator) -> Path | None:
        """Where this run's file goes, or ``None`` when that can't be said."""
        started = acc._run_started
        if started is None:
            return None
        try:
            return run_file_path(
                self._runs_dir,
                started.occurred_at,
                str(started.run_id or ""),
                started.uut_serial_number,
            )
        except Exception as exc:  # noqa: BLE001 - writing it then fails with its own cause
            logger.debug("No run file path: %s", exc)
            return None

    def _was_given_up(self, run_id: str) -> bool:
        """Whether an older version gave up on this run (it said ``failed``)."""
        es = self._event_store()
        if es is None:
            return False
        marks = es.events(run_id=UUID(run_id), event_type="run.materialized")
        return any(m.get("materializer") == "failed" for m in marks)

    def save(self, run_id: str) -> None:
        """Write the run's file from the events index, add it to the index, and announce it.

        The one way a run is saved: when its end arrives, when a real end follows an aborted
        one, when an unsaved run is tried again, and on ``recover``. What is written is read
        from the events index now, each event once, and only when the events service has
        read every event file. Until then, or with no answer, the run waits
        (:meth:`retry_waiting`): nothing is refused and no mark is made. A run that already
        has its mark is not written again, unless a real end follows an aborted one.
        """
        with self._lock:
            self._waiting.discard(run_id)
            if self.awaiting.has(run_id):
                return  # its file is written and is being added
            es = self._event_store()
            if es is None or not es.caught_up():
                self._wait(run_id)
                return
            try:
                self._save_from_index(es, run_id)
            except _NotNow as exc:
                logger.debug("Run %s waits: %s", run_id, exc)
                self._wait(run_id)

    def retry_waiting(self) -> None:
        """:meth:`save` every run that waited, once the events service has caught up."""
        es = self._event_store()
        if self._waiting and es is not None and es.caught_up():
            for run_id in list(self._waiting):
                self.save(run_id)

    @property
    def waiting(self) -> int:
        """How many runs wait for the events index."""
        return len(self._waiting)

    def _wait(self, run_id: str) -> None:
        self._waiting.add(run_id)
        with self._write_lock:  # only a run already listed as unsaved has a row
            self._conn.execute(
                "UPDATE _ingested SET error = ?, last_attempted_at = now() WHERE path = ?",
                [_STILL_READING, UNSAVED_PREFIX + run_id],
            )

    def _read(self, es: Any, run_id: str, event_type: str | None = None) -> list[dict[str, Any]]:
        """The run's events in the order each writer wrote them; raises :class:`_NotNow`."""
        try:
            rows = es.events(run_id=UUID(run_id), event_type=event_type)
        except Exception as exc:  # noqa: BLE001 - no answer is "not yet"
            logger.warning("Could not read the events of run %s: %s", run_id, exc)
            raise _NotNow("the events index gave no answer") from exc
        return sorted(rows, key=_emit_order)

    def _drop(self, run_id: str) -> None:
        """There is nothing to write for this run: forget what is held about it."""
        with self._write_lock:
            self._clear_unsaved(run_id)
        self._pool.unhide(run_id)
        self._pool.evict(run_id)
        self._changed()

    def _indexed(self, run_id: str) -> tuple[str, str | None, datetime | None] | None:
        """``(file_path, outcome, ended_at)`` of the run in the runs index, if it is there."""
        with self._write_lock:
            return self._conn.execute(
                "SELECT file_path, outcome::VARCHAR, ended_at FROM runs_materialized "
                "WHERE run_id = ? LIMIT 1",
                [run_id],
            ).fetchone()

    def _save_from_index(self, es: Any, run_id: str) -> None:
        marks = self._read(es, run_id, "run.materialized")
        latest = max(marks, key=lambda m: str(m.get("occurred_at")), default=None)
        closed = latest is not None and latest.get("materializer") not in KEEPS_RUN_OPEN
        if closed and not _real_end_after_abort(self._read(es, run_id, "run.ended")):
            self._drop(run_id)
            return
        rows = self._read(es, run_id)
        if not rows:
            self._drop(run_id)  # its events are gone: it can't come back
            return
        starts = [row for row in rows if row.get("event_type") == "run.started"]
        if not starts or not any(row.get("event_type") == "run.ended" for row in rows):
            return  # not finished: its end brings it here again
        unreadable = [row for row in rows if _unreadable(row)]
        if any(row.get("event_type") == "run.started" for row in unreadable):
            self._check_start(starts[-1], run_id)
            return
        acc = _accumulate(rows)
        if acc._run_started is None:
            self._check_start(starts[-1], run_id)
            return
        if closed:
            saved = self._indexed(run_id)
            if saved is None and Path(str((latest or {}).get("destination") or "")).is_file():
                raise _NotNow("its file is not in the runs index yet")
            if saved is None or not _replaces_abort(acc, saved):
                self._drop(run_id)
                return
            logger.info("Replacing the aborted run %s with its real end", run_id)
        if unreadable:
            kinds = ", ".join(sorted({str(row.get("event_type")) for row in unreadable}))
            cause = f"{len(unreadable)} event(s) of this run can't be read: {kinds}"
            self._record_unsaved(acc, run_id, ValueError(cause))
            return
        if acc._run_ended is None:
            return
        try:
            self._save(run_id, acc._run_ended.outcome, acc)
        except Exception as exc:  # noqa: BLE001
            if isinstance(exc, duckdb.Error) and database_is_dead(self._conn):
                raise  # the process that replaces this one tries the run again
            self._record_unsaved(acc, run_id, exc)
        if not self.awaiting.has(run_id):
            self._pool.evict(run_id)
            self._changed()

    def _save(self, run_id: str, outcome: str | None, acc: EventAccumulator) -> None:
        # Diagnostic instrumentation for task #211 (intermittent partial
        # step materialization). When ``TESTERKIT_RUNS_DAEMON_DEBUG=1``, log
        # the accumulator's step-end count at materialize time + the
        # post-ingest steps_materialized row count, so a discrepancy is
        # visible in the server log if the race fires again. Zero cost
        # in the default path.
        debug_211 = os.environ.get("TESTERKIT_RUNS_DAEMON_DEBUG") == "1"
        if debug_211:
            logger.warning(
                "[211] materialize start run_id=%s step_ends_in_acc=%d "
                "measurements_in_acc=%d outcome=%s",
                run_id,
                len(acc._step_ends),
                len(acc._measurement_events),
                outcome,
            )
        parquet_path = self._file_of(acc)
        # An older version marked a run "failed" also when its file was written and only
        # could not be added: that file is added, not written a second time.
        if not (parquet_path is not None and parquet_path.exists() and self._was_given_up(run_id)):
            parquet_path = materialize_run_to_parquet(
                acc,
                self._runs_dir.parent,
                outcome=outcome,
                run_ended_at=acc.run_ended_at,
                runs_dir=self._runs_dir,
            )
        if parquet_path is None:
            # Nothing to write (no RunStarted seen, or empty run). Mark it
            # closed (and evict) so it is not replayed on every attach.
            with self._write_lock:
                self._clear_unsaved(run_id)
            self._pool.unhide(run_id)
            self._give_up(acc, run_id, "empty")
            self._pool.evict(run_id)
            return

        # Ingest the freshly-written parquet into the runs daemon's
        # DuckDB index under write_lock (serialized with Flight queries).
        # Belt-and-suspenders: check ``runs_materialized`` under the
        # same lock; skip if already materialized (daemon-crash-mid-
        # materialize recovery case where replay re-dispatched events
        # for a run whose parquet+index already exists). The replay
        # filter excludes such runs in normal cases.
        stat = parquet_path.stat()
        path_str = str(parquet_path)
        with self._write_lock:
            self._clear_unsaved(run_id)  # it has a file now
            try:
                already = self._conn.execute(
                    "SELECT file_path, outcome::VARCHAR, ended_at FROM runs_materialized "
                    "WHERE run_id = ? LIMIT 1",
                    [run_id],
                ).fetchone()
            except Exception as exc:  # noqa: BLE001
                logger.debug("Materialized-guard query failed (non-fatal): %s", exc)
                already = None
            added = IngestOutcome.ADDED
            known = None
            if already is not None and not _replaces_abort(acc, already):
                known = str(already[0] or parquet_path)
            if known is None:
                # One atomic transaction per run (R1), with a failure recorded in the ledger
                # under its real cause so the run is listed as "not added" right away, not
                # after the next daemon start's sweep. A refused or queued run has no rows. A
                # queued run stays live (in the overlay) until a retry adds it or gives up;
                # ``awaiting`` then announces or closes it.
                self.awaiting.expect(path_str, acc, run_id)
                added = _ingest_run_file_atomic(
                    self._conn, parquet_path, stat, retries=self._retries
                )
                if debug_211 and added is IngestOutcome.ADDED:
                    try:
                        row = self._conn.execute(
                            "SELECT COUNT(*) FROM steps_materialized WHERE run_id = ?",
                            [run_id],
                        ).fetchone()
                        steps_in_db = row[0] if row is not None else -1
                        logger.warning(
                            "[211] materialize done run_id=%s steps_in_db=%d "
                            "(accumulator had %d step_ends — discrepancy = bug)",
                            run_id,
                            steps_in_db,
                            len(acc._step_ends),
                        )
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("[211] post-ingest count query failed: %s", exc)

        # The pool is called only now: its lock is never waited for under the write lock.
        self._pool.unhide(run_id)
        if known is not None:
            # Indexed and not marked (a crash between COMMIT and the mark), or marked as not
            # saved since. Say so, or it is replayed on every attach.
            self._announce_saved(acc, run_id, known)
            return
        # Emit RunMaterialized (``awaiting`` announces an added run). The in-process
        # subscriber (this daemon) will receive it via ``_on_event`` and evict the pool
        # entry. Cross-process subscribers (retention, future audit) see it via the
        # events-daemon watcher.
        self.awaiting.settle(path_str, added)


class AwaitingIngest:
    """Live runs whose run file is not in the index yet, and what to do when it is.

    A run that finished is written to its file and ingested. When the file is briefly
    unreadable the ingest is queued for a retry; the run stays in the live overlay (an
    overlap is better than a gap, invariant R1) and is announced as materialized only when
    a later attempt adds it. If it ends up recorded as "not added" the run is closed as
    failed, as for any run that cannot be added. Used by the materialize worker (first try)
    and the retry loop (later tries).
    """

    def __init__(
        self,
        *,
        announce: Callable[[EventAccumulator, str, str], None],
        mark_failed: Callable[[EventAccumulator, str], None],
    ) -> None:
        self._announce = announce
        self._mark_failed = mark_failed
        self._lock = threading.Lock()
        self._waiting: dict[str, tuple[EventAccumulator, str]] = {}

    def expect(self, path: str, acc: EventAccumulator, run_id: str) -> None:
        """Register a run before its file is ingested, so no outcome can arrive unseen."""
        with self._lock:
            self._waiting[path] = (acc, run_id)

    def settle(self, path: str, outcome: IngestOutcome) -> None:
        """Act on one ingest outcome for ``path``; a queued retry leaves the run waiting."""
        if outcome is IngestOutcome.RETRY_LATER:
            return
        with self._lock:
            entry = self._waiting.pop(path, None)
        if entry is None:
            return
        acc, run_id = entry
        if outcome is IngestOutcome.ADDED:
            self._announce(acc, run_id, path)
        else:
            logger.warning("Run %s could not be listed: %s", run_id, outcome)
            self._mark_failed(acc, run_id)

    def has(self, run_id: str) -> bool:
        with self._lock:
            return any(waiting == run_id for _, waiting in self._waiting.values())

    def __len__(self) -> int:
        with self._lock:
            return len(self._waiting)


class _Stamp(Protocol):
    """The two file-stat fields the ledger records (``os.stat_result`` has both)."""

    @property
    def st_mtime(self) -> float: ...

    @property
    def st_size(self) -> int: ...


class _FileStamp(NamedTuple):
    """A stat stand-in for a file that cannot be stat'd."""

    st_mtime: float
    st_size: int


def _ingest_one_file(
    conn: duckdb.DuckDBPyConnection,
    fpath: Path,
    stat: os.stat_result,
) -> bool:
    """Ingest a single unified per-run parquet file.

    Used by ``_on_put`` for real-time notifications. Each parquet
    populates every persistent index in one pass via
    ``_index_unified_parquet``.

    Idempotent: if ``_ingested`` already records this file with a
    matching (mtime, size) and ``ok`` status, skip re-insert. Without
    this guard, a fresh daemon would double-insert when ``_pre_ready``
    ingests existing files and a near-simultaneous ``notify_new_run``
    fires ``_on_put`` for the same files.

    Decides before it writes. Returns ``True`` when the run's rows were added (or already
    were); ``False`` when the file was
    refused (data-format stamp, or a run id already stored from another file) and recorded
    in the ledger. Any failure raises with the real cause; the caller rolls the run's
    transaction back and records that cause, so a swallowed statement can never leave the
    transaction aborted underneath the ledger write.
    """
    path_str = str(fpath)
    already = conn.execute(
        "SELECT 1 FROM _ingested WHERE path = ? AND mtime = ? AND size = ? AND status = 'ok'",
        [path_str, stat.st_mtime, stat.st_size],
    ).fetchone()
    if already:
        return True

    refusal = _refuse_parquet_version(path_str)
    if refusal is not None:
        report_schema_refusal(refusal, path_str)
        _mark_ingested(conn, path_str, stat, "quarantined", str(refusal), refusal=refusal)
        return False

    duplicate = _duplicate_run_files(conn, [path_str]).get(path_str)
    if duplicate is not None:
        _mark_duplicate(conn, path_str, stat, duplicate)
        return False

    _index_unified_parquet(conn, path_str)
    _mark_ingested(conn, path_str, stat, "ok", None)
    return True


def _quarantine_message(fkey: str, exc: BaseException) -> str:
    """One-line quarantine reason; an operator can grep ``_daemon.log``
    for ``Quarantined parquet`` and immediately see which file failed
    and why."""
    return f"Quarantined parquet {fkey}: {type(exc).__name__}: {exc}"


def _refuse_parquet_version(
    fkey: str, metadata: dict[bytes, bytes] | None = None
) -> SchemaVersionRefused | None:
    """Whitelist-dispatch a runs parquet's schema-version stamp (§1).

    Returns ``None`` when the version is known (ingest proceeds — the adapter is
    identity today, and runs data is read by DuckDB, so this is the whitelist
    guard; real forward-adaptation lands with the first future major). Otherwise
    returns the :class:`SchemaVersionRefused` (``.deferrable`` is true for a stamp newer
    than this TesterKit, which is listed as ``newer_format``; older or absent is
    ``older_format``). A footer that cannot be opened raises: the caller classifies it
    (damaged contents, or a file that is momentarily unavailable).
    """
    if metadata is None:
        metadata = pq.ParquetFile(fkey).schema_arrow.metadata
    try:
        dispatch(SchemaStore.RUNS, stamp_from_arrow_metadata(metadata))
    except SchemaVersionRefused as exc:
        return exc
    return None


def _display_name(path_str: str) -> str:
    """``<date folder>/<file name>`` — enough to find a run file without its data directory."""
    p = Path(path_str)
    return f"{p.parent.name}/{p.name}"


def _same_file_key(path: str | Path) -> str:
    """A path as one comparable string: absolute, symlinks resolved, case per platform."""
    return os.path.normcase(os.path.realpath(path))


def _duplicate_run_files(
    conn: duckdb.DuckDBPyConnection,
    paths: list[str],
    *,
    footer_names: dict[str, frozenset[str]] | None = None,
    held: set[str] | None = None,
) -> dict[str, str]:
    """``{path: message}`` for each file whose run id is already stored from a different file,
    or appears in an earlier file of the same ``paths``. When ``held`` is given, a file that
    only repeats an earlier file of the same ``paths`` is added to it instead: the earlier
    copy may still fail, so the caller decides once that copy has been tried.

    A file is never a duplicate of itself (paths are compared normalised): re-writing a run
    to the same file is the supersede path. A stored file that is no longer on disk does not
    hold the run id; its rows are deleted here, in the caller's transaction, so the new
    file's rows never count the run twice.
    """
    if not paths:
        return {}
    source = _runs_parquet_source(paths, filename=True, footer_names=footer_names)
    found = conn.execute(
        f"SELECT DISTINCT filename, run_id FROM {source} "
        "WHERE record_type = 'run' AND run_id IS NOT NULL"
    ).fetchall()
    holders: dict[str, str] = {}
    run_ids = sorted({str(r[1]) for r in found})
    for i in range(0, len(run_ids), 200):
        part = run_ids[i : i + 200]
        marks = ",".join("?" * len(part))
        for run_id, file_path in conn.execute(
            f"SELECT run_id, file_path FROM runs_materialized WHERE run_id IN ({marks})", part
        ).fetchall():
            if not file_path:
                continue
            if os.path.exists(file_path):
                holders[str(run_id)] = str(file_path)
            else:
                _delete_file_rows(conn, str(file_path))
    out: dict[str, str] = {}
    first_in_batch: dict[str, str] = {}
    for filename, run_id in sorted(found):
        filename, run_id = str(filename), str(run_id)
        holder = holders.get(run_id)
        in_batch = holder is None
        if holder is None:
            holder = first_in_batch.setdefault(run_id, filename)
        if _same_file_key(holder) != _same_file_key(filename):
            if in_batch and held is not None:
                held.add(filename)
                continue
            kept, other = _display_name(holder), _display_name(filename)
            if kept == other:  # one name in two folders: only the full paths tell them apart
                kept, other = holder, filename
            out[filename] = (
                f"run {short_run_id(run_id)} is in two files, {kept} and {other}; remove one copy"
            )
    return out


def _duplicate_run_files_of_batch(
    conn: duckdb.DuckDBPyConnection,
    paths: list[str],
    *,
    footer_names: dict[str, frozenset[str]] | None = None,
    held: set[str] | None = None,
) -> dict[str, str]:
    """The duplicate check over a batch; when it fails (one bad file in the set), each file
    is checked on its own so the good ones are still checked. A file whose own check fails
    is left to the ingest, which classifies and records the failure."""
    try:
        return _duplicate_run_files(conn, paths, footer_names=footer_names, held=held)
    except Exception as exc:  # noqa: BLE001 - a bad file in the set: isolate it per file
        logger.warning(
            "Duplicate run-id check over %d files failed (%s); checking per file", len(paths), exc
        )
    out: dict[str, str] = {}
    for path in paths:
        try:
            out.update(_duplicate_run_files(conn, [path]))
        except Exception as exc:  # noqa: BLE001 - the ingest records this file's failure
            logger.warning("Duplicate run-id check of %s failed: %s", path, exc)
    return out


def _mark_duplicate(
    conn: duckdb.DuckDBPyConnection, path_str: str, stat: _Stamp, message: str
) -> None:
    """Record a duplicate run id as "not added". It is tried again when the stored copy goes."""
    logger.warning("Not adding %s: %s", path_str, message)
    _mark_ingested(conn, path_str, stat, "quarantined", message, reason=RefusalReason.OTHER)


def _index_unified_parquet(conn: duckdb.DuckDBPyConnection, fkey: str) -> None:
    """Index one unified per-run parquet into runs / steps / measurements tables.

    Runs through every persistent index in one pass:
      * ``runs_materialized`` — one row per ``run_id``, aggregated.
      * ``steps_materialized`` — one row per ``(run_id, step_path, step_target,
        vector_index)``, aggregated; sweep variants get distinct rows.
      * ``measurement_stats_materialized`` — per-(file, step, name) rollup
        over the ``measurements_materialized`` fact rows (all-measurement by
        construction).
      * ``measurements_materialized`` — raw measurement rows (measurement's own
        fields only; no run identity, no ``dynamic_attrs``).
      * ``inputs_materialized`` / ``outputs_materialized`` — long/EAV
        projection of the nested IO lists.
      * ``measurement_io_schema_materialized`` / ``measurement_refs_materialized``
        — IO schema cache + ref-path index for the measurement rows in this file.

    Raises on any failure, with the real cause (the caller owns the transaction and the
    ledger write; swallowing a failed statement here would leave it aborted).
    """
    # Read the file once into a temp table; every table's INSERT reads that.
    stamp = stamp_from_arrow_metadata(pq.read_schema(fkey).metadata)
    _stage_run_files(conn, [fkey], stamps={fkey: stamp})
    _bulk_insert_runs(conn, [fkey], staged="_stage")
    _bulk_insert_steps(conn, [fkey], staged="_stage")
    _bulk_insert_measurements(conn, [fkey], staged="_stage")
    _bulk_insert_measurement_rows(conn, fkey, staged="_stage")
    _bulk_insert_instrument_rows(conn, fkey, staged="_stage")
    _index_io_and_refs(conn, fkey, staged="_stage")
    conn.execute("DROP TABLE _stage")


def _handle_ingest_failure(
    conn: duckdb.DuckDBPyConnection,
    path_str: str,
    stat: _Stamp,
    exc: BaseException,
    *,
    retries: RetryQueue | None = None,
    attempt: int = 0,
    recheck: bool = False,
    attempts: int = 0,
) -> IngestOutcome:
    """Decide the fate of a run file whose ingest raised ``exc`` (Y218 158, 159).

    A briefly unreadable file (in use, access denied, network) is queued for another
    attempt when ``retries`` is given — about 10 over a minute — and recorded only when the
    last one fails. A vanished file is re-checked once, then not recorded (and any old
    refusal for it is cleared). Anything else is recorded now with the real cause: damaged
    contents as ``damaged_file``, the rest as ``other``. Must run outside the run's
    transaction (after its rollback). ``attempt`` = in-the-moment tries made so far;
    ``attempts`` = automatic start-time tries so far. Raises ``exc`` when the database
    itself has died (:func:`database_is_dead`).
    """
    if isinstance(exc, duckdb.Error) and database_is_dead(conn):
        # The run and its file are fine. Nothing is recorded and the run is not closed, so the
        # process that replaces this one adds it at its start.
        raise exc
    failure = classify_failure(exc, path_str)
    if failure.kind is FailureKind.VANISHED:
        if retries is not None and not recheck:
            retries.schedule(path_str, attempt, IN_MOMENT_GAPS[0], recheck=True)
            return IngestOutcome.RETRY_LATER
        conn.execute("DELETE FROM _ingested WHERE path = ? AND status <> 'ok'", [path_str])
        return IngestOutcome.GONE
    if failure.in_moment_retry and retries is not None and attempt < len(IN_MOMENT_GAPS):
        logger.debug("Ingest of %s failed (try %d), will retry: %s", path_str, attempt + 1, exc)
        retries.schedule(path_str, attempt + 1, IN_MOMENT_GAPS[attempt])
        return IngestOutcome.RETRY_LATER
    try:
        _record_failure(conn, path_str, stat, failure, exc, attempts=attempts)
    except duckdb.Error as write_exc:
        # The ledger write failed too (disk full, locked index). The cause is temporary, so
        # try again on the same schedule; once that is used up, give up WITHOUT raising so
        # the caller still settles the run. Nothing is recorded, so the next sweep tries it.
        if retries is not None and attempt < len(IN_MOMENT_GAPS):
            logger.debug(
                "Recording %s failed (try %d), will retry: %s", path_str, attempt + 1, write_exc
            )
            retries.schedule(path_str, attempt + 1, IN_MOMENT_GAPS[attempt])
            return IngestOutcome.RETRY_LATER
        logger.warning("Could not record the refusal of %s: %s", path_str, write_exc)
    return IngestOutcome.REFUSED


def _record_failure(
    conn: duckdb.DuckDBPyConnection,
    path_str: str,
    stat: _Stamp,
    failure: RunFileFailure,
    exc: BaseException,
    *,
    attempts: int,
) -> None:
    # One warning when a run is first recorded; a failed automatic retry stays quiet.
    (logger.warning if attempts == 0 else logger.debug)(_quarantine_message(path_str, exc))
    _mark_ingested(
        conn,
        path_str,
        stat,
        "quarantined",
        failure.message,
        reason=failure.reason,
        attempts=attempts,
        next_retry_at=next_auto_retry(attempts) if failure.auto_retry else None,
    )


def _ingest_run_file_atomic(
    conn: duckdb.DuckDBPyConnection,
    fpath: Path,
    stat: os.stat_result,
    *,
    retries: RetryQueue | None = None,
    attempt: int = 0,
    recheck: bool = False,
    attempts: int = 0,
) -> IngestOutcome:
    """Ingest one run's parquet into every materialized table in ONE transaction.

    Invariant R1: runs / steps / measurements / io+refs / measurement rows
    commit together, so a reader never sees a half-materialized run. On any
    failure the whole run rolls back, and only then is the failure classified and
    recorded (:func:`_handle_ingest_failure`) with the real cause — never the
    aborted-transaction error a later statement would raise. A refused file (data-format
    stamp, duplicate run id) adds no rows. Caller holds the write lock.
    """
    path_str = str(fpath)
    try:
        conn.execute("BEGIN")
        stored = _ingest_one_file(conn, fpath, stat)
        conn.execute("COMMIT")
    except Exception as exc:  # noqa: BLE001 — isolate this run; nothing partial survives
        try:
            conn.execute("ROLLBACK")
        except duckdb.Error:
            pass
        return _handle_ingest_failure(
            conn,
            path_str,
            stat,
            exc,
            retries=retries,
            attempt=attempt,
            recheck=recheck,
            attempts=attempts,
        )
    return IngestOutcome.ADDED if stored else IngestOutcome.REFUSED


def _ingest_file_batch(
    conn: duckdb.DuckDBPyConnection,
    batch: list[tuple[str, float, int, os.stat_result]],
    *,
    collect_run_ids: bool,
    retries: RetryQueue | None = None,
    looked: Callable[[], None] | None = None,
) -> list[str]:
    """Bulk-ingest a batch of NEW parquets — one ``read_parquet([...])`` per
    table for the whole batch instead of per file (the per-file path opened
    each parquet ~4×). On a batch read error (one corrupt file in the set),
    roll back and fall back to per-file ingest so the bad file is isolated +
    recorded and the good ones still land.

    Caller holds the write lock; all rows for the batch commit atomically.
    Returns the ingested run_ids when ``collect_run_ids`` (else ``[]``).
    """
    # Whitelist-dispatch each file's schema version up front; refused files are
    # recorded and dropped from the batch so one bad-version file can't block
    # the good ones (mirrors the corrupt-file isolation below). The batch path
    # reads all files in one ``read_parquet([...])``, so the per-file
    # ``_ingest_one_file`` checks never run here — they must live at this
    # boundary too.
    kept: list[tuple[str, float, int, os.stat_result]] = []
    footer_names: dict[str, frozenset[str]] = {}
    stamps: dict[str, str | None] = {}
    for entry in batch:
        if looked is not None:
            looked()
        try:
            # One footer read per file serves the version check and every table's source.
            schema = pq.ParquetFile(entry[0]).schema_arrow
            footer_names[entry[0]] = frozenset(schema.names)
            stamps[entry[0]] = stamp_from_arrow_metadata(schema.metadata)
            refusal = _refuse_parquet_version(entry[0], schema.metadata)
        except Exception as exc:  # noqa: BLE001 — classify and record this one file
            _handle_ingest_failure(conn, entry[0], entry[3], exc, retries=retries)
            continue
        if refusal is None:
            kept.append(entry)
            continue
        report_schema_refusal(refusal, entry[0])
        _mark_ingested(conn, entry[0], entry[3], "quarantined", str(refusal), refusal=refusal)
    batch = kept
    held: set[str] = set()
    duplicates = _duplicate_run_files_of_batch(
        conn, [e[0] for e in batch], footer_names=footer_names, held=held
    )
    if duplicates:
        for entry in batch:
            if entry[0] in duplicates:
                _mark_duplicate(conn, entry[0], entry[3], duplicates[entry[0]])
        batch = [e for e in batch if e[0] not in duplicates]
    if held:
        # A second copy of a run in this batch waits until the first has really been
        # stored; if the first fails, the copy is then stored like any other file.
        waiting = [e for e in batch if e[0] in held]
        run_ids = _ingest_file_batch(
            conn,
            [e for e in batch if e[0] not in held],
            collect_run_ids=collect_run_ids,
            retries=retries,
        )
        for path_str, _mtime, _size, stat in waiting:
            _ingest_run_file_atomic(conn, Path(path_str), stat, retries=retries)
        if collect_run_ids:
            run_ids += _run_ids_of(conn, [e[0] for e in waiting])
        return run_ids
    if not batch:
        return []
    paths = [e[0] for e in batch]
    try:
        conn.execute("BEGIN")
        # Read the batch's Parquet once into a temp table; every table's INSERT reads it
        # instead of opening each file again.
        _stage_run_files(conn, paths, stamps=stamps, footer_names=footer_names)
        _bulk_insert_runs(conn, paths, staged="_stage")
        _bulk_insert_steps(conn, paths, staged="_stage")
        _bulk_insert_measurements(conn, paths, staged="_stage")
        _batch_insert_measurement_rows(conn, paths, staged="_stage")
        _batch_insert_instrument_rows(conn, paths, staged="_stage")
        _batch_index_io_and_refs(conn, paths, staged="_stage")
        _mark_ingested_ok(conn, batch)
        conn.execute("COMMIT")
    except Exception as exc:  # noqa: BLE001 — a corrupt file in the set: isolate per-file
        try:
            conn.execute("ROLLBACK")
        except duckdb.Error:
            pass
        logger.warning(
            "Batch ingest of %d files failed (%s); retrying per-file to isolate", len(paths), exc
        )
        for path_str, _mtime, _size, stat in batch:
            _ingest_run_file_atomic(conn, Path(path_str), stat, retries=retries)
    finally:
        conn.execute("DROP TABLE IF EXISTS _stage")

    return _run_ids_of(conn, paths) if collect_run_ids else []


def _run_ids_of(conn: duckdb.DuckDBPyConnection, paths: list[str]) -> list[str]:
    """The run ids stored from ``paths`` (``[]`` when the lookup fails)."""
    if not paths:
        return []
    placeholders = ", ".join("?" * len(paths))
    try:
        return [
            str(r[0])
            for r in conn.execute(
                f"SELECT run_id FROM runs_materialized WHERE file_path IN ({placeholders})", paths
            ).fetchall()
            if r[0]
        ]
    except Exception as exc:  # noqa: BLE001
        logger.debug("run_id lookup after batch ingest failed: %s", exc)
        return []


# ── Inflight overlay — shared tables, lock-free parallel reads ───────


def _create_inflight_tables(conn: duckdb.DuckDBPyConnection) -> None:
    """Create the inflight overlay tables in an attached in-memory database.

    The live-runs overlay used to be per-connection ``register()`` temp
    views — which child cursors can't see, forcing every reader onto one
    locked connection (a read convoy). It needs to be real catalog tables
    (visible to ALL cursors → lock-free parallel reads), but it is also
    purely EPHEMERAL: a projection of the in-memory accumulator pool, which
    is itself rebuilt from the events replay (``unmaterialized_runs``) on
    every daemon start. So it lives in an attached ``:memory:`` database —
    fresh and empty each launch, never written to ``_index.duckdb``, yet
    shared across the connection's cursors. No persistence means no
    restart drop/recreate dance and no stale rows surviving a restart.

    Migration: earlier builds persisted ``inflight_*`` as MAIN tables (and
    the views depended on them). Drop the views, then those orphaned
    tables, so the on-disk catalog is clean; ``_create_views`` rebuilds the
    views against the overlay schema right after.
    """
    for view in ("runs", "steps", "measurements"):
        conn.execute(f"DROP VIEW IF EXISTS {view}")
    for name in ("inflight_runs", "inflight_steps", "inflight_measurements"):
        conn.execute(f"DROP TABLE IF EXISTS {name}")
    conn.execute("ATTACH ':memory:' AS overlay")
    conn.from_arrow(EMPTY_INFLIGHT_RUNS).create("overlay.inflight_runs")
    # Inputs and outputs are held as JSON text and read back as maps through a view: a stored
    # MAP, LIST or STRUCT can kill the database (DuckDB 2.0.1). A filtered scan that skips past
    # the last stored entry loses its place in the nested data; if a row with entries is added
    # before the scan ends, it reads that row from nowhere ("Attempting to dereference an
    # optional pointer that is not set"). One run with inputs followed by a run without any yet
    # is enough. ``test_no_shared_table_stores_a_nested_column`` keeps every store clear of it.
    for name, empty in (
        ("inflight_steps", EMPTY_INFLIGHT_STEPS),
        ("inflight_measurements", EMPTY_INFLIGHT_MEASUREMENTS),
    ):
        conn.from_arrow(empty).create(f"overlay.{name}_rows")
        maps = ", ".join(
            f"""from_json({col}, '"MAP(VARCHAR, {IO_VALUE_TYPE})"') AS {col}""" for col in _IO_MAPS
        )
        conn.execute(
            f"CREATE VIEW overlay.{name} AS SELECT * REPLACE ({maps}) FROM overlay.{name}_rows"
        )


_IO_MAPS = ("inputs_map", "outputs_map")


def _map_as_text(values: dict[str, Any]) -> str:
    """Name to the value's type and the one field that holds it, as the run file has them."""
    typed: dict[str, dict[str, Any]] = {}
    for name, value in values.items():
        value_type, field, stored = typed_value(value)
        typed[name] = {"value_type": value_type, field: stored}
    # ``default=str``: a date and time is written as text, which the view casts back.
    return json.dumps(typed, default=str)


def _maps_as_text(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """``rows`` with their inputs and outputs maps as JSON text, the form the live tables hold."""
    return [
        {**row, **{c: _map_as_text(row[c]) for c in _IO_MAPS if row.get(c) is not None}}
        for row in rows
    ]


def insert_live_rows(
    cur: duckdb.DuckDBPyConnection,
    *,
    runs: list[dict[str, Any]],
    steps: list[dict[str, Any]],
    measurements: list[dict[str, Any]],
) -> None:
    """Add rows to the live tables."""
    if runs:
        table = pa.Table.from_pylist(runs, schema=INFLIGHT_RUNS_SCHEMA)
        cur.from_arrow(table).insert_into("overlay.inflight_runs")
    for rows, schema, name in (
        (steps, INFLIGHT_STEPS_SCHEMA, "overlay.inflight_steps_rows"),
        (measurements, INFLIGHT_MEASUREMENTS_SCHEMA, "overlay.inflight_measurements_rows"),
    ):
        if rows:
            table = pa.Table.from_pylist(_maps_as_text(rows), schema=schema)
            cur.from_arrow(table).insert_into(name)


def database_is_dead(conn: duckdb.DuckDBPyConnection) -> bool:
    """Whether DuckDB has shut this database down after an internal error of its own. Nothing
    can be read or written through any of its connections again; only a new process can."""
    try:
        conn.execute("SELECT 1").fetchall()
    except (duckdb.FatalException, duckdb.InternalException):
        return True
    except duckdb.Error:
        return False
    return False


def apply_overlay_delta(cur: duckdb.DuckDBPyConnection, delta: OverlayDelta) -> None:
    """Bring the live tables up to ``delta`` in one transaction."""
    whole = delta.touched - delta.paths.keys()
    pairs = [(rid, path) for rid, paths in delta.paths.items() for path in paths]
    cur.execute("BEGIN")
    try:
        # Registered id sets, so a large cold-start delta builds no giant IN-list.
        cur.register("_touched", pa.table({"run_id": pa.array(delta.touched, pa.string())}))
        cur.execute(
            "DELETE FROM overlay.inflight_runs WHERE run_id IN (SELECT run_id FROM _touched)"
        )
        cur.unregister("_touched")
        cur.register("_whole", pa.table({"run_id": pa.array(whole, pa.string())}))
        cur.register(
            "_parts",
            pa.table(
                {
                    "run_id": pa.array([rid for rid, _ in pairs], pa.string()),
                    "step_path": pa.array([path for _, path in pairs], pa.string()),
                }
            ),
        )
        for tbl in ("overlay.inflight_steps_rows", "overlay.inflight_measurements_rows"):
            if whole:
                cur.execute(f"DELETE FROM {tbl} WHERE run_id IN (SELECT run_id FROM _whole)")
            if pairs:
                cur.execute(
                    f"DELETE FROM {tbl} t USING _parts p "
                    "WHERE t.run_id = p.run_id AND t.step_path = p.step_path"
                )
        cur.unregister("_whole")
        cur.unregister("_parts")
        insert_live_rows(
            cur, runs=delta.run_rows, steps=delta.step_rows, measurements=delta.meas_rows
        )
        cur.execute("COMMIT")
    except Exception:
        with contextlib.suppress(duckdb.Error):
            cur.execute("ROLLBACK")
        raise


# ── Read-side views over parquet ────────────────────────────────────


def _create_views(conn: duckdb.DuckDBPyConnection) -> None:
    """Create or replace the runtime views over the index tables.

    Star schema (projection-normalization, 0.3.1): the materialized tables
    each carry only their own grain's columns + the ``run_id`` FK — run
    identity lives once, in ``runs_materialized``. Every view below JOINs
    ``runs_materialized`` back in so the view's column set (and every
    query written against it) is unchanged from before the refactor —
    "reads JOIN for identity" happens HERE, not duplicated into every
    caller. ``dynamic_attrs`` is gone entirely (no stored MAP, no ``in_``/
    ``out_`` prefix anywhere) — a caller that needs a per-row inputs/outputs
    map derives it at query time from the ``inputs``/``outputs`` tables
    (see ``run_store.get_measurements`` / ``StepsQuery``), not baked into
    these shared views (would tax every yield/pareto/ppk query for a need
    only two call sites have).

    All data views follow the same UNION pattern: persistent rows from the
    on-disk tables UNION ALL in-flight rows from the AccumulatorPool
    (finalized rows suppressed from the inflight side so the parquet
    always wins once ingested). The inflight overlay tables stay
    denormalized (identity inline, no join) — they're an ephemeral,
    replay-rebuilt-on-restart projection, never the drift source the
    star schema targets; ``UNION ALL/BY NAME`` only needs matching
    column NAMES, so the rejoined materialized side and the
    still-denormalized inflight side line up without either needing to
    match the other's internal shape.
    """
    # measurements: full snowflake (0.3.1 phase 7). The materialized fact holds
    # only its own payload + grain key; the view reconstructs the old wide row
    # by JOINing ``runs`` (identity), ``steps`` (step_name/outcome/timing), and
    # ``vectors`` (vector_outcome). ``index`` is a STORED column on the fact
    # (materialized at ingest) — the view exposes it directly, replacing the
    # former query-time ``DENSE_RANK`` wrap; the inflight side computes the same
    # window (its rows aren't materialized yet). UNION ALL BY NAME keeps every
    # row (no dedup) and matches columns
    # by name, so the rejoined fact side and the still-denormalized inflight
    # side line up. file_path is absent from the inflight side (no parquet yet)
    # → automatically NULL.
    inflight_index = _occurrence_index_expr(
        run_id="run_id",
        name="measurement_name",
        step_index="step_index",
        step_path="step_path",
        vector_index="vector_index",
    )
    conn.execute(f"""
        CREATE OR REPLACE VIEW measurements AS
        SELECT
            m.file_path, m.run_id,
            r.session_id, r.site_index, r.site_name,
            r.started_at AS run_started_at, r.ended_at AS run_ended_at,
            CAST(r.outcome AS VARCHAR) AS run_outcome,
            r.uut_serial_number, r.uut_part_number, r.uut_revision, r.uut_lot_number,
            r.uut_identity_source,
            r.part_definition, r.part_name, r.part_revision,
            r.station_definition, r.station_name, r.station_hostname,
            r.station_serial_number, r.station_manufacturer, r.station_model,
            r.station_utc_offset_minutes, r.station_timezone,
            r.station_location,
            r.fixture_definition, r.fixture_serial_number, r.fixture_manufacturer, r.fixture_model,
            r.test_phase, r.run_rehearsal, r.sequence_id, r.profile_id,
            r.project_name, r.operator_id, r.operator_name,
            r.git_commit, r.git_branch, r.git_remote,
            r.python_version, r.testerkit_version, r.env_fingerprint,
            st.step_name, m.step_index, m.step_path, m.step_retry, st.step_section,
            m.step_target,
            CAST(st.outcome AS VARCHAR) AS step_outcome,
            st.started_at AS step_started_at, st.ended_at AS step_ended_at,
            m.vector_index, m.vector_outer_index, m.vector_retry,
            CAST(ve.outcome AS VARCHAR) AS vector_outcome,
            m.ordinal, m.index,
            m.measurement_name, m.measurement_value, m.measurement_outcome,
            m.measurement_unit, m.measured_at,
            m.limit_low, m.limit_high, m.limit_nominal, m.limit_comparator,
            m.characteristic, m.spec_ref, m.uut_pin, m.fixture_connection,
            m.instrument_role, m.instrument_channel
        FROM measurements_materialized m
        LEFT JOIN runs_materialized r ON r.run_id = m.run_id
        LEFT JOIN steps_materialized st
            ON st.run_id = m.run_id AND st.step_path = m.step_path
            AND st.step_target_key = COALESCE(m.step_target, '')
            AND st.step_retry = m.step_retry
            AND st.vector_outer_index_key = COALESCE(m.vector_outer_index, -1)
        LEFT JOIN vectors_materialized ve
            ON ve.run_id = m.run_id AND ve.step_path = m.step_path
            AND ve.step_target_key = COALESCE(m.step_target, '')
            AND ve.step_retry = m.step_retry
            AND ve.vector_outer_index_key = COALESCE(m.vector_outer_index, -1)
            AND ve.vector_index = m.vector_index AND ve.vector_retry = m.vector_retry
        UNION ALL BY NAME
        SELECT
            run_id, session_id, site_index, site_name,
            run_started_at, run_ended_at, run_outcome,
            uut_serial_number, uut_part_number, uut_revision, uut_lot_number,
            uut_identity_source,
            part_definition, part_name, part_revision,
            station_definition, station_name, station_hostname,
            station_serial_number, station_manufacturer, station_model,
            station_utc_offset_minutes, station_timezone,
            station_location,
            fixture_definition, fixture_serial_number, fixture_manufacturer, fixture_model,
            test_phase, run_rehearsal, sequence_id, profile_id, project_name,
            operator_id, operator_name,
            git_commit, git_branch, git_remote,
            python_version, testerkit_version, env_fingerprint,
            step_name, step_index, step_path, step_retry, step_section, step_target,
            step_outcome, step_started_at, step_ended_at,
            vector_index, vector_outer_index, vector_retry, vector_outcome,
            CAST(NULL AS BIGINT) AS ordinal,
            CAST({inflight_index} AS BIGINT) AS index,
            measurement_name, measurement_value, measurement_outcome,
            measurement_unit, measured_at,
            limit_low, limit_high, limit_nominal, limit_comparator,
            characteristic, spec_ref, uut_pin, fixture_connection,
            instrument_role, instrument_channel
        FROM overlay.inflight_measurements i
        WHERE NOT EXISTS (SELECT 1 FROM runs_materialized m WHERE m.run_id = i.run_id)
    """)

    # ``measurement_facts`` — the LEAN sibling of ``measurements``: the fact
    # JOINed with ``runs`` for identity ONLY (no ``steps`` / ``vectors``
    # reconstruction). TARGETED optimization (0.3.1 phase 9, measured): the
    # pure-aggregate metric paths (yield / ppk / trend / retest / time_loss /
    # summary_counts) group by run identity + measurement-own fields and never
    # read ``step_name`` / ``step_outcome`` / ``vector_outcome`` — DuckDB does
    # NOT prune the unused LEFT JOINs from ``measurements``, so those two joins
    # are pure overhead there (~1ms / 3k rows, growing linearly). ``pareto``
    # (needs ``step_name``), the parametric/explore surfaces, and
    # ``get_measurements`` keep the full ``measurements`` view. Same
    # materialized ∪ inflight shape; no step/vector columns, no ordinal/index
    # (metrics don't select them → the inflight index window is skipped too).
    conn.execute("""
        CREATE OR REPLACE VIEW measurement_facts AS
        SELECT
            m.file_path, m.run_id,
            r.session_id, r.site_index, r.site_name,
            r.started_at AS run_started_at, r.ended_at AS run_ended_at,
            CAST(r.outcome AS VARCHAR) AS run_outcome,
            r.uut_serial_number, r.uut_part_number, r.uut_revision, r.uut_lot_number,
            r.uut_identity_source,
            r.part_definition, r.part_name, r.part_revision,
            r.station_definition, r.station_name, r.station_hostname,
            r.station_serial_number, r.station_manufacturer, r.station_model,
            r.station_utc_offset_minutes, r.station_timezone,
            r.station_location,
            r.fixture_definition, r.fixture_serial_number, r.fixture_manufacturer, r.fixture_model,
            r.test_phase, r.run_rehearsal, r.sequence_id, r.profile_id,
            r.project_name, r.operator_id, r.operator_name,
            r.git_commit, r.git_branch, r.git_remote,
            r.python_version, r.testerkit_version, r.env_fingerprint,
            m.step_index, m.step_path, m.step_target, m.step_retry,
            m.vector_index, m.vector_outer_index, m.vector_retry,
            m.measurement_name, m.measurement_value, m.measurement_outcome,
            m.measurement_unit, m.measured_at,
            m.limit_low, m.limit_high, m.limit_nominal, m.limit_comparator,
            m.characteristic, m.spec_ref, m.uut_pin, m.fixture_connection,
            m.instrument_role, m.instrument_channel,
            -- The vector's conditions; NULL until the run has ended.
            m.input_set, m.input_set_code
        FROM measurements_materialized m
        LEFT JOIN runs_materialized r ON r.run_id = m.run_id
        UNION ALL BY NAME
        SELECT
            run_id, session_id, site_index, site_name,
            run_started_at, run_ended_at, run_outcome,
            uut_serial_number, uut_part_number, uut_revision, uut_lot_number,
            uut_identity_source,
            part_definition, part_name, part_revision,
            station_definition, station_name, station_hostname,
            station_serial_number, station_manufacturer, station_model,
            station_utc_offset_minutes, station_timezone,
            station_location,
            fixture_definition, fixture_serial_number, fixture_manufacturer, fixture_model,
            test_phase, run_rehearsal, sequence_id, profile_id, project_name,
            operator_id, operator_name,
            git_commit, git_branch, git_remote,
            python_version, testerkit_version, env_fingerprint,
            step_index, step_path, step_target, step_retry,
            vector_index, vector_outer_index, vector_retry,
            measurement_name, measurement_value, measurement_outcome,
            measurement_unit, measured_at,
            limit_low, limit_high, limit_nominal, limit_comparator,
            characteristic, spec_ref, uut_pin, fixture_connection,
            instrument_role, instrument_channel
        FROM overlay.inflight_measurements i
        WHERE NOT EXISTS (SELECT 1 FROM runs_materialized m WHERE m.run_id = i.run_id)
    """)

    # ``runs`` is already the identity home — no join needed. Persistent rows
    # UNION ALL in-flight rows from the in-memory overlay (refreshed from the
    # ``AccumulatorPool``). Suppress in-flight rows whose ``run_id`` already
    # has a finalized parquet — parquet has won and the in-flight projection
    # is stale.
    conn.execute("""
        CREATE OR REPLACE VIEW runs AS
        SELECT * FROM runs_materialized
        UNION ALL BY NAME
        SELECT
            run_id, file_path, session_id, site_index, site_name,
            uut_serial_number, uut_part_number, uut_revision, uut_lot_number,
            uut_identity_source,
            station_definition, station_name, station_hostname,
            station_serial_number, station_manufacturer, station_model,
            station_utc_offset_minutes, station_timezone,
            machine_id, config_hash, run_config_uri, station_location,
            fixture_definition, fixture_serial_number, fixture_manufacturer, fixture_model,
            TRY_CAST(outcome AS outcome_kind) AS outcome, message,
            started_at, ended_at,
            num_measurements, num_steps, test_phase, run_rehearsal, sequence_id, profile_id,
            part_definition, part_name, part_revision,
            operator_id, operator_name, project_name,
            git_commit, git_branch, git_remote
        FROM overlay.inflight_runs i
        WHERE NOT EXISTS (SELECT 1 FROM runs_materialized m WHERE m.run_id = i.run_id)
    """)
    # Grain-explicit surfaces, now over TWO disjoint materialized tables
    # (full snowflake, 0.3.1 phase 6):
    #   * ``steps``   — one row per LOGICAL step (vector_index always NULL
    #                   here): the code node / ambient carrier. Over
    #                   ``steps_materialized``. Aggregators (yield, pareto,
    #                   dashboards) and the flat step list read this; a
    #                   swept step is ONE row.
    #   * ``vectors`` — one row per vector (vector_index 0..N). Over
    #                   ``vectors_materialized`` (X_materialized naming rule,
    #                   see module docstring — suffix stripped for the public
    #                   view name); JOINs ``steps_materialized`` for the
    #                   enclosing step's ``step_name`` / ``step_index`` (not
    #                   stored on the vector grain). The step tree nests these
    #                   under a step.
    # Both JOIN ``runs`` for identity (the inflight side carries it inline). The
    # column NAME set is identical across the two + their inflight branches so
    # callers see one shape regardless of grain or live/finalized (#24).
    #
    # ``inputs_map`` / ``outputs_map``: constant-empty on the materialized side
    # (the finalized values live in the ``inputs`` / ``outputs`` tables, joined
    # in by the step-detail query, not by these shared views — see _EMPTY_MAP);
    # passed through on the inflight side so a LIVE run still renders its
    # inputs/outputs. StepsQuery COALESCEs the two.
    conn.execute(f"""
        CREATE OR REPLACE VIEW steps AS
        SELECT
            sm.run_id, sm.step_path, sm.step_retry,
            CAST(NULL AS BIGINT) AS vector_index, sm.vector_outer_index,
            CAST(NULL AS BIGINT) AS vector_retry,
            sm.step_index, sm.file_path,
            r.session_id, r.site_index, r.site_name,
            sm.step_name, sm.outcome, sm.message, sm.started_at, sm.ended_at,
            sm.duration_seconds, sm.measurement_count, sm.markers,
            sm.step_type, sm.step_section, sm.step_target,
            r.uut_serial_number, r.station_definition,
            {_EMPTY_MAP} AS inputs_map, {_EMPTY_MAP} AS outputs_map
        FROM steps_materialized sm
        LEFT JOIN runs_materialized r ON r.run_id = sm.run_id
        UNION ALL BY NAME
        SELECT
            run_id,
            COALESCE(step_path, '') AS step_path,
            step_retry, vector_index, vector_outer_index,
            step_index, file_path, session_id, site_index, site_name,
            step_name,
            TRY_CAST(outcome AS outcome_kind) AS outcome, message,
            started_at, ended_at, duration_seconds, measurement_count,
            markers, step_type, step_section, step_target,
            uut_serial_number, station_definition, inputs_map, outputs_map
        FROM overlay.inflight_steps i
        WHERE vector_index IS NULL
          AND NOT EXISTS (SELECT 1 FROM runs_materialized m WHERE m.run_id = i.run_id)
    """)
    conn.execute(f"""
        CREATE OR REPLACE VIEW vectors AS
        SELECT
            vm.run_id, vm.step_path, vm.step_retry,
            vm.vector_index, vm.vector_outer_index, vm.vector_retry,
            s.step_index, vm.file_path,
            r.session_id, r.site_index, r.site_name,
            s.step_name, vm.outcome, vm.message, vm.started_at, vm.ended_at,
            vm.duration_seconds, vm.measurement_count, CAST(NULL AS VARCHAR) AS markers,
            CAST(NULL AS VARCHAR) AS step_type, s.step_section,
            vm.step_target,
            r.uut_serial_number, r.station_definition,
            {_EMPTY_MAP} AS inputs_map, {_EMPTY_MAP} AS outputs_map
        FROM vectors_materialized vm
        LEFT JOIN runs_materialized r ON r.run_id = vm.run_id
        LEFT JOIN steps_materialized s
            ON s.run_id = vm.run_id AND s.step_path = vm.step_path
            AND s.step_target_key = vm.step_target_key
            AND s.step_retry = vm.step_retry
            AND s.vector_outer_index_key = vm.vector_outer_index_key
        UNION ALL BY NAME
        SELECT
            run_id,
            COALESCE(step_path, '') AS step_path,
            step_retry, vector_index, vector_outer_index, vector_retry,
            step_index, file_path, session_id, site_index, site_name,
            step_name,
            TRY_CAST(outcome AS outcome_kind) AS outcome, message,
            started_at, ended_at, duration_seconds, measurement_count,
            markers, step_type, step_section, step_target,
            uut_serial_number, station_definition, inputs_map, outputs_map
        FROM overlay.inflight_steps i
        WHERE vector_index IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM runs_materialized m WHERE m.run_id = i.run_id)
    """)

    # ``instruments``: one row per instrument per run, materialized from the
    # run row's nested ``instruments`` LIST<STRUCT> at ingest, JOINed with
    # ``runs`` for identity. No inflight side — the inventory is a
    # finalized-run projection (utilization, which would need the live event
    # stream, is explicitly out of C5 scope).
    conn.execute("""
        CREATE OR REPLACE VIEW instruments AS
        SELECT
            im.file_path, im.run_id,
            r.session_id,
            r.started_at AS run_started_at, r.ended_at AS run_ended_at,
            CAST(r.outcome AS VARCHAR) AS run_outcome,
            r.uut_serial_number, r.uut_part_number, r.part_definition,
            r.station_definition, r.station_hostname, r.project_name, r.operator_name,
            im.role, im.definition, im.driver, im.resource_name, im.protocol,
            im.manufacturer, im.model, im.serial_number, im.firmware,
            im.cal_due, im.cal_last, im.cal_certificate, im.cal_lab, im.mocked,
            im.identity_source, im.cal_source, im.connected
        FROM instruments_materialized im
        LEFT JOIN runs_materialized r ON r.run_id = im.run_id
    """)

    # D28 measurement summaries: plain VIEWS over the materialized measurement, vector and run
    # tables (no stored summary table, no ingest or delete hook — a re-ingested or deleted file
    # changes them through the tables they read). The summary SQL is the cloud builders' own
    # (``read_models``): the per-run summary over per-attempt measurement rows (each carrying
    # the input set computed at ingest) ranked against the run's vector rows, the day summary
    # as its fold across runs, and the input-set catalog.
    summary_rows = local_measurement_rows_select(
        measurements="measurements_materialized", runs="runs_materialized"
    )
    vector_attempts = local_vector_attempts_select(vectors="vectors_materialized")
    conn.execute(
        f"CREATE OR REPLACE VIEW measurements_run_summary AS "
        f"{measurements_run_summary_over(summary_rows, vector_attempts)}"
    )
    conn.execute(
        "CREATE OR REPLACE VIEW measurements_day_summary AS "
        f"{measurements_day_summary_select('measurements_run_summary')}"
    )
    conn.execute(
        f"CREATE OR REPLACE VIEW input_sets_catalog AS {input_sets_catalog_over(summary_rows)}"
    )

    # ``inputs`` / ``outputs`` / ``measurement_stats`` / ``measurement_io_schema``
    # / ``measurement_refs`` — plain passthrough VIEWS over their
    # ``_materialized`` table (X_materialized naming rule, see module
    # docstring). No JOIN, no in-flight overlay today (unlike ``runs`` /
    # ``steps`` / ``vectors`` / ``measurements`` / these five have no live-run
    # rows to splice in — a not-yet-ingested run simply has none yet). Kept as
    # views (not plain re-exports) so a future in-flight overlay for any of
    # these is a body-only change; every caller already reads the view name.
    for view_name in (
        "inputs",
        "outputs",
        "measurement_stats",
        "measurement_io_schema",
        "measurement_refs",
    ):
        conn.execute(
            f"CREATE OR REPLACE VIEW {view_name} AS SELECT * FROM {view_name}_materialized"
        )


# Inflight TEMP-table setup + materialization moved into
# the daemon's in-memory accumulator pool.


def _batch_insert_measurement_rows(
    conn: duckdb.DuckDBPyConnection,
    paths: list[str],
    *,
    staged: str | None = None,
) -> None:
    """Insert measurement rows for all *paths* in a single SQL statement.

    Used by the background ingest sweep to insert measurement rows for a
    batch of newly-discovered files. One lock hold per batch instead of
    N × (parquet-read + insert). Idempotent: DELETEs existing rows for
    each file before inserting so re-ingest is safe (mirrors ON CONFLICT
    DO UPDATE semantics for runs/steps, at file granularity).

    The nested ``inputs``/``outputs`` IO lists are UNNESTed into the
    honestly-named ``inputs_materialized``/``outputs_materialized`` tables at
    vector grain, each row keeping its own ``filename`` so multiple files
    coexist in one statement.
    """
    # Remove any existing rows for these files (idempotent re-ingest)
    placeholders = ", ".join("?" for _ in paths)
    conn.execute(
        f"DELETE FROM measurements_materialized WHERE file_path IN ({placeholders})",
        paths,
    )
    conn.execute(f"DELETE FROM inputs_materialized WHERE file_path IN ({placeholders})", paths)
    conn.execute(f"DELETE FROM outputs_materialized WHERE file_path IN ({placeholders})", paths)

    # ``union_by_name=true`` pads any column missing from the batch with NULL,
    # so we trust RUN_ROW_SCHEMA rather than null-coalescing per-column.
    # Measurements are UNNESTed from the vector row's nested ``measurements``
    # list; ``filename`` (on the read) is the per-row file_path.
    src = staged or _runs_parquet_source(paths, filename=True)

    conn.execute(_measurement_unnest_insert(src, file_path_expr="v.filename"))

    for col, table in _IO_TABLES:
        _io_insert(conn, table, col, src, file_path_expr="ctx.filename", with_filename=True)


def _batch_insert_instrument_rows(
    conn: duckdb.DuckDBPyConnection,
    paths: list[str],
    *,
    staged: str | None = None,
) -> None:
    """Insert instrument rows for all *paths* in a single SQL statement.

    Idempotent: DELETEs existing rows for each file before inserting. Mirrors
    the ``_batch_insert_measurement_rows`` pattern.
    """
    placeholders = ", ".join("?" for _ in paths)
    conn.execute(
        f"DELETE FROM instruments_materialized WHERE file_path IN ({placeholders})",
        paths,
    )
    src = staged or _runs_parquet_source(paths, filename=True)
    conn.execute(_instrument_unnest_insert(src, file_path_expr="r.filename"))


def daemon_run(runs_dir: Path) -> None:
    """Entry point for the runs daemon process. Blocks until idle timeout.

    Architecture (Kafka-Streams shape): the daemon subscribes to the
    EventStore, accumulates per-run state in an in-memory
    :class:`AccumulatorPool`, and on ``RunEnded`` materializes the
    accumulated state to a per-run parquet file, ingests it into the
    local DuckDB index, then emits ``RunMaterialized`` to the events
    bus so any other consumers (the daemon itself, retention, audit)
    learn the run is durable.

    Threads owned by this daemon:

    * Flight server threads — serve ``do_get`` queries against the
      DuckDB index + inflight Arrow snapshots. Pre-query hook
      re-registers the inflight tables when the pool is dirty.
    * Background ingest sweep — picks up parquets on disk that
      pre-date this daemon's lifetime (cold-start recovery; not
      the live write path).
    * Events-attach loop — polls for the events daemon, subscribes
      with ``replay="unmaterialized_runs"`` on first sight.
    * Orphan sweep — every 30s, finalizes runs whose producer pid
      is dead by synthesizing ``RunEnded(outcome="aborted")``, once the events
      daemon has read the producer's event files to their end and they hold no end
      for the run. The
      synthetic event flows through the same dispatch path; the
      daemon materializes the run from its in-memory accumulator
      state. No external write path needed for orphan recovery.
    """
    mgr = RunsDuckDBManager(runs_dir)

    fingerprint = _projection_fingerprint()
    index_path = runs_dir / _index_file_name(fingerprint)
    conn, _ = _open_index(index_path)
    _stamp_epochs_ledger(runs_dir, fingerprint, _installed_version())
    # Not built until the scan of this start has ended: run files written while no service ran are
    # only known then.
    build = IndexBuild()

    # Writer lock — serializes the index WRITERS (materialize ingest,
    # do_put, background recovery) against each other on the daemon's
    # main connection. Reads do NOT take it: with ``parallel=True`` the
    # Flight server serves ``do_get`` lock-free on per-thread cursors
    # (MVCC snapshots), so concurrent queries never convoy behind a
    # writer or behind each other. (DuckDB serializes write COMMITs
    # internally anyway, so serializing the writers here costs nothing
    # and avoids a multi-writer conflict-retry storm.)
    write_lock = threading.Lock()
    # Run files waiting for another in-the-moment attempt (Y218 159).
    retries = RetryQueue()

    # ── Materializer state ──────────────────────────────────────────
    pool = AccumulatorPool()
    seq_monitor = _EventSequenceMonitor()
    stop_event = threading.Event()
    event_store_box: list[Any] = [None]  # set when the attach loop succeeds
    unsubscribe_box: list[Callable[[], None] | None] = [None]
    # The ids of runs that may be ready to save. A worker thread does the slow read, write,
    # ingest and mark off the events-dispatch path, so the watcher loop is never held up.
    materialize_queue = RunQueue()

    # Real shared inflight overlay tables (NOT per-connection temp views),
    # so the UNION views in ``_create_views`` resolve on every cursor and
    # reads need no per-query registration.
    _create_inflight_tables(conn)
    _create_views(conn)

    # ── Inflight overlay sync — write-driven, incremental, OFF the read path ─
    # Queries never refresh the overlay (no pre-query hook), so a slow sync
    # can never block a query or a connection probe. ONE background thread is
    # the sole overlay writer: it drains the pool's delta on change and rewrites
    # only the rows of the steps that changed, so a long run costs no more per event.
    overlay_wake = threading.Event()

    def _overlay_sync_once(cur: duckdb.DuckDBPyConnection) -> None:
        """Apply one pool delta to the inflight overlay (sole writer)."""
        delta = pool.take_delta()
        if delta is None:
            return
        try:
            apply_overlay_delta(cur, delta)
        except Exception:
            pool.mark_changed(delta.touched)
            raise

    def _overlay_sync_loop() -> None:
        """Sole writer of the inflight overlay; drains the pool delta on change.

        Woken by ``overlay_wake`` (set after a pool mutation) with a short
        fallback poll so evicts the wake misses are still applied promptly.

        Also ends this process when the database has died: it could only answer with errors.
        Every client starts a new one on its next request, which adds each saved run that is
        missing and rebuilds the open ones from their events. No clean shutdown: that would
        write through the dead database.
        """
        cur = conn.cursor()
        next_check = 0.0
        while not stop_event.is_set():
            if time.monotonic() >= next_check:
                next_check = time.monotonic() + 0.5
                if database_is_dead(cur):
                    logger.error("The runs database stopped working; restarting the runs service.")
                    logging.shutdown()
                    os._exit(1)
            overlay_wake.wait(timeout=0.05)
            overlay_wake.clear()
            try:
                _overlay_sync_once(cur)
            except Exception as exc:  # noqa: BLE001 — never kill the sync thread
                logger.warning("overlay sync failed: %s", exc)
                next_check = 0.0

    # ── Save one run from the pool ──────────────────────────────────
    saver = RunSaver(
        conn,
        write_lock,
        runs_dir,
        pool,
        retries,
        event_store=lambda: event_store_box[0],
        changed=overlay_wake.set,
    )
    awaiting = saver.awaiting

    # ── Event dispatch ──────────────────────────────────────────────
    def _on_event(evt: dict[str, Any]) -> None:
        """Dispatch one event from the EventStore subscription.

        Fast path only — pool dispatch and queue handoff. Materialization
        runs on a separate worker thread (see ``_materialize_worker``)
        so the dispatch loop doesn't serialize on the slow
        parquet-write + DuckDB ingest sequence. Without this split, the
        events backlog grows faster than it drains under burst load —
        operator UI live-runs would lag by seconds.
        """
        et = evt.get("event_type")
        # Per-writer sequence-gap check on the row columns (writer_key /
        # event_offset). Detect-and-flag only — never drops or blocks.
        seq_monitor.check(evt)
        if not saver.take(evt):
            return

        try:
            pool.dispatch(evt)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Pool dispatch failed for %s: %s", et, exc)
            return
        overlay_wake.set()  # the pool changed — sync this run's overlay rows

        # The stream only says that a run may be ready: what is saved is read from the
        # events index at the moment of saving (``RunSaver.save``). Any event of a run that
        # has both ends here says so, and so does a real ``run.ended`` on its own (it may
        # follow an abort already saved). Queue for the worker and return.
        rid = evt.get("run_id")
        if rid:
            run_id_str = str(rid)
            acc = pool.get(run_id_str)
            complete = (
                acc is not None and acc._run_started is not None and acc._run_ended is not None
            )
            if complete or (et == "run.ended" and not evt.get("derived")):
                materialize_queue.put(run_id_str)

    # ── Materialize worker thread ────────────────────────────────────
    def _materialize_worker() -> None:
        """Drain the materialize queue, materializing one run at a time.

        Decoupled from the events-dispatch path so slow parquet writes
        + DuckDB ingest don't block the watcher loop. Multiple workers
        could be spawned for parallel materialization under high
        concurrency; one is enough for typical workloads (tens of
        finished runs per second is far above hardware-test cadence).
        """
        next_retry = 0.0
        while not stop_event.is_set():
            if time.monotonic() >= next_retry:
                next_retry = time.monotonic() + 1.0
                try:
                    saver.retry_waiting()
                except Exception as exc:  # noqa: BLE001
                    logger.warning("materialize worker error: %s", exc)
            try:
                run_id = materialize_queue.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                saver.save(run_id)
            except Exception as exc:  # noqa: BLE001
                logger.warning("materialize worker error: %s", exc)
            finally:
                materialize_queue.task_done()

    # ── Events-daemon attach loop ────────────────────────────────────
    def _attach_loop() -> None:
        """Poll for a live events daemon; subscribe on first sight."""
        events_dir = events_folder(runs_dir.parent)
        while not stop_event.is_set():
            if _events_daemon_alive(events_dir):
                if _try_attach():
                    logger.info("Runs service attached to events service")
                    return
            stop_event.wait(timeout=0.5)

    attach_lock = threading.Lock()

    def _try_attach() -> bool:
        with attach_lock:
            return event_store_box[0] is not None or _attach()

    def _attach() -> bool:
        from testerkit.data.event_store import EventStore

        try:
            es = EventStore(_data_dir=runs_dir.parent, _start_daemon=False)
        except Exception as exc:  # noqa: BLE001
            logger.debug("EventStore open failed (will retry): %s", exc)
            return False
        try:
            unsub = es.on_event(_on_event, replay="unmaterialized_runs")
        except Exception as exc:  # noqa: BLE001
            logger.debug("EventStore.on_event failed (will retry): %s", exc)
            try:
                es.close()
            except Exception:  # noqa: BLE001
                pass
            return False
        event_store_box[0] = es
        unsubscribe_box[0] = unsub
        return True

    # ── Orphan sweep ────────────────────────────────────────────────
    def _sweep_loop() -> None:
        """Periodic orphan finalization.

        For each open accumulator whose producer pid is dead (or has
        had no events for ``orphan_timeout`` seconds), emit a
        synthetic ``RunEnded(outcome="aborted")`` into the events bus.
        The synthetic event flows through the dispatch loop → pool
        absorbs it → ``RunSaver.save`` writes the parquet,
        ingests, emits ``RunMaterialized``. Same code path as a clean
        producer-side close.
        """
        orphan_timeout = resolve_orphan_timeout()
        while not stop_event.is_set():
            stop_event.wait(timeout=_ORPHAN_SWEEP_INTERVAL)
            if stop_event.is_set():
                return
            es = event_store_box[0]
            if es is None:
                continue  # not yet attached; nothing to emit through
            try:
                _sweep_once(es, pool, events_folder(runs_dir.parent), orphan_timeout)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Orphan sweep failed: %s", exc)

    def _on_put(table: pa.Table) -> None:
        """Receive externally-built parquets and ingest them.

        Live path doesn't use this — the daemon materializes its own
        parquets from the events bus. Kept as an entry point for:

        * **Tests** that construct parquets via ``ParquetBackend`` and
          push them in for end-to-end query coverage.
        * **Recover** (``testerkit runs recover``, the Results page and the
          HTTP route): rows with ``single_attempt`` set get one try, no
          waiting, so the answer comes back at once.
        * **External tooling** that may want to inject a parquet into
          the daemon's index (no current consumer).

        Takes ``write_lock`` explicitly (:func:`_put_run_files`): with ``parallel=True`` the Flight
        server no longer wraps ``do_put`` in its own lock, so the writers
        serialize among themselves here while reads stay lock-free.
        """
        _put_run_files(conn, write_lock, table.to_pylist(), saver, retries, _try_attach)

    def _retry_one(entry: RetryEntry) -> None:
        with write_lock:
            try:
                stat: _Stamp = os.stat(entry.path)
            except OSError as exc:
                outcome = _handle_ingest_failure(
                    conn,
                    entry.path,
                    _FileStamp(0.0, 0),
                    exc,
                    retries=retries,
                    attempt=entry.attempt,
                    recheck=entry.recheck,
                )
            else:
                outcome = _ingest_run_file_atomic(
                    conn,
                    Path(entry.path),
                    stat,
                    retries=retries,
                    attempt=entry.attempt,
                    recheck=entry.recheck,
                )
        awaiting.settle(entry.path, outcome)

    def _register_actions(server: DuckDBFlightServer) -> None:
        """Requests other commands send, registered before the service reports ready so the
        first one after a start is never refused as unknown."""
        server.register_action(INDEX_STATUS_ACTION, build.action)
        # ``testerkit data prune`` asks this daemon to drop the pruned runs' rows.
        server.register_action(
            RUNS_PRUNE_ACTION, lambda body: _run_prune_action(conn, write_lock, body)
        )
        # ``testerkit data index build`` asks for a scan of every folder and waits for it.
        server.register_action(
            RUNS_SCAN_ACTION,
            lambda _body: _ingest_parquet_files(
                conn, runs_dir, write_lock, None, retries, every_folder=True
            )
            or b"{}",
        )

    server, port_file, *_ = start_flight_server_in_daemon(
        mgr=mgr,
        daemon_dir=runs_dir,
        db_name="runs",
        conn=conn,
        put_hook=_on_put,
        port_file_name="_runs_duckdb_flight_port",
        thread_name="runs-duckdb-flight",
        pre_ready=None,
        parallel=True,
        extra_setup=_register_actions,
    )
    # Background sweep — picks up parquets that exist on disk but
    # pre-date this daemon's lifetime (fresh install with pre-existing
    # parquets, daemon-was-down recovery). Per-file ingest under
    # ``write_lock`` alternates with Flight queries, no deadlock.
    scan = functools.partial(
        _ingest_parquet_files, conn, runs_dir, write_lock, None, retries, build=build
    )
    threading.Thread(
        target=build_until_done,
        args=(scan, build, "runs"),
        daemon=True,
        name="runs-ingest",
    ).start()

    # Start the events-attach and orphan-sweep threads.
    threading.Thread(
        target=_drain_retries,
        args=(stop_event, retries, _retry_one),
        daemon=True,
        name="runs-ingest-retry",
    ).start()
    threading.Thread(target=_attach_loop, daemon=True, name="runs-events-attach").start()
    threading.Thread(target=_sweep_loop, daemon=True, name="runs-orphan-sweep").start()
    threading.Thread(target=_materialize_worker, daemon=True, name="runs-materialize").start()
    threading.Thread(target=_overlay_sync_loop, daemon=True, name="runs-overlay-sync").start()

    # A queued retry is work no client holds a ref for: the daemon is not idle until the
    # retries are done, so it does not shut down and drop them.
    # Nor while a run waits for an events service that is there to be read; without one the
    # run is replayed at the next start.
    mgr.monitor_refs(
        busy=lambda: (
            len(retries) > 0
            or len(awaiting) > 0
            or (saver.waiting > 0 and _events_daemon_alive(events_folder(runs_dir.parent)))
        )
    )

    # Shutdown
    stop_event.set()
    if unsubscribe_box[0] is not None:
        try:
            unsubscribe_box[0]()
        except Exception as exc:  # noqa: BLE001
            logger.debug("unsubscribe cleanup failed: %s", exc)
    if event_store_box[0] is not None:
        try:
            event_store_box[0].close()
        except Exception as exc:  # noqa: BLE001
            logger.debug("event_store close failed: %s", exc)

    shutdown_flight_server_in_daemon(server, port_file, conn)
    mgr.cleanup_state_files()


# ── Helpers used by daemon_run ──────────────────────────────────────


def _events_daemon_alive(events_dir: Path) -> bool:
    """Return ``True`` iff a live events daemon is running for ``events_dir``.

    Reads the events daemon's state file and checks the process it
    names. **Inspection only, no spawn.** The runs
    daemon attaches to an existing events daemon; it never spawns one.

    Why no spawn: the events daemon should be spawned by the actual
    emitter (pytest plugin, ``StationConnection``, ``SiteRunner``, the
    UI's serve-level acquire) — those processes need to write events
    anyway. The runs daemon emits ``RunMaterialized`` after attach
    (post-spawn), so it has no need to bring the events daemon up itself.
    """
    return DuckDBDaemonManager(events_dir).running() is not None


# How often the runs daemon looks for runs whose process is gone. One look reads the open
# runs in memory and asks the system about their processes.
_ORPHAN_SWEEP_INTERVAL = 5.0


def _sweep_once(es: Any, pool: AccumulatorPool, events_dir: Path, orphan_timeout: float) -> None:
    """Emit ``RunEnded(outcome="aborted")`` for each open run whose producer is gone.

    "Open" is this daemon's view, which lags the event log, so a run is only ended here once
    the events daemon has read its session's event files and they hold no end for it
    (:func:`_files_read_without_end`). Otherwise the run's own end is still on its way.
    """
    if not es.caught_up():
        return  # an end not read yet looks the same as no end
    now = datetime.now(UTC)
    local_hostname = socket.gethostname()
    for run in pool.open_runs():
        is_orphan, reason = _classify_orphan(
            run, now=now, orphan_timeout=orphan_timeout, local_hostname=local_hostname
        )
        if not is_orphan:
            continue
        try:
            started = run.acc._run_started
            if started is None or not _files_read_without_end(
                es,
                events_dir,
                session_id=started.session_id,
                run_id=run.run_id,
            ):
                continue
            # The synthetic event flows through ``_on_event``: into the pool, then
            # materialized, the same path as a real clean close.
            es.emit(
                RunEnded(
                    session_id=started.session_id,
                    run_id=started.run_id,
                    occurred_at=now,
                    outcome="aborted",
                    derived=True,  # daemon completion — exempt from the terminal fence
                )
            )
            logger.info("Finalizing orphan run %s as aborted (%s)", run.run_id, reason)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed to emit synthetic RunEnded for %s: %s", run.run_id, exc)


def _files_read_without_end(es: Any, events_dir: Path, *, session_id: UUID, run_id: str) -> bool:
    """Whether the events daemon has read the session's event files to their end and they
    hold no end for *run_id*.

    The files are ``{date}/{session_id}-*.arrow``, every writer's, the dead producer's among
    them. A torn tail reads up to its last complete batch. Reading them in the daemon also
    delivers any row its index never got, the run's own end included.
    """
    paths = sorted(events_dir.glob(f"*/{session_id}-*.arrow"), key=event_file_order)
    if not paths:
        return True  # nothing on this machine to read
    if not es.ingest_files(paths):
        return False
    for path in paths:
        table = read_ipc_batches(path)
        if table is None:
            continue
        for row in table.select(["event_type", "run_id", "json"]).to_pylist():
            if (
                row["event_type"] == "run.ended"
                and row["run_id"] == run_id
                and _readable_event(row["json"])
            ):
                return False
    return True


def _readable_event(text: str) -> bool:
    """Whether a stored event can be read. An end that can't be is no end: the run would
    stay live for ever."""
    try:
        return typed_from_dict(read_event_json(text)) is not None
    except ValueError:
        return False


def _classify_orphan(
    run: OpenRun,
    *,
    now: datetime,
    orphan_timeout: float,
    local_hostname: str,
    pid_liveness: Callable[[int], bool | None] = _check_pid_liveness,
) -> tuple[bool, str]:
    """Pure decision: is this open run an orphan, and why? Extracted from the
    sweep closure so it is importable and unit-testable (no daemon/pool needed).

    Producer pid liveness is authoritative ONLY when the producer ran on THIS
    host — a replicated/foreign session's pid is meaningless in this process, so
    it is never pid-checked here (that is the locality gate). A dead local producer is
    an orphan, also when its session has ended: the events daemon ends the session of a
    killed process, often before this sweep looks. A verified-live local producer is NOT
    an orphan even if it has been quiet past the timeout (a busy-but-silent local run
    must not be aborted), as long as its session is open; after that, a live pid may be
    another process. Otherwise — non-local, no pid, or indeterminate liveness — fall back
    to the source-time inactivity clock.
    """
    pid = run.pid
    if pid is not None and run.station_hostname == local_hostname:
        alive = pid_liveness(pid)
        if alive is False:
            return True, f"producer pid {pid} no longer exists"
        if alive is True and run.session_open:
            return False, ""  # verified live — never abort on inactivity
        # Indeterminate, or a pid that may be reused: fall through to the inactivity clock
    if run.last_event_at is not None and (now - run.last_event_at).total_seconds() > orphan_timeout:
        return True, f"no events for {orphan_timeout:.0f}s"
    return False, ""


if __name__ == "__main__":
    # What this service reads of the events index, it reads as far as it is built.
    set_default_policy(SCREEN)
    daemon_run(Path(sys.argv[1]).resolve())
