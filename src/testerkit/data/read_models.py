"""Read models — pure functions over ONE run's Parquet (cloud alignment P1).

The testerkit-server cloud plan (docs/48 "one system of record, purpose-built
read models") treats every serving store as a **read model**: a pure function
of the system-of-record object (one run's Parquet), computed by a SINGLE
shared definition that both the cloud ingest task and local parity tests
import — never a hand-written, dialect-specific copy. This module is that
definition (plan-ingest-derivation.md §1.2: "the new testerkit module
``testerkit/data/read_models.py`` is the 'single definition' the server
imports, so nothing is hand-written in the server").

Every builder here composes the EXISTING shared projection SQL in
``run_projection.py`` / ``measurement_projection.py`` — this module adds no
hand-written SQL of its own for the shapes those already cover (runs, steps,
vectors, measurements, IO); it only adds the SELECTs those two modules
don't publish: the run-header's own column tuple (``run_projection`` exposes
no such tuple, unlike ``measurement_projection``'s ``STEPS_COLUMNS``/etc.),
the slim measurements column subset (docs/48 D3), the catalog DISTINCT
projections, and the input/measurement co-occurrence join (moved here from
testerkit-server's ``parametric_service.build_cooccurring_pairs_sql`` per
plan-ingest-derivation.md §1.2 — same join predicate, decomposed per-run
since the join key includes ``run_id``).

Two entry points, both pure (one run's Parquet in, Pydantic models out; the
in-memory DuckDB connection is local to the call, never httpfs, never a
network read):

- :func:`run_detail` — the row shapes plan-serving-cutover.md §2 designs for
  the cloud's ``GET /runs/{run_id}/detail`` reader: one run row plus every
  step / vector / measurement-fact / input / output row, in TesterKit's own
  column order so the web's existing mappers (``mapRow``/``mapStepRow``/
  ``mapVectorRow``/``mapMeasurement`` in ``web/lib/server-data.ts``) keep
  working unchanged. ``inputs``/``outputs`` are docs/44 §1's honestly-named,
  two-table shape (not the former single ``mapLaneRow``-shaped ``io`` field)
  — the web mapper follow-up is written against `InputRow`/`OutputRow`.
- :func:`derive_run` — the read-model rows plan-ingest-derivation.md §1.2
  lists for cloud ingest: a run header, slim measurements rows, and the
  per-run catalog deltas (steps / measurements / inputs / outputs / runs /
  inputs_measurements co-occurrence) a derive task unions into its org-wide
  catalogs. Naming follows the docs/44 §1 rule: logical name = local
  TesterKit's public view name, catalogs suffixed `_catalog` (e.g. `runs`
  and `runs_catalog`, never `catalog_runs`).

:func:`read_model_fingerprint` extends testerkit-server's own
``fingerprints.py`` pattern (SQL text + a manual version constant) with the
model's column tuple and the source schema version (plan-ingest-derivation.md
§1.3) — read, never imported, since testerkit does not depend on
testerkit-server.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Any, Literal, TypeVar

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from testerkit.analysis.measurement_facets import FieldRef, FieldRole
from testerkit.data import measurement_projection as mp
from testerkit.data import run_projection as rp
from testerkit.data._json_numbers import SPELLED, Number
from testerkit.data.models import Outcome
from testerkit.data.old_names import upgrade_run_table
from testerkit.data.run_counts import counts_sql
from testerkit.data.schema_versions import CURRENT_SCHEMA_VERSION, SchemaStore
from testerkit.data.schemas import _SCHEMA_DICT, ADDITIVE_RUN_COLUMNS
from testerkit.models.config_problem import RequestNotValidResponse
from testerkit.models.enums import Comparator, one_of

# A read-model column's declared type: either a scalar BigQuery type name
# (e.g. "STRING", "INTEGER" — every column so far), or — for a nested
# REPEATED RECORD column like `measurements_slim`'s `inputs` (docs/48 §4b
# track A1) — a tuple of the struct's own (name, type) sub-columns, meaning
# "ARRAY<STRUCT<...>>". `read_model_fingerprint` (below) and testerkit-
# server's `bq_schema.measurements_slim_bigquery_schema` (read-only here)
# both branch on `isinstance(kind, str)` to tell the two apart.
ColumnType = str | tuple[tuple[str, str], ...]

# --------------------------------------------------------------------------- #
# runs                                                                        #
# --------------------------------------------------------------------------- #

# `runs_projection_select`'s own SELECT list order + `DURATION_S_EXPR`
# appended (the same composition `testerkit_server.query_service`'s
# `query_runs_for_run_ids` uses: `f"SELECT *, {DURATION_S_EXPR} FROM
# ({projection})"`). `run_projection.py` does not publish this as a column
# tuple the way `measurement_projection.py` publishes `STEPS_COLUMNS`/etc.,
# so it is defined here, once — drift-guarded against a live query's actual
# column names in `tests/test_read_models.py` (never hand-duplicated
# silently).
RUNS_COLUMNS: tuple[tuple[str, str], ...] = (
    ("run_id", "STRING"),
    ("file_path", "STRING"),
    ("session_id", "STRING"),
    ("site_index", "INTEGER"),
    ("site_name", "STRING"),
    ("uut_serial_number", "STRING"),
    ("uut_part_number", "STRING"),
    ("uut_revision", "STRING"),
    ("uut_lot_number", "STRING"),
    ("uut_identity_source", "STRING"),
    ("station_definition", "STRING"),
    ("station_name", "STRING"),
    ("station_hostname", "STRING"),
    ("station_serial_number", "STRING"),
    ("station_manufacturer", "STRING"),
    ("station_model", "STRING"),
    ("station_utc_offset_minutes", "INTEGER"),
    ("station_timezone", "STRING"),
    ("machine_id", "STRING"),
    ("config_hash", "STRING"),
    ("run_config_uri", "STRING"),
    ("fixture_definition", "STRING"),
    ("fixture_serial_number", "STRING"),
    ("fixture_manufacturer", "STRING"),
    ("fixture_model", "STRING"),
    ("outcome", "STRING"),
    ("message", "STRING"),
    ("started_at", "TIMESTAMP"),
    ("ended_at", "TIMESTAMP"),
    ("num_measurements", "INTEGER"),
    ("num_steps", "INTEGER"),
    ("test_phase", "STRING"),
    ("run_rehearsal", "BOOL"),
    ("sequence_id", "STRING"),
    ("profile_id", "STRING"),
    ("part_definition", "STRING"),
    ("part_name", "STRING"),
    ("part_revision", "STRING"),
    ("station_location", "STRING"),
    ("operator_id", "STRING"),
    ("operator_name", "STRING"),
    ("project_name", "STRING"),
    ("git_commit", "STRING"),
    ("git_branch", "STRING"),
    ("git_remote", "STRING"),
    ("python_version", "STRING"),
    ("testerkit_version", "STRING"),
    ("env_fingerprint", "STRING"),
    ("duration_seconds", "FLOAT64"),
)


def runs_select(source_sql: str, *, config_hash: bool = True) -> str:
    """The `runs` projection: `runs_projection_select` + `DURATION_S_EXPR`
    (one row per run — `source_sql` is expected to expose exactly one run)."""
    projection = (
        rp.runs_projection_with_config_select(source_sql)
        if config_hash
        else rp.runs_projection_select(source_sql)
    )
    return f"SELECT *, {rp.DURATION_S_EXPR} FROM ({projection})"


# --------------------------------------------------------------------------- #
# runs (slim) — docs/48 D19                                                   #
# --------------------------------------------------------------------------- #

# Exactly the columns yield (all runs, first/final pass), retest and
# trend group or filter by — derived from BOTH `testerkit_server.metrics_
# service`'s SQL (`build_yield_sql`'s `runs` CTE: `run_id, uut_serial_number,
# run_outcome, run_started_at, run_ended_at`, plus its `_common_filters`
# columns `test_phase`/date-window; `build_retest_sql`'s `serial_counts`
# groups by `uut_serial_number` under the same part/station/phase/period
# filters; `build_trend_sql` groups by `DATE(run_started_at)` and
# `run_outcome`) AND `testerkit-server-bench/bench/target.py`'s
# `build_runs_ctas_sql` (the physical shape already benched under docs/48
# D19: `run_id, run_started_at, run_ended_at, outcome, uut_serial_number,
# part_definition, station_definition, fixture_definition, test_phase` — CLUSTER BY
# `org_id, part_definition,
# station_definition, test_phase`). The bench's filter columns are `part_definition`/
# `station_definition` (the catalog identifiers docs/44 §1's Firestore menus already
# use), NOT `metrics_service`'s current `uut_part_number`/`station_hostname`
# — flagged in this task's report for track C, which must switch its filter
# columns when it moves off `run_rows`/`measurements` onto this table; not
# resolved here (no `metrics_service.py` change is in this track's scope).
# Named `outcome`/`started_at`/`ended_at` (not the bench's `run_outcome`/
# `run_started_at`/`run_ended_at`) per docs/44 §1's naming rule: logical
# name = local TesterKit's `runs` view's own column names (already the
# case for every other column here, and for `RUNS_COLUMNS` itself).
_RUNS_SLIM_NAMES: tuple[str, ...] = (
    "run_id",
    "uut_serial_number",
    "outcome",
    "started_at",
    "ended_at",
    "test_phase",
    "run_rehearsal",
    "sequence_id",
    "uut_part_number",
    "station_hostname",
    "part_definition",
    "station_definition",
    "fixture_definition",
    "station_utc_offset_minutes",
)
_RUNS_TYPES: dict[str, str] = dict(RUNS_COLUMNS)
assert set(_RUNS_SLIM_NAMES) <= set(_RUNS_TYPES), (
    "runs_slim must stay a column subset of RUNS_COLUMNS"
)

RUNS_SLIM_COLUMNS: tuple[tuple[str, str], ...] = tuple(
    (name, _RUNS_TYPES[name]) for name in _RUNS_SLIM_NAMES
)


def runs_slim_select(source_sql: str) -> str:
    """Column subset of `runs_select` — docs/48 D19 (drops every column not
    grouped or filtered by yield/retest/trend; env, station/part naming
    detail, git/environment traceability, and `duration_seconds` all stay on the
    full `runs` header / `run_rows`, recomputed at read time from
    `started_at`/`ended_at` the same way `metrics_service.py` and the bench
    already do)."""
    cols = ", ".join(_RUNS_SLIM_NAMES)
    return f"SELECT {cols} FROM ({runs_select(source_sql, config_hash=False)})"


# --------------------------------------------------------------------------- #
# measurements (slim) — docs/48 D3                                           #
# --------------------------------------------------------------------------- #

# plan-ingest-derivation.md §1.2's exact slim tuple. `org_id` (the plan's
# 26th column) is NOT included here: it is a cloud/server concern (which
# tenant this object belongs to), never derivable from one run's Parquet —
# the caller (the derive task) adds it when staging. This keeps the slim
# tuple a strict COLUMN SUBSET of `MEASUREMENTS_COLUMNS` (asserted
# below), never a re-model, per the plan's own drift guard.
_MEASUREMENTS_SLIM_NAMES: tuple[str, ...] = (
    "run_id",
    "session_id",
    "run_started_at",
    "run_outcome",
    "uut_serial_number",
    "uut_part_number",
    "station_hostname",
    "part_definition",
    "station_definition",
    "fixture_definition",
    "test_phase",
    "run_rehearsal",
    "sequence_id",
    "step_path",
    "step_name",
    "step_target",
    "step_retry",
    "step_outcome",
    "vector_index",
    "vector_outer_index",
    "vector_retry",
    "index",
    "measurement_name",
    "measurement_value",
    "measurement_outcome",
    "measurement_unit",
    "measured_at",
    "limit_low",
    "limit_high",
    "limit_nominal",
    "limit_comparator",
    # Ppk's grouping keys (local measurements_query.ppk groups by these), so the
    # cloud's dashboard Ppk matches local instead of merging characteristics/pins.
    "characteristic",
    "uut_pin",
    "station_utc_offset_minutes",
)
_MEASUREMENTS_TYPES: dict[str, str] = dict(mp.MEASUREMENTS_COLUMNS)
assert set(_MEASUREMENTS_SLIM_NAMES) <= set(_MEASUREMENTS_TYPES), (
    "measurements_slim must stay a column subset of MEASUREMENTS_COLUMNS"
)

# The carrier's nested `inputs` entry shape (docs/48 §4b track A1;
# plan-serving-cutover.md §3.1 CORRECTION: the slim BigQuery table nests each
# measurement's carrier inputs, "no join, no separate IO table" — Google:
# "use nested and repeated fields... instead of repeatedly joining"). Exactly
# `IO_TABLE_COLUMNS`' own fields — the local `inputs` table's own row shape —
# MINUS the carrier keys already on the measurement row itself
# (`run_id`/`file_path`/`step_index`/`step_path`/`step_retry`/`vector_index`/
# `vector_outer_index`/`vector_retry`; see `measurements_slim_select`'s LEFT
# JOIN, which re-derives that key rather than repeating it inside every
# entry). BigQuery-dialect type names (this tuple feeds
# `measurements_slim_bigquery_schema` exactly like every other
# `MEASUREMENTS_SLIM_COLUMNS` entry) — not `IO_TABLE_COLUMNS`'s own DuckDB
# dialect strings, so this is a hand-typed parallel tuple, guarded by the
# name-subset assert below rather than a type-preserving derivation.
MEASUREMENT_INPUT_ENTRY_COLUMNS: tuple[tuple[str, str], ...] = (
    ("ordinal", "INTEGER"),
    ("index", "INTEGER"),
    ("name", "STRING"),
    ("value_type", "STRING"),
    ("value_int", "INTEGER"),
    ("value_float", "FLOAT64"),
    ("value_bool", "BOOL"),
    ("value_str", "STRING"),
    ("value_datetime", "TIMESTAMP"),
    ("value_json", "STRING"),
    ("unit", "STRING"),
    ("uut_pin", "STRING"),
)
_MEASUREMENT_INPUT_ENTRY_NAMES: tuple[str, ...] = tuple(
    name for name, _ in MEASUREMENT_INPUT_ENTRY_COLUMNS
)
_IO_TABLE_NAMES: set[str] = {name for name, _ in mp.IO_TABLE_COLUMNS}
assert set(_MEASUREMENT_INPUT_ENTRY_NAMES) <= _IO_TABLE_NAMES, (
    "measurement input entry fields must stay a subset of IO_TABLE_COLUMNS "
    "(the local `inputs` table's own shape)"
)

# `input_set_code` and `("inputs", MEASUREMENT_INPUT_ENTRY_COLUMNS)` are appended below: neither
# is a column of `MEASUREMENTS_COLUMNS`. The code is derived from the carrier's inputs
# (:func:`with_carrier_input_set`).
# `("inputs", MEASUREMENT_INPUT_ENTRY_COLUMNS)` is appended rather than
# folded into `_MEASUREMENTS_SLIM_NAMES`/`_MEASUREMENTS_TYPES`: `inputs` is
# not a column of `MEASUREMENTS_COLUMNS` (it comes from the separate
# `inputs_projection_select` builder, aggregated per carrier — see
# `_measurement_input_entries_select`), so it is not part of the strict
# column-subset relationship the assert above guards. Its type slot is not a
# scalar BigQuery type string but the nested tuple declared above — see
# :data:`ColumnType`.
MEASUREMENTS_SLIM_COLUMNS: tuple[tuple[str, ColumnType], ...] = tuple(
    (name, _MEASUREMENTS_TYPES[name]) for name in _MEASUREMENTS_SLIM_NAMES
) + (("input_set_code", "STRING"), ("inputs", MEASUREMENT_INPUT_ENTRY_COLUMNS))


# One vector attempt (or step execution): local `MeasurementsQuery`'s `_VECTOR_KEY` (docs/48 D27).
# With `step_index` and `vector_retry`, a vector re-executed in-body (`testerkit_retry`) keeps
# each attempt's inputs on that attempt's own measurements.
_CARRIER_KEY: tuple[str, ...] = (
    "run_id",
    "step_path",
    "step_target",
    "step_retry",
    "vector_index",
    "vector_outer_index",
    "step_index",
    "vector_retry",
)


def _measurement_input_entries_select(source_sql: str) -> str:
    """One row per measurement carrier, with its `inputs` entries aggregated
    into a single ordered list — built entirely from the existing shared
    `inputs_projection_select` builder (no hand-copied SQL shape).

    Grouped by :data:`_CARRIER_KEY`, so a step-scope carrier (`vector_index IS
    NULL`) groups its entries just as cleanly as a vector-scope one. Each entry
    keeps exactly `MEASUREMENT_INPUT_ENTRY_COLUMNS`'s fields, ordered by
    `ordinal` (the same UNNEST-WITH-ORDINALITY position the local `inputs`
    table stores)."""
    entry_struct = ", ".join(f'"{name}" := "{name}"' for name in _MEASUREMENT_INPUT_ENTRY_NAMES)
    key_cols = ", ".join(_CARRIER_KEY)
    return f"""
        SELECT {key_cols},
            LIST(STRUCT_PACK({entry_struct}) ORDER BY ordinal) AS inputs
        FROM ({mp.inputs_projection_select(source_sql)})
        GROUP BY {key_cols}"""


def _measurements_with_nested_inputs(
    source_sql: str, select_list: str, *, input_set_code: bool = False
) -> str:
    """`measurements_projection_select` (aliased `ms`) LEFT JOINed to each
    carrier's nested `inputs` list, selecting `select_list` plus `inputs`.
    Shared by :func:`measurements_slim_select` and
    :func:`measurements_at_rest_select` so the join is written once. LEFT JOIN
    so a measurement with no inputs (a plain, unswept step) gets an empty list
    rather than dropping the row. `input_set_code` computes each carrier's code
    from its own row (:func:`with_carrier_input_set`) and offers it to
    `select_list` as `ms.input_set_code`."""
    projection = (
        mp.measurements_projection_carrying(with_carrier_input_set(source_sql), ("input_set_code",))
        if input_set_code
        else mp.measurements_projection_select(source_sql)
    )
    return f"""
        SELECT {select_list}, COALESCE(io.inputs, []) AS inputs
        FROM ({projection}) AS ms
        LEFT JOIN ({_measurement_input_entries_select(source_sql)}) AS io
            ON io.run_id = ms.run_id
           AND io.step_path = ms.step_path
           AND io.step_target IS NOT DISTINCT FROM ms.step_target
           AND io.step_retry = ms.step_retry
           AND io.vector_index IS NOT DISTINCT FROM ms.vector_index
           AND io.vector_outer_index IS NOT DISTINCT FROM ms.vector_outer_index
           AND io.step_index IS NOT DISTINCT FROM ms.step_index
           AND io.vector_retry IS NOT DISTINCT FROM ms.vector_retry"""


def measurements_slim_select(source_sql: str) -> str:
    """Column subset of `measurements_projection_select` — docs/48 D3
    (drops env / instrument / pin / spec / most run-context columns, which
    stay on the run header / `run_rows`) — PLUS the carrier's `inputs`
    nested as a list (docs/48 §4b track A1), so parametric/multivari need no
    join. Built from the two existing shared builders
    (`measurements_projection_select` + `inputs_projection_select`, via
    :func:`_measurement_input_entries_select`) — no hand-copied SQL shape.

    A step is the same across runs by `step_path`, and also by `step_target` only where
    `sequence_id` is NULL (:func:`mp.identity_target_expr`)."""
    slim_cols = ", ".join(f"ms.{name}" for name in _MEASUREMENTS_SLIM_NAMES)
    return _measurements_with_nested_inputs(
        source_sql, f"{slim_cols}, ms.input_set_code", input_set_code=True
    )


# --------------------------------------------------------------------------- #
# steps (slim) — docs/48 D19                                                  #
# --------------------------------------------------------------------------- #

# Exactly what time loss and RTY need, WITHOUT a steps⋈runs join (coordinator
# correction, docs/44 §1's Google citation: "use nested and repeated fields…
# instead of repeatedly joining" — the same precedence `measurements_
# projection_select` already applies by denormalizing run context onto every
# measurement row rather than joining at read time). Derived from BOTH
# `metrics_service.build_yield_sql`'s RTY `step_agg` CTE (`s.step_path,
# s.outcome`, `JOIN runs USING (run_id)`, `WHERE step_path IS NOT NULL AND
# outcome IS NOT NULL`, `GROUP BY step_path` — the join this table replaces
# by carrying the run's own filter/group columns denormalized on every step
# row) AND the bench's `step_time_src`/`time_loss` CTE in
# `build_metrics_bundle_sql`'s "slim" grain (`run_id, outcome, started_at,
# ended_at`, summing `TIMESTAMP_DIFF(ended_at, started_at)` where `outcome IN
# ('failed', 'errored')`).
#
# `step_retry` is included: RTY's pooled first-pass-yield formula needs each
# step's FIRST attempt only (`step_retry = 0`) — a retried step's later
# attempts must be filterable out at query time, not silently pooled in
# alongside first attempts. `uut_serial_number`, `test_phase`, `part_definition`,
# `station_definition`, `fixture_definition`, `run_outcome` are `metrics_service._common_
# filters`'s (part/station/phase) and yield/retest's (serial, run outcome)
# own filter/group columns, ALL already present on `STEPS_COLUMNS` (denorm-
# alized run context every step row already carries) — none missing here.
# `step_name`, `vector_outer_index`, `step_index`, `duration_seconds`,
# `measurement_count`, `markers` are still excluded: no metric groups,
# filters, or joins on them.
_STEPS_SLIM_NAMES: tuple[str, ...] = (
    "run_id",
    "uut_serial_number",
    "test_phase",
    "run_rehearsal",
    "uut_part_number",
    "station_hostname",
    "part_definition",
    "station_definition",
    "fixture_definition",
    "run_outcome",
    "sequence_id",
    "step_path",
    "step_target",
    "step_retry",
    "outcome",
    "started_at",
    "ended_at",
    "station_utc_offset_minutes",
)
_STEPS_TYPES: dict[str, str] = dict(mp.STEPS_COLUMNS)
assert set(_STEPS_SLIM_NAMES) <= set(_STEPS_TYPES), (
    "steps_slim must stay a column subset of STEPS_COLUMNS"
)

STEPS_SLIM_COLUMNS: tuple[tuple[str, str], ...] = tuple(
    (name, _STEPS_TYPES[name]) for name in _STEPS_SLIM_NAMES
)


def steps_slim_select(source_sql: str) -> str:
    """Column subset of `measurement_projection.steps_projection_select` —
    docs/48 D19 (coordinator correction). Drops `step_name`,
    `vector_outer_index`, `step_index`, `duration_seconds`, `measurement_count`,
    `markers` — none of which time loss or RTY group, filter, or join by.
    KEEPS `step_retry` (RTY needs each step's first attempt, `step_retry ==
    0`) and the run-context columns the step metrics filter/group by
    (`uut_serial_number`, `test_phase`, `part_definition`, `station_definition`,
    `fixture_definition`, `run_outcome`), already denormalized onto every step row by
    `steps_projection_select` — so RTY and time_loss need no steps⋈runs join
    (see the column comment above). No run-level DATE/timestamp column
    beyond what `STEPS_COLUMNS` itself carries is included (only the step's
    own `started_at`/`ended_at`): the BigQuery physical table's day-
    partition/window-filter column is a server-side stamp at staging
    (denormalized from the run header), the same pattern `measurements_
    slim`'s docstring already establishes for `org_id` — see this task's
    report for the exact staging need.

    A step is the same across runs by `step_path`, and also by `step_target` only where
    `sequence_id` is NULL (:func:`mp.identity_target_expr`)."""
    cols = ", ".join(_STEPS_SLIM_NAMES)
    return f"SELECT {cols} FROM ({mp.steps_projection_select(source_sql)})"


# --------------------------------------------------------------------------- #
# At-rest models — docs/48 D27. The three BigQuery tables (`measurements` with  #
# `inputs` nested, `runs`, `steps`), each the FULL local read model minus the   #
# bench-local `file_path`. `steps` also carries the run's own `run_started_at`  #
# (a copy of the run's value) as the physical partition/cluster column (D27     #
# execution decision 1); `runs` has `started_at` and `measurements` has         #
# `run_started_at` already. Registry names are `<local name>_at_rest`; the      #
# existing full and slim models stay untouched (their fingerprints name the     #
# Firestore `runs` collection and the live BigQuery tables).                    #
# --------------------------------------------------------------------------- #

_RUN_STARTED_AT_COLUMN: tuple[str, str] = ("run_started_at", "TIMESTAMP")


def _without_file_path(
    columns: tuple[tuple[str, ColumnType], ...],
) -> tuple[tuple[str, ColumnType], ...]:
    return tuple(column for column in columns if column[0] != "file_path")


RUNS_AT_REST_COLUMNS: tuple[tuple[str, ColumnType], ...] = _without_file_path(RUNS_COLUMNS)
STEPS_AT_REST_COLUMNS: tuple[tuple[str, ColumnType], ...] = (
    *_without_file_path(mp.STEPS_COLUMNS),
    _RUN_STARTED_AT_COLUMN,
)
# `inputs` is the nested REPEATED RECORD, exactly as in `measurements_slim`.
MEASUREMENTS_AT_REST_COLUMNS: tuple[tuple[str, ColumnType], ...] = (
    *_without_file_path(mp.MEASUREMENTS_COLUMNS),
    ("inputs", MEASUREMENT_INPUT_ENTRY_COLUMNS),
)


def _without_file_path_select(select_sql: str) -> str:
    return f"SELECT * EXCLUDE (file_path) FROM ({select_sql})"


def _with_run_started_at_select(source_sql: str, select_sql: str) -> str:
    """`select_sql` (one of the full per-run builders) minus `file_path`, plus
    the run's own `run_started_at` — read from the shared runs projection
    (`started_at`) and joined on `run_id`, so it is the run row's value."""
    return f"""
        SELECT t.* EXCLUDE (file_path), r.run_started_at
        FROM ({select_sql}) AS t
        LEFT JOIN (
            SELECT run_id, started_at AS run_started_at
            FROM ({rp.runs_projection_select(source_sql)})
        ) AS r ON r.run_id = t.run_id"""


def runs_at_rest_select(source_sql: str) -> str:
    """`runs_select` minus `file_path`."""
    return _without_file_path_select(runs_select(source_sql))


def steps_at_rest_select(source_sql: str) -> str:
    """`steps_projection_select` minus `file_path`, plus `run_started_at`."""
    return _with_run_started_at_select(source_sql, mp.steps_projection_select(source_sql))


def measurements_at_rest_select(source_sql: str) -> str:
    """`measurements_projection_select` minus `file_path`, with the carrier's
    `inputs` nested, every column instead of the D3 subset."""
    return _measurements_with_nested_inputs(source_sql, "ms.* EXCLUDE (file_path)")


# --------------------------------------------------------------------------- #
# Catalogs — plan-ingest-derivation.md §1.2. Each is a per-run DISTINCT       #
# projection; the cloud derive task set-unions these into org-wide Firestore #
# catalogs (no counts — monotone set-union, docs/48 §3). Naming: docs/44 §1  #
# — logical name = local view name, `_catalog` suffix (never `catalog_`      #
# prefix).                                                                    #
# --------------------------------------------------------------------------- #

STEPS_CATALOG_COLUMNS: tuple[tuple[str, str], ...] = (
    ("step_path", "STRING"),
    ("step_name", "STRING"),
    ("step_target", "STRING"),
)


def steps_catalog_select(source_sql: str) -> str:
    """Distinct (step_path, step_name, step_target) — serves the step catalog / `/tests`.
    `step_target` is set for runs without a sequence (:func:`mp.identity_target_expr`)."""
    return (
        f"SELECT DISTINCT step_path, step_name, {mp.identity_target_expr()} AS step_target "
        f"FROM ({mp.steps_projection_select(source_sql)})"
    )


MEASUREMENTS_CATALOG_COLUMNS: tuple[tuple[str, str], ...] = (
    ("step_path", "STRING"),
    ("step_name", "STRING"),
    ("step_target", "STRING"),
    ("measurement_name", "STRING"),
    ("characteristic", "STRING"),
    ("uut_pin", "STRING"),
    ("measurement_unit", "STRING"),
)


def measurements_catalog_select(source_sql: str) -> str:
    """Distinct (step_path, step_name, step_target, measurement_name, characteristic,
    uut_pin, measurement_unit) — serves `/measurements/series`; the measurement
    identity is step + name + characteristic ID + pin (docs/48 D28), a step being its path
    and, without a sequence, its `step_target` (:func:`mp.identity_target_expr`).
    `/measurements/names` is a further DISTINCT over `measurement_name` on top
    of this (plan-ingest-derivation.md §1.2: "names = distinct over series"),
    not a separate catalog here."""
    return (
        f"SELECT DISTINCT step_path, step_name, {mp.identity_target_expr()} AS step_target, "
        "measurement_name, characteristic, uut_pin, measurement_unit "
        f"FROM ({mp.measurements_projection_select(source_sql)})"
    )


INPUTS_CATALOG_COLUMNS: tuple[tuple[str, str], ...] = (
    ("name", "STRING"),
    ("unit", "STRING"),
)


def inputs_catalog_select(source_sql: str) -> str:
    """Distinct (name, unit) over the ``inputs`` projection — serves
    `/inputs/names`. Mirrors what a local ``DISTINCT name, unit FROM inputs``
    gives (docs/44 §1: no ``role`` column to filter on — the table IS the
    role)."""
    return f"SELECT DISTINCT name, unit FROM ({mp.inputs_projection_select(source_sql)})"


OUTPUTS_CATALOG_COLUMNS: tuple[tuple[str, str], ...] = (
    ("name", "STRING"),
    ("unit", "STRING"),
)


def outputs_catalog_select(source_sql: str) -> str:
    """Distinct (name, unit) over the ``outputs`` projection — serves
    `/outputs/names`. See :func:`inputs_catalog_select`."""
    return f"SELECT DISTINCT name, unit FROM ({mp.outputs_projection_select(source_sql)})"


RUNS_CATALOG_COLUMNS: tuple[tuple[str, str], ...] = (
    ("part_definition", "STRING"),
    ("part_name", "STRING"),
    ("part_revision", "STRING"),
    ("station_definition", "STRING"),
    ("station_name", "STRING"),
    ("station_location", "STRING"),
    ("fixture_definition", "STRING"),
    ("git_branch", "STRING"),
    ("uut_lot_number", "STRING"),
    # The values the runs filters, Parts/Stations pages and facet menus key on
    # (uut_part_number / station_hostname), distinct from the catalog ids.
    ("uut_part_number", "STRING"),
    ("station_hostname", "STRING"),
)


def runs_catalog_select(source_sql: str) -> str:
    """Distinct run identity (part + station + fixture) off the raw
    measurement-grain source (a run's identity columns are constant within
    its own Parquet, same denormalization `_RUN_CONTEXT_COLUMNS` already
    assumes). Merges the former separate part/station/fixture catalogs into
    one `runs_catalog` (docs/44 §1: one catalog per logical view — `runs` —
    not one per identity column). Excludes only rows where part_definition,
    station_definition AND fixture_definition are ALL NULL (the union of the three former
    per-column NULL exclusions, not their intersection: a row missing only
    part_definition still contributes its station/fixture identity)."""
    return (
        "SELECT DISTINCT part_definition, part_name, part_revision, "
        "station_definition, station_name, station_location, fixture_definition, "
        "git_branch, uut_lot_number, uut_part_number, station_hostname "
        f"FROM {source_sql} WHERE run_id IS NOT NULL "
        "AND NOT (part_definition IS NULL AND station_definition IS NULL "
        "AND fixture_definition IS NULL "
        "AND uut_part_number IS NULL AND station_hostname IS NULL)"
    )


INPUTS_MEASUREMENTS_CATALOG_COLUMNS: tuple[tuple[str, str], ...] = (
    ("input_name", "STRING"),
    ("step_path", "STRING"),
    ("step_target", "STRING"),
    ("measurement_name", "STRING"),
    ("characteristic", "STRING"),
    ("uut_pin", "STRING"),
)


def inputs_measurements_catalog_select(inputs_src: str, measurements_src: str) -> str:
    """Distinct (input_name, measurement_name) co-occurrence — the join body
    of testerkit-server's ``parametric_service.build_cooccurring_pairs_sql``,
    moved here per plan-ingest-derivation.md §1.2 ("per-run decomposable
    because the join key includes run_id, so the org-wide DISTINCT equals
    the union of the per-run DISTINCTs"). Same join predicate as that
    function plus `vector_retry`: `(run_id, step_path, step_retry, COALESCE(vector_index, -1),
    COALESCE(vector_outer_index, -1), vector_retry)`, so two attempts of a retried vector are two
    carrier rows; no value filters ("missing is valid"
    — co-occurrence answers "did they ever share a carrier row", not "did
    they both have a value"). The measurement side carries the full identity
    (step + name + characteristic ID + pin, docs/48 D28). ``inputs_src`` is
    expected to already be the INPUTS projection
    (`measurement_projection.inputs_projection_select`'s output) — no ``role``
    column/filter needed, docs/44 §1: the source IS inputs."""
    return f"""
        SELECT DISTINCT L.name AS input_name, M.step_path AS step_path,
            {mp.identity_target_expr("M.")} AS step_target,
            M.measurement_name AS measurement_name,
            M.characteristic AS characteristic, M.uut_pin AS uut_pin
        FROM ({inputs_src}) AS L
        JOIN ({measurements_src}) AS M
            ON L.run_id = M.run_id
           AND L.step_path = M.step_path
           AND L.step_target IS NOT DISTINCT FROM M.step_target
           AND L.step_retry = M.step_retry
           AND COALESCE(L.vector_index, -1) = COALESCE(M.vector_index, -1)
           AND COALESCE(L.vector_outer_index, -1) = COALESCE(M.vector_outer_index, -1)
           AND L.vector_retry IS NOT DISTINCT FROM M.vector_retry"""


# --------------------------------------------------------------------------- #
# Measurement summaries and input sets — docs/48 D28. Built over the     #
# per-attempt at-rest rows (`measurements_at_rest`).                          #
# --------------------------------------------------------------------------- #

Dialect = Literal["duckdb", "bigquery"]

# The measurement identity: step + name + characteristic ID + pin (docs/48 D28). A step is its
# path and, without a sequence, its target (`mp.identity_target_expr`): tests of one name in
# different files are different steps.
_IDENTITY_COLUMNS: tuple[str, ...] = (
    "step_path",
    "step_target",
    "measurement_name",
    "characteristic",
    "uut_pin",
)
# The summary key after the identity and the input-set code: scope (part, station, phase,
# sequence), outcome, attempt (final | retried), and the limit set. The limits stay FLOAT64
# columns, so grouping on them is lossless (no rounded string key).
_SUMMARY_KEY_TAIL: tuple[str, ...] = (
    "uut_part_number",
    "station_hostname",
    "station_definition",
    "test_phase",
    "run_rehearsal",
    "sequence_id",
    "measurement_outcome",
    "attempt",
    "limit_low",
    "limit_high",
    "limit_comparator",
)
_SUMMARY_STAT_COLUMNS: tuple[str, ...] = ("row_count", "n", "mean", "m2", "vmin", "vmax")

# `row_count` counts every row of the cell, including NULL and NaN values; `n`, `mean`, `m2`,
# `vmin`, `vmax` cover only the values that can be drawn, so `row_count - n` is the number of
# rows without one. The column is not `rows`, which BigQuery reserves.
MEASUREMENTS_RUN_SUMMARY_COLUMNS: tuple[tuple[str, str], ...] = (
    ("run_id", "STRING"),
    ("day", "DATE"),
    ("step_path", "STRING"),
    ("step_target", "STRING"),
    ("measurement_name", "STRING"),
    ("characteristic", "STRING"),
    ("uut_pin", "STRING"),
    ("input_set_code", "STRING"),
    ("uut_part_number", "STRING"),
    ("station_hostname", "STRING"),
    ("station_definition", "STRING"),
    ("test_phase", "STRING"),
    ("run_rehearsal", "BOOL"),
    ("sequence_id", "STRING"),
    ("measurement_outcome", "STRING"),
    ("attempt", "STRING"),
    ("limit_low", "FLOAT64"),
    ("limit_high", "FLOAT64"),
    ("limit_comparator", "STRING"),
    ("measurement_unit", "STRING"),
    ("row_count", "INTEGER"),
    ("n", "INTEGER"),
    ("mean", "FLOAT64"),
    ("m2", "FLOAT64"),
    ("vmin", "FLOAT64"),
    ("vmax", "FLOAT64"),
)
# One row per station day (the local date of `run_started_at` at the run's recorded offset)
# and key: the per-run rows folded across runs.
MEASUREMENTS_DAY_SUMMARY_COLUMNS: tuple[tuple[str, str], ...] = tuple(
    column for column in MEASUREMENTS_RUN_SUMMARY_COLUMNS if column[0] != "run_id"
)
# One row per key over a window of days: the day rows folded across days.
MEASUREMENTS_CELLS_COLUMNS: tuple[tuple[str, str], ...] = tuple(
    column for column in MEASUREMENTS_DAY_SUMMARY_COLUMNS if column[0] != "day"
)
_DAY_KEY: tuple[str, ...] = ("day", *_IDENTITY_COLUMNS, "input_set_code", *_SUMMARY_KEY_TAIL)
_CELL_KEY: tuple[str, ...] = tuple(column for column in _DAY_KEY if column != "day")
_RUN_KEY: tuple[str, ...] = ("run_id", *_DAY_KEY)

INPUT_SETS_CATALOG_COLUMNS: tuple[tuple[str, str], ...] = (
    ("step_path", "STRING"),
    ("step_target", "STRING"),
    ("measurement_name", "STRING"),
    ("characteristic", "STRING"),
    ("uut_pin", "STRING"),
    ("input_set_code", "STRING"),
    ("input_set", "STRING"),
)

MEASUREMENT_COMBINATIONS_CATALOG_COLUMNS: tuple[tuple[str, str], ...] = (
    ("step_path", "STRING"),
    ("step_target", "STRING"),
    ("measurement_name", "STRING"),
    ("characteristic", "STRING"),
    ("uut_pin", "STRING"),
    ("uut_part_number", "STRING"),
    ("station_hostname", "STRING"),
    ("station_definition", "STRING"),
)

STATION_DAYS_CATALOG_COLUMNS: tuple[tuple[str, str], ...] = (
    ("uut_part_number", "STRING"),
    ("station_hostname", "STRING"),
    ("station_definition", "STRING"),
    ("day", "DATE"),
    ("station_utc_offset_minutes", "INTEGER"),
    ("station_timezone", "STRING"),
)


def input_set_text_expr(inputs: str) -> str:
    """The canonical text of an input set: `inputs` (a nested list of input entries) as JSON.

    Ten fields of each entry (the twelve of `MEASUREMENT_INPUT_ENTRY_COLUMNS` minus `ordinal`
    and `index`), entries sorted by `name` then `uut_pin`. `-0.0` is `0.0`, NaN and infinity are
    the words `"NaN"`, `"Infinity"` and `"-Infinity"`, and a timestamp is its UTC text, so equal
    sets give equal text whatever the session's time zone. DuckDB dialect (the per-run builders
    run in DuckDB)."""
    return (
        f"CAST(to_json(list_sort(list_transform({inputs}, lambda e: {{"
        "'name': e.name, 'uut_pin': e.uut_pin, 'value_type': e.value_type, "
        "'value_int': e.value_int, "
        "'value_float': CASE "
        "WHEN e.value_float IS NULL OR isfinite(e.value_float) "
        "THEN to_json(CAST(e.value_float AS DOUBLE) + 0.0) "
        "WHEN isnan(e.value_float) THEN to_json('NaN') "
        "WHEN e.value_float > 0 THEN to_json('Infinity') "
        "ELSE to_json('-Infinity') END, "
        "'value_bool': e.value_bool, 'value_str': e.value_str, "
        "'value_datetime': strftime(timezone('UTC', e.value_datetime), "
        "'%Y-%m-%dT%H:%M:%S.%fZ'), "
        "'value_json': e.value_json, 'unit': e.unit}))) AS VARCHAR)"
    )


def input_set_code_expr(text_expr: str) -> str:
    """The short code of an input set: the first 16 hex digits of the MD5 of its canonical
    text (:func:`input_set_text_expr`). The summary carries the code; the input-sets catalog
    holds the full set.

    A code is saved in bookmarks and links, so the same conditions keep the code that 0.7 gave
    them: the text is hashed with the field names and `value_type` words of 0.7. This is the one
    place that writes them; change nothing here without changing every saved code."""
    old = text_expr
    for name, old_name in (
        ("value_float", "value_double"),
        ("value_str", "value_text"),
        ("value_datetime", "value_timestamp"),
    ):
        # Only a key is followed by a bare quote and colon; inside a string the quote is escaped.
        old = f"""replace({old}, '"{name}":', '"{old_name}":')"""
    scalar = """'"value_type":"(float|int|bool|str|datetime)"'"""
    old = f"""regexp_replace({old}, {scalar}, '"value_type":"scalar:\\1"', 'g')"""
    of_one_type = """'"value_type":"list\\[[^"]*"'"""
    old = f"""regexp_replace({old}, {of_one_type}, '"value_type":"list"', 'g')"""
    return f"substr(md5({old}), 1, 16)"


def station_local_expr(started_at: str, offset_minutes: str, dialect: Dialect = "duckdb") -> str:
    """The station's local wall-clock time of a run's start: the UTC instant `started_at`
    shifted by the run's recorded `offset_minutes` (east of UTC; UTC when NULL). A naive
    timestamp, computed on the instant itself, so it never depends on the session time zone.

    Zone-safe only when `started_at` is stored with a time zone (TIMESTAMPTZ): on a naive
    TIMESTAMP, `timezone('UTC', x)` yields a TIMESTAMPTZ and the cast follows the session zone."""
    shift = f"INTERVAL COALESCE({offset_minutes}, 0) MINUTE"
    if dialect == "bigquery":
        return f"TIMESTAMP_ADD({started_at}, {shift})"
    return f"(timezone('UTC', {started_at}) + INTERVAL (COALESCE({offset_minutes}, 0)) MINUTE)"


def station_day_expr(started_at: str, offset_minutes: str, dialect: Dialect = "duckdb") -> str:
    """The summary day of a run: the date of :func:`station_local_expr`. The one expression
    every station-day cut uses (per-run summary, raw values, the /metrics buckets) in both
    dialects."""
    return f"CAST({station_local_expr(started_at, offset_minutes, dialect)} AS DATE)"


# A vector attempt is superseded when the same run holds the same point (step, outer vector,
# vector) with a strictly higher (vector_retry, step_retry) among the run's VECTOR rows, so an
# attempt that errored before measuring still supersedes (web/lib/final-attempt.ts). A step-scope
# measurement (no vector) has no vector rows to be ranked against: every such row is final.
# Real ties (equal rank) leave both final.


def _attempt_rank(prefix: str = "") -> str:
    return (
        f"struct_pack(v := COALESCE({prefix}vector_retry, 0), s := COALESCE({prefix}step_retry, 0))"
    )


def carrier_input_set_text_expr() -> str:
    """The input-set text of a raw run row, from its own nested `inputs`; a row with no inputs
    has the empty set `[]`. The index ingest and `measurements_slim` both take their code from
    this text."""
    return f"""COALESCE({input_set_text_expr("inputs")}, '[]')"""


def with_carrier_input_set(source_sql: str) -> str:
    """`source_sql` (raw run rows) plus each row's `input_set_code`, the code the local index
    gives its measurements."""
    return f"""(
        SELECT *, {input_set_code_expr("input_set")} AS input_set_code
        FROM (SELECT *, {carrier_input_set_text_expr()} AS input_set FROM {source_sql})
    )"""


def with_input_set(rows_sql: str) -> str:
    """`rows_sql` (per-attempt measurement rows with a nested `inputs` list: the
    `measurements_at_rest` shape) as the rows the summaries read: the nested `inputs` replaced
    by each row's `input_set` text and its `input_set_code`, each computed once."""
    return f"""
        SELECT * EXCLUDE (text), text AS input_set,
            {input_set_code_expr("text")} AS input_set_code
        FROM (
            SELECT * EXCLUDE (inputs), {input_set_text_expr("inputs")} AS text
            FROM ({rows_sql})
        )"""


def vector_attempts_select(source_sql: str) -> str:
    """One run's vector records (`run_id, step_path, step_target, step_retry,
    vector_outer_index, vector_index, vector_retry`) over its Parquet: the attempts the summary
    ranks against."""
    return f"SELECT * FROM ({mp.vectors_projection_select(source_sql)})"


def measurements_run_summary_over(rows_sql: str, vectors_sql: str) -> str:
    """One run's summary rows over `rows_sql`: per-attempt measurement rows that carry their
    `input_set` text and `input_set_code` (see :func:`with_input_set`; DuckDB), ranked against
    `vectors_sql`, the run's vector records (:func:`vector_attempts_select`). One row per key —
    the measurement identity, the input set (as its short code), station day (see
    :func:`station_day_expr`), part, station, phase, sequence,
    outcome, attempt (`final` or `retried`) and limit set — with the run's `row_count`, `n`,
    `mean`, `m2`, `vmin` and `vmax`. NULL, NaN and infinite values stay out of the statistics.
    `m2` is the sum of squared deviations from the key's mean (two passes, in DOUBLE), so a
    spread beyond ~1e154 gives `+inf` rather than the "VARPOP is out of range" error of
    `var_pop`."""
    key = ", ".join(_RUN_KEY)
    return f"""
        WITH best AS (
            SELECT run_id, step_path, step_target, vector_outer_index, vector_index,
                MAX({_attempt_rank()}) AS best
            FROM ({vectors_sql})
            GROUP BY run_id, step_path, step_target, vector_outer_index, vector_index
        ),
        ranked AS (
            SELECT r.run_id,
                {station_day_expr("r.run_started_at", "r.station_utc_offset_minutes")} AS day,
                r.step_path, {mp.identity_target_expr("r.")} AS step_target,
                r.measurement_name, r.characteristic, r.uut_pin,
                r.input_set_code,
                r.uut_part_number, r.station_hostname,
                NULLIF(r.station_definition, '') AS station_definition, r.test_phase,
                r.run_rehearsal, r.sequence_id, r.measurement_outcome,
                CASE WHEN b.best IS NOT NULL AND {_attempt_rank("r.")} < b.best
                    THEN 'retried' ELSE 'final' END AS attempt,
                r.limit_low, r.limit_high, r.limit_comparator, r.measurement_unit,
                CASE WHEN r.measurement_value IS NULL OR isnan(r.measurement_value)
                        OR isinf(r.measurement_value)
                    THEN NULL ELSE r.measurement_value END AS v
            FROM ({rows_sql}) AS r
            LEFT JOIN best AS b
                ON b.run_id = r.run_id AND b.step_path = r.step_path
               AND b.step_target IS NOT DISTINCT FROM r.step_target
               AND b.vector_outer_index IS NOT DISTINCT FROM r.vector_outer_index
               AND b.vector_index IS NOT DISTINCT FROM r.vector_index
        ),
        centered AS (
            SELECT *, AVG(v) OVER (PARTITION BY {key}) AS key_mean
            FROM ranked
        )
        SELECT {key}, ANY_VALUE(measurement_unit) AS measurement_unit,
            CAST(COUNT(*) AS BIGINT) AS row_count, CAST(COUNT(v) AS BIGINT) AS n,
            AVG(v) AS mean,
            SUM((v - key_mean) * (v - key_mean)) AS m2,
            MIN(v) AS vmin, MAX(v) AS vmax
        FROM centered
        GROUP BY {key}"""


def measurements_run_summary_select(source_sql: str) -> str:
    """The `measurements_run_summary` model over one run's Parquet: the per-run rows the cloud
    stages and folds into its day table (docs/48 D28)."""
    return measurements_run_summary_over(
        with_input_set(measurements_at_rest_select(source_sql)),
        vector_attempts_select(source_sql),
    )


def input_sets_catalog_over(rows_sql: str) -> str:
    """Distinct input sets over per-attempt measurement rows that carry their `input_set`
    text and `input_set_code` (see :func:`with_input_set`): for each measurement identity, the
    short code and the full canonical set. A count-free set union."""
    return f"""
        SELECT DISTINCT step_path, {mp.identity_target_expr()} AS step_target,
            measurement_name, characteristic, uut_pin, input_set_code, input_set
        FROM ({rows_sql})"""


def input_sets_catalog_select(source_sql: str) -> str:
    """Distinct (measurement identity, input set) — serves the input-set picker
    (docs/48 D28). Count-free."""
    return input_sets_catalog_over(with_input_set(measurements_at_rest_select(source_sql)))


def measurement_combinations_catalog_over(rows_sql: str) -> str:
    """Distinct (measurement identity, part, station) over measurement rows that carry those
    columns (the projection or any shape built on it). Count-free."""
    return (
        f"SELECT DISTINCT step_path, {mp.identity_target_expr()} AS step_target, "
        "measurement_name, characteristic, uut_pin, "
        "uut_part_number, station_hostname, "
        f"NULLIF(station_definition, '') AS station_definition FROM ({rows_sql})"
    )


def measurement_combinations_catalog_select(source_sql: str) -> str:
    """Distinct (measurement identity, part, station) — serves the part- and station-filtered
    measurement picker without scanning measurement rows (docs/48 D28). Count-free."""
    return measurement_combinations_catalog_over(mp.measurements_projection_select(source_sql))


def station_days_catalog_select(source_sql: str) -> str:
    """Distinct (part, station, station day, UTC offset, zone name) of the runs in `source_sql`
    (one run's Parquet in the derive): the station days the day-axis label is worked out from
    (docs/48 D28). The day is :func:`station_day_expr`, the cut every station-day read uses.
    Count-free."""
    day = station_day_expr("started_at", "station_utc_offset_minutes")
    return (
        "SELECT DISTINCT uut_part_number, station_hostname, "
        "NULLIF(station_definition, '') AS station_definition, "
        f"{day} AS day, "
        "station_utc_offset_minutes, station_timezone "
        f"FROM ({runs_select(source_sql, config_hash=False)}) WHERE started_at IS NOT NULL"
    )


_IDENT_PATTERN = re.compile(r"^[A-Za-z0-9_.\-]+$")


def _table_ref(name: str, dialect: Dialect, *, what: str) -> str:
    if not _IDENT_PATTERN.match(name):
        raise ValueError(f"{what} {name!r} is not a plain table name")
    return f"`{name}`" if dialect == "bigquery" else name


def _string_literal(value: str, dialect: Dialect) -> str:
    if dialect == "bigquery":
        return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"
    return "'" + value.replace("'", "''") + "'"


def _nullable_literal(value: str | None, dialect: Dialect) -> str:
    return "NULL" if value is None else _string_literal(value, dialect)


def _nullable_double(value: float | None) -> str:
    # A quoted literal parses straight to DOUBLE (exact round trip, incl. inf); a bare
    # number parses as DECIMAL first and can land one ulp off for 16-17 digit values.
    return "NULL" if value is None else f"CAST('{value!r}' AS DOUBLE)"


def _date_literal(value: date) -> str:
    return f"DATE '{value.isoformat()}'"


def _fold_select(source_sql: str, key: tuple[str, ...], dialect: Dialect) -> str:
    """Fold `source_sql` (a table name or a parenthesized subquery) into one row per `key`,
    exactly. Its rows already carry `row_count, n, mean, m2, vmin, vmax` (per-run rows, day
    rows, or a union of both).

    `n`, `row_count`, `vmin` and `vmax` combine directly; the mean is Σn·mean / N; and
    `m2 = Σ(m2ᵢ + nᵢ·(meanᵢ − mean)²)` (the pairwise merge of Chan et al., k ways), so no sum
    of squares is ever stored. Group by only, never a window: BigQuery rejects a FLOAT64
    partition, and the limit columns are FLOAT64."""
    keys = ", ".join(key)
    integer = "INT64" if dialect == "bigquery" else "BIGINT"
    if dialect == "bigquery":
        parts = "ARRAY_AGG(STRUCT(n AS n, mean AS mean, m2 AS m2))"
        m2_sum = "(SELECT SUM(p.m2 + p.n * POW(p.mean - g.mean, 2)) FROM UNNEST(g.parts) AS p)"
    else:
        parts = "list(struct_pack(n := n, mean := mean, m2 := m2))"
        m2_sum = "list_sum(list_transform(g.parts, lambda p: p.m2 + p.n * pow(p.mean - g.mean, 2)))"
    return f"""
        WITH g AS (
            SELECT {keys}, ANY_VALUE(measurement_unit) AS measurement_unit,
                CAST(SUM(row_count) AS {integer}) AS row_count,
                CAST(SUM(n) AS {integer}) AS n,
                CASE WHEN SUM(n) > 0 THEN SUM(n * mean) / SUM(n) END AS mean,
                MIN(vmin) AS vmin, MAX(vmax) AS vmax, {parts} AS parts
            FROM {source_sql} AS s
            GROUP BY {keys}
        )
        SELECT {keys}, measurement_unit, row_count, n, mean,
            CASE WHEN n > 0 THEN {m2_sum} END AS m2, vmin, vmax
        FROM g AS g"""


def measurements_day_summary_select(source_sql: str, dialect: Dialect = "duckdb") -> str:
    """The `measurements_day_summary` model: `source_sql` (a relation of per-run summary rows,
    or of day rows unioned with new per-run rows) folded to one row per key and station day
    (docs/48 D28)."""
    return _fold_select(source_sql, _DAY_KEY, dialect)


def measurements_cells_fold_select(source_sql: str, dialect: Dialect = "duckdb") -> str:
    """Day rows folded across days: one row per key, the cell a window of days draws."""
    return _fold_select(source_sql, _CELL_KEY, dialect)


def _day_summary_fingerprint_select(source_sql: str) -> str:
    """Both dialects of the day fold, for the model's fingerprint: the cloud's day table is
    built by the BigQuery fold, the local view by the DuckDB one, and a change to either must
    move the fingerprint."""
    return (
        measurements_day_summary_select(source_sql, "duckdb")
        + "\n--bigquery--\n"
        + measurements_day_summary_select(source_sql, "bigquery")
    )


def _checked_pairs(pairs: Sequence[tuple[str, date]]) -> list[tuple[str, date]]:
    """The distinct (org, day) pairs in a fixed order; an empty list or a repeated pair is an
    error (either gives a wrong or rejected statement)."""
    if not pairs:
        raise ValueError("the day fold needs at least one (org, day) pair")
    ordered = sorted(pairs)
    if len(set(ordered)) != len(ordered):
        raise ValueError("the day fold takes each (org, day) pair once: duplicate pair in the list")
    return ordered


def _day_fold_scope(pairs: Sequence[tuple[str, date]], column_prefix: str = "") -> str:
    """The one scope text of the combined fold, for the pairs `pairs`: a stand-alone
    `day IN (...)` (the partition column alone, which prunes partitions), `org_id IN (...)` (the
    first cluster column), and the exact (org, day) pairs, so org-days that got no new rows are
    never touched. Used three times by the MERGE: the existing-rows branch, the staged branch and,
    with `column_prefix` (the target alias), the delete predicate. BigQuery literals."""
    ordered = _checked_pairs(pairs)
    days = ", ".join(_date_literal(day) for day in sorted({day for _, day in ordered}))
    orgs = ", ".join(_string_literal(org, "bigquery") for org in sorted({o for o, _ in ordered}))
    exact = " OR ".join(
        f"({column_prefix}org_id = {_string_literal(org, 'bigquery')} "
        f"AND {column_prefix}day = {_date_literal(day)})"
        for org, day in ordered
    )
    return f"{column_prefix}day IN ({days}) AND {column_prefix}org_id IN ({orgs}) AND ({exact})"


def _day_fold_select(
    *,
    day_table: str,
    new_rows_sql: str,
    pairs: Sequence[tuple[str, date]],
    dialect: Dialect = "bigquery",
) -> str:
    """The USING query of the combined fold: fold(the day table's rows in scope ∪ the new
    per-run rows of `new_rows_sql` in scope), one row per org, day and key. `dialect` is
    "bigquery" for the statement; "duckdb" runs the same fold in tests."""
    table = _table_ref(day_table, dialect, what="day_table")
    scope = _day_fold_scope(pairs)
    columns = ", ".join(("org_id", *(name for name, _ in MEASUREMENTS_DAY_SUMMARY_COLUMNS)))
    source = (
        f"SELECT {columns} FROM {table} WHERE {scope} "
        f"UNION ALL SELECT {columns} FROM ({new_rows_sql}) AS new_rows WHERE {scope}"
    )
    return _fold_select(f"({source})", ("org_id", *_DAY_KEY), dialect)


def measurements_day_summary_merge_bigquery(
    *, day_table: str, new_rows_sql: str, pairs: Sequence[tuple[str, date]]
) -> str:
    """BigQuery MERGE that replaces the org-days `pairs` of `day_table` with
    fold(their existing day rows ∪ the new per-run rows of `new_rows_sql`), in one statement.
    A single org-day is a list of one.

    A constant-false MERGE: `ON FALSE` matches nothing, so the old org-day rows are deleted by
    `WHEN NOT MATCHED BY SOURCE` and the folded rows inserted by `WHEN NOT MATCHED`, in one
    atomic statement. `pairs` are distinct (org, day) pairs (an empty list or a duplicate is a
    ValueError); the caller keeps a statement's pairs to about 2,500 (BigQuery's 1 MB query
    text). Literals carry the scope on every input (a subquery would not prune partitions); see
    :func:`_day_fold_scope`. `new_rows_sql` must expose `org_id` and the per-run summary
    columns. The result of the statement is exact whenever each upload is folded exactly once
    (a deterministic job id per upload is the caller's lock)."""
    table = _table_ref(day_table, "bigquery", what="day_table")
    columns = ", ".join(("org_id", *(name for name, _ in MEASUREMENTS_DAY_SUMMARY_COLUMNS)))
    folded = _day_fold_select(
        day_table=day_table, new_rows_sql=new_rows_sql, pairs=pairs, dialect="bigquery"
    )
    return f"""MERGE {table} AS T
USING ({folded}) AS S
ON FALSE
WHEN NOT MATCHED BY SOURCE AND {_day_fold_scope(pairs, "T.")} THEN DELETE
WHEN NOT MATCHED THEN INSERT ({columns}) VALUES ({columns})"""


class StatsPart(BaseModel):
    """The statistics of one summary row or cell: what a fold merges."""

    model_config = ConfigDict(extra="forbid")

    row_count: int
    n: int
    mean: Number | None = None
    m2: Number | None = None
    vmin: Number | None = None
    vmax: Number | None = None


def merge_stats(parts: Sequence[StatsPart]) -> StatsPart:
    """Merge summary statistics exactly, as the SQL fold does: `n`, `row_count`, `vmin`, `vmax`
    directly, `mean = Σn·mean / N`, `m2 = Σ(m2ᵢ + nᵢ·(meanᵢ − mean)²)`. Parts without values
    (`n == 0`) add only to `row_count`."""
    valued = [p for p in parts if p.n > 0 and p.mean is not None]
    row_count = sum(p.row_count for p in parts)
    total = sum(p.n for p in valued)
    if total == 0:
        return StatsPart(row_count=row_count, n=0)
    mean = sum(p.n * (p.mean or 0.0) for p in valued) / total
    m2 = sum((p.m2 or 0.0) + p.n * ((p.mean or 0.0) - mean) ** 2 for p in valued)
    return StatsPart(
        row_count=row_count,
        n=total,
        mean=mean,
        m2=m2,
        vmin=min(p.vmin for p in valued if p.vmin is not None),
        vmax=max(p.vmax for p in valued if p.vmax is not None),
    )


class InputSetCellsRequest(BaseModel):
    """Which cells to read: one measurement identity over a window of station days (`since` and
    `until` are the stations' local dates, not converted), optionally
    narrowed to a part, station, a list of phases (a cell folded across phases drills down
    with exactly those phases; an empty list or none is every phase) and a sequence. Final
    attempts only unless `include_retried`. `input_set_codes` keeps only those input sets (their
    `input_set_code`) in the cells and in the day rows; none or an empty list is every input
    set."""

    model_config = ConfigDict(extra="forbid")

    step_path: str = Field(
        description="Path of the step that has the measurement, such as `rail/check`."
    )
    step_target: str | None = Field(
        default=None,
        description=(
            "Only the test of this file and function, as a row's `step_target` names it; "
            "left out, every test of the step."
        ),
    )
    measurement_name: str = Field(description="Name of the measurement.")
    characteristic: str | None = Field(
        default=None,
        description=("Characteristic of the measurement; left out, only measurements without one."),
    )
    uut_pin: str | None = Field(
        default=None, description="Pin of the measurement; left out, only measurements without one."
    )
    since: date = Field(
        description="First day of the period, `YYYY-MM-DD`, in the local time of each station."
    )
    until: date | None = Field(
        default=None,
        description=(
            "Last day of the period, `YYYY-MM-DD`, in the local time of each station; "
            "left out, up to now."
        ),
    )
    uut_part_number: str | None = Field(default=None, description="Only this part number.")
    station_hostname: str | None = Field(
        default=None, description="Only the computer with this name."
    )
    station_definition: str | None = Field(
        default=None, description="Only this station definition, by its file name without `.yaml`."
    )
    test_phase: list[str] | None = Field(
        default=None, description="Only these phases; left out, all phases."
    )
    sequence_id: str | None = Field(default=None, description="Only this sequence.")
    input_set_codes: list[str] | None = Field(
        default=None, description="Only these input sets, by their `input_set_code`."
    )
    include_retried: bool = Field(
        default=False, description="Also gives the attempts that a retry replaced."
    )


class InputSetCellsBatchRequest(BaseModel):
    """Several cells requests in one call (`POST /metrics/input-set-cells/batch`): each entry is
    exactly the single route's request, `input_set_codes` per entry."""

    model_config = ConfigDict(extra="forbid")

    requests: list[InputSetCellsRequest] = Field(
        description="Requests that are answered together, in this order."
    )


# The chart limits (docs/48 D26, D28 P3a). One home for both the local and the cloud route; the
# settings are read at call time, and both apps check them at startup.
CELL_LIMIT_ENV = "TESTERKIT_MEASUREMENTS_CELL_LIMIT"
# Past this many cells a chart asks to narrow instead of drawing a partial one. 5,000 is what a
# browser draws in about 0.14 s (the P0 gate, 2026-11-19); more is slower than it is readable.
CELL_LIMIT_DEFAULT = 5000
TREND_LIMIT_ENV = "TESTERKIT_MEASUREMENTS_TREND_LIMIT"
# A trend draws at most this many input sets (one line each). Ten stay readable, and it bounds
# the sets (not the rows: a day row is one per input set x part x station x phase x sequence x
# outcome x attempt x limit set x day).
TREND_LIMIT_DEFAULT = 10
BATCH_LIMIT_ENV = "TESTERKIT_MEASUREMENTS_BATCH_LIMIT"
# A batch request holds at most this many cells requests. Measured on the cloud's generated
# BigQuery statement (one UNION ALL branch per request, `batch_cells_sql`): about 1.8 KB for a
# typical request (short step path, up to 10 input sets) and 2.4 KB for a worst realistic one
# (a 200-character step path, four phases, ten input sets, every filter set). 150 of the worst
# are about 360 KB, 2.9x under BigQuery's 1 MB query-text limit (150 typical ones, 3.9x).
BATCH_LIMIT_DEFAULT = 150


def _limit_setting(env: str, default: int) -> int:
    raw = os.environ.get(env, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        value = 0
    if value < 1:
        raise ValueError(f"{env} must be a whole number of at least 1, got {raw!r}")
    return value


def cell_limit() -> int:
    """The most cells one cells request may return: `TESTERKIT_MEASUREMENTS_CELL_LIMIT`, else
    :data:`CELL_LIMIT_DEFAULT`."""
    return _limit_setting(CELL_LIMIT_ENV, CELL_LIMIT_DEFAULT)


def trend_limit() -> int:
    """The most input sets one per-day (trend) request may name:
    `TESTERKIT_MEASUREMENTS_TREND_LIMIT`, else :data:`TREND_LIMIT_DEFAULT`."""
    return _limit_setting(TREND_LIMIT_ENV, TREND_LIMIT_DEFAULT)


def batch_limit() -> int:
    """The most cells requests one batch call may hold: `TESTERKIT_MEASUREMENTS_BATCH_LIMIT`,
    else :data:`BATCH_LIMIT_DEFAULT`."""
    return _limit_setting(BATCH_LIMIT_ENV, BATCH_LIMIT_DEFAULT)


def _refusal(path: Sequence[str], message: str) -> dict[str, Any]:
    """The 422 `request-not-valid` problem body naming one field (the same on the local and
    the cloud routes, and the MCP tools' error result)."""
    prefix = None if path else "Request not valid"
    return RequestNotValidResponse.from_errors([(path, message)], detail_prefix=prefix).model_dump(
        mode="json"
    )


_NARROW = (
    "Narrow it with input_set_codes (the measurement's input sets, from the input-sets list), "
    "a part, a station, a phase or a shorter window."
)


def cells_limit_refusal(count: int, path: Sequence[str] = ()) -> dict[str, Any] | None:
    """The refusal when `count` cells (or, for the per-day route, day rows) are more than
    :func:`cell_limit`, else none. The answer is never cut to the limit. `path` names the
    request in a batch. The message does not give `count`, so a cloud route that stops reading
    one row past the limit answers with the same body."""
    limit = cell_limit()
    if count <= limit:
        return None
    return _refusal(
        path,
        f"the request matches more than {limit:,} rows, the most one request returns. {_NARROW}",
    )


def trend_codes_refusal(
    input_set_codes: list[str] | None, path: Sequence[str] = ("input_set_codes",)
) -> dict[str, Any] | None:
    """The refusal unless a per-day request names 1 to :func:`trend_limit` input sets."""
    limit = trend_limit()
    count = len(input_set_codes or [])
    if 1 <= count <= limit:
        return None
    return _refusal(
        path,
        f"a trend names 1 to {limit} input sets; this request names {count}. Pass "
        "input_set_codes from the measurement's input-sets list.",
    )


def batch_limit_refusal(count: int) -> dict[str, Any] | None:
    """The refusal when a batch holds more than :func:`batch_limit` requests, else none."""
    limit = batch_limit()
    if count <= limit:
        return None
    return _refusal(
        ("requests",),
        f"a batch holds at most {limit:,} requests; this one holds {count:,}. "
        "Split it into several batch calls.",
    )


def _phase_in(column: str, phases: list[str], dialect: Dialect) -> str:
    return f"{column} IN ({', '.join(_string_literal(p, dialect) for p in phases)})"


class MeasurementIdentity(BaseModel):
    """One measurement identity: step, name, characteristic ID and UUT pin. `characteristic`
    and `uut_pin` match exactly (none matches a measurement that has none)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    step_path: str = Field(
        description="Path of the step that has the measurement, such as `rail/check`."
    )
    step_target: str | None = Field(
        default=None,
        description=(
            "Only the test of this file and function, as a row's `step_target` names it; "
            "left out, every test of the step."
        ),
    )
    measurement_name: str = Field(description="Name of the measurement.")
    characteristic: str | None = Field(
        default=None,
        description=("Characteristic of the measurement; left out, only measurements without one."),
    )
    uut_pin: str | None = Field(
        default=None, description="Pin of the measurement; left out, only measurements without one."
    )


def input_sets_for_identity_select(identity: MeasurementIdentity, source_table: str) -> str:
    """The input sets of one measurement identity, from `source_table` (the local
    `input_sets_catalog` view)."""
    table = _table_ref(source_table, "duckdb", what="source_table")
    return f"""
        SELECT step_path, step_target, measurement_name, characteristic, uut_pin,
            input_set_code, input_set
        FROM {table}
        WHERE step_path = {_string_literal(identity.step_path, "duckdb")}
          AND measurement_name = {_string_literal(identity.measurement_name, "duckdb")}
          AND characteristic IS NOT DISTINCT FROM
              {_nullable_literal(identity.characteristic, "duckdb")}
          AND uut_pin IS NOT DISTINCT FROM {_nullable_literal(identity.uut_pin, "duckdb")}
          {_target_clause(identity.step_target, "duckdb")}
        ORDER BY step_target, input_set_code"""


def _target_clause(step_target: str | None, dialect: Dialect) -> str:
    """The clause that keeps one test's rows, over a shape whose `step_target` is the identity
    one; nothing when the request names no target."""
    if step_target is None:
        return ""
    return f"AND step_target = {_string_literal(step_target, dialect)}"


def local_measurement_combinations_select(
    *,
    part: str | None,
    station: str | None,
    measurements: str,
    runs: str,
    station_definition: str | None = None,
) -> str:
    """The measurement identities seen on a part and station, narrowed to `part` and
    `station` when given, over the local index's own tables (the rows the summaries read)."""
    narrowed = [
        f"{column} = {_string_literal(value, 'duckdb')}"
        for column, value in (
            ("uut_part_number", part),
            ("station_hostname", station),
            ("station_definition", station_definition),
        )
        if value is not None
    ]
    where = f" WHERE {' AND '.join(narrowed)}" if narrowed else ""
    rows = local_measurement_rows_select(measurements=measurements, runs=runs)
    return (
        "SELECT * FROM ("
        + measurement_combinations_catalog_over(rows)
        + f"){where} ORDER BY step_path, step_target, measurement_name, characteristic, uut_pin, "
        "uut_part_number, station_hostname, station_definition"
    )


def _cells_source(
    request: InputSetCellsRequest, source_table: str, dialect: Dialect, org_id: str | None = None
) -> str:
    """The day rows of `source_table` that `request` names (and, given `org_id`, that one
    org's), as a parenthesized subquery."""
    table = _table_ref(source_table, dialect, what="source_table")
    where = [
        f"step_path = {_string_literal(request.step_path, dialect)}",
        f"measurement_name = {_string_literal(request.measurement_name, dialect)}",
        f"characteristic IS NOT DISTINCT FROM {_nullable_literal(request.characteristic, dialect)}",
        f"uut_pin IS NOT DISTINCT FROM {_nullable_literal(request.uut_pin, dialect)}",
        f"day >= {_date_literal(request.since)}",
    ]
    if org_id is not None:
        where.append(f"org_id = {_string_literal(org_id, dialect)}")
    if request.step_target is not None:
        where.append(f"step_target = {_string_literal(request.step_target, dialect)}")
    if request.until is not None:
        where.append(f"day <= {_date_literal(request.until)}")
    for column in ("uut_part_number", "station_hostname", "station_definition"):
        value = getattr(request, column)
        if value is not None:
            where.append(f"{column} = {_string_literal(value, dialect)}")
    where.append(counts_sql(None))
    if request.test_phase:
        where.append(_phase_in("test_phase", request.test_phase, dialect))
    if request.sequence_id is not None:
        where.append(f"sequence_id = {_string_literal(request.sequence_id, dialect)}")
    if request.input_set_codes:
        codes = ", ".join(_string_literal(code, dialect) for code in request.input_set_codes)
        where.append(f"input_set_code IN ({codes})")
    if not request.include_retried:
        where.append("attempt = 'final'")
    return f"(SELECT * FROM {table} WHERE {' AND '.join(where)})"


def input_set_cells_select(
    request: InputSetCellsRequest,
    source_table: str,
    *,
    dialect: Dialect = "duckdb",
    org_id: str | None = None,
) -> str:
    """The cell query: `source_table` (day rows: the local `measurements_day_summary` view, or
    the cloud day table) filtered by `request` and folded across days into one row per cell.
    Values are literals, so the date filter prunes a day-partitioned table. `org_id` (the
    multi-tenant cloud day table) adds `org_id = '…'` to the filters; none (local) leaves the
    SQL as it was."""
    return measurements_cells_fold_select(
        _cells_source(request, source_table, dialect, org_id), dialect
    )


def input_set_days_select(
    request: InputSetCellsRequest,
    source_table: str,
    *,
    dialect: Dialect = "duckdb",
    org_id: str | None = None,
) -> str:
    """The per-day query: the day rows `input_set_cells_select` folds, unfolded, ordered by
    day (the same filters as the cells query, `org_id` included)."""
    order = "day, step_target, input_set_code, uut_part_number, station_hostname"
    order += ", station_definition, test_phase, sequence_id"
    order += ", attempt"
    order += ", measurement_outcome, limit_low, limit_high, limit_comparator"
    return f"SELECT * FROM {_cells_source(request, source_table, dialect, org_id)} ORDER BY {order}"


class InputSetValuesRequest(InputSetCellsRequest):
    """Which raw values to read: the cells request plus one input set (its `input_set_code`),
    over the whole window or, with `day`, one station day of it. `include` names input and output
    fields (role and name) whose value on each row's vector comes back beside the measurement.

    A cell's other key fields narrow the rows to exactly that cell's: `measurement_outcome`
    and its limit set. Naming any of `limit_low`, `limit_high` or
    `limit_comparator` (a null counts as named) matches all three exactly, NULL-safe: a
    cell with no upper limit is `limit_high: null`, a cell with no limits names all three as
    null. Naming none leaves the limit set unfiltered. The cell's attempt is
    `include_retried` (final attempts only, by default) and each row says which it is.

    Or give `cell`, a row of the cells call exactly as it returned it: every key field of the
    cell (part, station, phase, sequence, outcome, attempt, limit set) is then matched exactly, null
    matching null, and only that attempt's rows come back. `cell` replaces the separate
    filters above, so naming any of them with it is an error, and its identity fields
    (`step_path`, `measurement_name`, `characteristic`, `uut_pin`, `input_set_code`) must
    equal the request's."""

    input_set_code: str = Field(
        description="Input set whose readings are wanted, by its `input_set_code`."
    )
    day: date | None = Field(default=None, description="Only this day of the period, `YYYY-MM-DD`.")
    include: list[FieldRef] | None = Field(
        default=None, description="Inputs and outputs that are added to each reading."
    )
    measurement_outcome: Annotated[str, one_of(Outcome)] | None = Field(
        default=None, description="Only readings with this result."
    )
    limit_low: float | None = Field(
        default=None,
        description=(
            "Only readings that were judged with this lower limit; when any of the three "
            "limit fields is given, one that is left out must be empty in the reading."
        ),
    )
    limit_high: float | None = Field(
        default=None, description="Only readings that were judged with this upper limit."
    )
    limit_comparator: Annotated[str, one_of(Comparator)] | None = Field(
        default=None, description="Only readings that were judged with this comparator."
    )
    cell: InputSetCell | None = Field(
        default=None,
        description=(
            "One entry of the answer of `input-set-cells`, in place of the separate filters."
        ),
    )

    @property
    def filters_limit_set(self) -> bool:
        """Whether the request names a limit set (any of its three fields, null included)."""
        return bool(self.model_fields_set & {"limit_low", "limit_high", "limit_comparator"})

    @model_validator(mode="before")
    @classmethod
    def _outcome_is_renamed(cls, data: Any) -> Any:
        if isinstance(data, dict) and "outcome" in data:
            raise ValueError("`outcome` is now `measurement_outcome`")
        return data

    @model_validator(mode="after")
    def _cell_names_its_station_definition(self) -> InputSetValuesRequest:
        if self.cell is not None and "station_definition" not in self.cell.model_fields_set:
            raise ValueError(
                "`cell` has no `station_definition`: choose the cell again from the answer "
                "of `input-set-cells`"
            )
        return self

    @model_validator(mode="after")
    def _one_input_set_only(self) -> InputSetValuesRequest:
        if self.input_set_codes is not None:
            raise ValueError("input_set_codes is not a drill-down field; name one input_set_code")
        return self

    @model_validator(mode="after")
    def _cell_replaces_the_separate_filters(self) -> InputSetValuesRequest:
        cell = self.cell
        if cell is None:
            return self
        named = [
            name
            for name, given in (
                ("uut_part_number", self.uut_part_number is not None),
                ("station_hostname", self.station_hostname is not None),
                ("station_definition", self.station_definition is not None),
                ("test_phase", self.test_phase is not None),
                ("sequence_id", self.sequence_id is not None),
                ("include_retried", self.include_retried),
                ("measurement_outcome", self.measurement_outcome is not None),
                ("limit_low / limit_high / limit_comparator", self.filters_limit_set),
            )
            if given
        ]
        if named:
            raise ValueError(f"cell is given, so the separate filters must not be: {named}")
        mismatched = [
            name
            for name in (
                "step_path",
                "measurement_name",
                "characteristic",
                "uut_pin",
                "input_set_code",
            )
            if getattr(cell, name) != getattr(self, name)
        ]
        if self.step_target is not None and cell.step_target != self.step_target:
            mismatched.append("step_target")
        if mismatched:
            raise ValueError(f"cell disagrees with the request on {mismatched}")
        return self

    @field_validator("include", mode="before")
    @classmethod
    def _include_entries_known_keys_only(cls, entries: Any) -> Any:
        """Like the rest of the request, an `include` entry rejects an unknown key (the
        shared `FieldRef` would ignore it)."""
        if isinstance(entries, list):
            for entry in entries:
                if isinstance(entry, dict):
                    unknown = sorted(set(entry) - set(FieldRef.model_fields))
                    if unknown:
                        raise ValueError(f"include entry has unknown keys {unknown}: {entry}")
        return entries

    @field_validator("include")
    @classmethod
    def _include_inputs_and_outputs_only(cls, refs: list[FieldRef] | None) -> list[FieldRef] | None:
        for ref in refs or []:
            if ref.role is FieldRole.MEASUREMENT:
                raise ValueError(
                    f"include takes input and output fields; got measurement {ref.name!r}"
                )
        return refs


_PICKED_CARRIER = (
    "run_id, file_path, step_path, step_target, step_retry, vector_outer_index, vector_index, "
    "vector_retry, ordinal"
)


# The `MeasurementRow` columns over `measurements_materialized AS m`, `runs_materialized AS r`,
# `steps_materialized AS st` and `vectors_materialized AS ve`: the same select list as the
# materialized branch of the daemon's `measurements` view (a test holds the two equal), so a
# drill-down reads only its picked rows instead of the whole view.
_MEASUREMENT_ROW_COLUMNS = """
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
            m.ordinal, m."index",
            m.measurement_name, m.measurement_value, m.measurement_outcome,
            m.measurement_unit, m.measured_at,
            m.limit_low, m.limit_high, m.limit_nominal, m.limit_comparator,
            m.characteristic, m.spec_ref, m.uut_pin, m.fixture_connection,
            m.instrument_role, m.instrument_channel"""


def _input_set_picked_ctes(request: InputSetValuesRequest, with_run_id: str | None = None) -> str:
    """The CTEs `best AS (...), picked AS (...)`: `picked` holds the carrier keys of the rows
    of one input set (the identity, set, window, optional day and filters of `request`, final
    attempts unless `request.include_retried`), read from the materialized tables only. `best`
    ranks attempts over just the runs and step that hold the set, not the whole index.
    Rehearsals are left out, except the run `with_run_id` names."""
    key = "run_id, step_path, step_target, vector_outer_index, vector_index"
    on_point = (
        "b.run_id = mm.run_id AND b.step_path = mm.step_path "
        "AND b.step_target IS NOT DISTINCT FROM mm.step_target "
        "AND b.vector_outer_index IS NOT DISTINCT FROM mm.vector_outer_index "
        "AND b.vector_index IS NOT DISTINCT FROM mm.vector_index"
    )
    day_expr = station_day_expr("r.started_at", "r.station_utc_offset_minutes")
    counted = counts_sql(None, "r.run_rehearsal")
    if with_run_id is not None:
        counted = f"({counted} OR r.run_id = {_string_literal(with_run_id, 'duckdb')})"
    where = [
        f"mm.step_path = {_string_literal(request.step_path, 'duckdb')}",
        f"mm.measurement_name = {_string_literal(request.measurement_name, 'duckdb')}",
        "mm.characteristic IS NOT DISTINCT FROM "
        f"{_nullable_literal(request.characteristic, 'duckdb')}",
        f"mm.uut_pin IS NOT DISTINCT FROM {_nullable_literal(request.uut_pin, 'duckdb')}",
        f"mm.input_set_code = {_string_literal(request.input_set_code, 'duckdb')}",
        f"{day_expr} >= {_date_literal(request.since)}",
        counted,
    ]
    if request.step_target is not None:
        where.append(
            f"{mp.identity_target_expr('mm.', 'r.')} = "
            f"{_string_literal(request.step_target, 'duckdb')}"
        )
    if request.until is not None:
        where.append(f"{day_expr} <= {_date_literal(request.until)}")
    if request.day is not None:
        where.append(f"{day_expr} = {_date_literal(request.day)}")
    cell = request.cell
    if cell is not None:
        # every key field of the cell, exactly and NULL-safe
        for column, value in (
            (mp.identity_target_expr("mm.", "r."), cell.step_target),
            ("r.uut_part_number", cell.uut_part_number),
            ("r.station_hostname", cell.station_hostname),
            ("r.station_definition", cell.station_definition),
            ("r.test_phase", cell.test_phase),
            ("r.sequence_id", cell.sequence_id),
            ("mm.measurement_outcome", cell.measurement_outcome),
            ("mm.limit_comparator", cell.limit_comparator),
        ):
            where.append(f"{column} IS NOT DISTINCT FROM {_nullable_literal(value, 'duckdb')}")
        where.append(
            f"mm.limit_low IS NOT DISTINCT FROM {_nullable_double(cell.limit_low)} "
            f"AND mm.limit_high IS NOT DISTINCT FROM {_nullable_double(cell.limit_high)}"
        )
        if cell.attempt == "final":
            where.append(f"(b.best IS NULL OR {_attempt_rank('mm.')} >= b.best)")
        else:
            where.append(f"(b.best IS NOT NULL AND {_attempt_rank('mm.')} < b.best)")
    else:
        for column in ("uut_part_number", "station_hostname", "station_definition"):
            value = getattr(request, column)
            if value is not None:
                where.append(f"r.{column} = {_string_literal(value, 'duckdb')}")
        if request.test_phase:
            where.append(_phase_in("r.test_phase", request.test_phase, "duckdb"))
        if request.sequence_id is not None:
            where.append(f"r.sequence_id = {_string_literal(request.sequence_id, 'duckdb')}")
        if request.measurement_outcome is not None:
            outcome = _string_literal(request.measurement_outcome, "duckdb")
            where.append(f"mm.measurement_outcome = {outcome}")
        if request.filters_limit_set:
            where.append(
                f"mm.limit_low IS NOT DISTINCT FROM {_nullable_double(request.limit_low)} "
                f"AND mm.limit_high IS NOT DISTINCT FROM {_nullable_double(request.limit_high)} "
                "AND mm.limit_comparator IS NOT DISTINCT FROM "
                f"{_nullable_literal(request.limit_comparator, 'duckdb')}"
            )
        if not request.include_retried:
            where.append(f"(b.best IS NULL OR {_attempt_rank('mm.')} >= b.best)")
    set_runs = (
        "SELECT run_id FROM measurements_materialized "
        f"WHERE step_path = {_string_literal(request.step_path, 'duckdb')} "
        f"AND input_set_code = {_string_literal(request.input_set_code, 'duckdb')}"
    )
    return f"""best AS (
            SELECT {key}, MAX({_attempt_rank()}) AS best
            FROM vectors_materialized
            WHERE step_path = {_string_literal(request.step_path, "duckdb")}
                AND run_id IN ({set_runs})
            GROUP BY {key}
        ),
        picked AS (
            SELECT {", ".join("mm." + c for c in _PICKED_CARRIER.split(", "))},
                CASE WHEN b.best IS NOT NULL AND {_attempt_rank("mm.")} < b.best
                    THEN 'retried' ELSE 'final' END AS attempt
            FROM measurements_materialized AS mm
            JOIN runs_materialized AS r ON r.run_id = mm.run_id
            LEFT JOIN best AS b ON {on_point}
            WHERE {" AND ".join(where)}
        )"""


def local_input_set_values_select(
    request: InputSetValuesRequest,
    *,
    extra_select: str = "",
    extra_joins: str = "",
    with_run_id: str | None = None,
) -> str:
    """The raw rows of one input set: the local `measurements` view's rows (the
    `MeasurementRow` shape) for the measurement identity, input set, window and optional day,
    over the ingested index. Final attempts only unless `request.include_retried`, by the rule
    the summaries use (an attempt is superseded by a higher `(vector_retry, step_retry)` of the
    same point among the run's vector records). Finalized rows only, like the cells.
    `extra_select` (a leading-comma column list) and `extra_joins` (LEFT JOINs onto the view
    alias `m`) carry the `request.include` fields, which the caller resolves. `with_run_id` names
    a run whose rows come back even when it is a rehearsal."""
    carrier_on = " AND ".join(
        f"p.{c} IS NOT DISTINCT FROM m.{c}" for c in _PICKED_CARRIER.split(", ")
    )
    return f"""
        WITH {_input_set_picked_ctes(request, with_run_id)}
        SELECT {_MEASUREMENT_ROW_COLUMNS}, p.attempt{extra_select}
        FROM picked AS p
        JOIN measurements_materialized AS m ON {carrier_on}
        LEFT JOIN runs_materialized AS r ON r.run_id = m.run_id
        LEFT JOIN steps_materialized AS st
            ON st.run_id = m.run_id AND st.step_path = m.step_path
            AND st.step_target_key = COALESCE(m.step_target, '')
            AND st.step_retry = m.step_retry
            AND st.vector_outer_index_key = COALESCE(m.vector_outer_index, -1)
        LEFT JOIN vectors_materialized AS ve
            ON ve.run_id = m.run_id AND ve.step_path = m.step_path
            AND ve.step_target_key = COALESCE(m.step_target, '')
            AND ve.step_retry = m.step_retry
            AND ve.vector_outer_index_key = COALESCE(m.vector_outer_index, -1)
            AND ve.vector_index = m.vector_index AND ve.vector_retry = m.vector_retry
        {extra_joins}
        ORDER BY r.started_at, m.run_id, m.step_retry, m.vector_outer_index, m.vector_index,
            m.vector_retry, m.ordinal"""


def local_input_set_include_types_select(
    request: InputSetValuesRequest, *, table: Literal["inputs", "outputs"], name: str
) -> str:
    """The `value_type`s (with row counts) that field `name` holds in `table` on the vectors of
    the rows `request` picks: the scope of one `include` field's type lookup."""
    on_vector = " AND ".join(
        f"t.{c} IS NOT DISTINCT FROM p.{c}"
        for c in (
            "run_id",
            "step_path",
            "step_target",
            "step_retry",
            "vector_outer_index",
            "vector_index",
            "vector_retry",
        )
    )
    return f"""
        WITH {_input_set_picked_ctes(request)}
        SELECT t.value_type, COUNT(*) AS cnt
        FROM {table} AS t
        JOIN picked AS p ON {on_vector}
        WHERE t.name = {_string_literal(name, "duckdb")}
        GROUP BY t.value_type
        ORDER BY t.value_type"""


def local_measurement_rows_select(*, measurements: str, runs: str) -> str:
    """The per-attempt measurement rows the summaries read (carrying `input_set` and
    `input_set_code`) over the local index's own tables: `measurements` ⋈ `runs` for the run
    context. Each row's input set and code are the columns the index stored when it ingested
    the measurement (computed once per carrier there), so the views never recompute them.
    Finalized rows only (the tables are the ingested index)."""
    return f"""
        SELECT m.run_id, r.started_at AS run_started_at, r.station_utc_offset_minutes,
            r.uut_part_number, r.station_hostname, r.station_definition, r.test_phase,
            r.run_rehearsal, r.sequence_id,
            m.step_path, m.step_target, m.step_index, m.step_retry,
            m.vector_index, m.vector_outer_index, m.vector_retry,
            m.measurement_name, m.measurement_value, m.measurement_outcome,
            m.measurement_unit, m.limit_low, m.limit_high, m.limit_comparator,
            m.characteristic, m.uut_pin,
            m.input_set, m.input_set_code
        FROM {measurements} AS m
        LEFT JOIN {runs} AS r ON r.run_id = m.run_id"""


def local_vector_attempts_select(*, vectors: str) -> str:
    """The run's vector records over the local index's own table (`vectors_materialized`):
    the attempts :func:`measurements_run_summary_over` ranks against."""
    return (
        "SELECT run_id, step_path, step_target, step_retry, vector_outer_index, vector_index, "
        "vector_retry "
        f"FROM {vectors}"
    )


# --------------------------------------------------------------------------- #
# Row models (Pydantic) — one class per column tuple above / in                #
# `measurement_projection.py`. Field sets are drift-guarded against their     #
# source column tuples in `tests/test_read_models.py`, not re-derived         #
# dynamically here (explicit fields keep this module's public surface        #
# statically typed for pyright).                                             #
# --------------------------------------------------------------------------- #


class RunRow(BaseModel):
    """One row of :data:`RUNS_COLUMNS` (`runs_select`)."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    file_path: str | None = None
    session_id: str | None = None
    site_index: int | None = None
    site_name: str | None = None
    uut_serial_number: str | None = None
    uut_part_number: str | None = None
    uut_revision: str | None = None
    uut_lot_number: str | None = None
    uut_identity_source: str | None = None
    station_definition: str | None = None
    station_name: str | None = None
    station_hostname: str | None = None
    station_serial_number: str | None = None
    station_manufacturer: str | None = None
    station_model: str | None = None
    station_utc_offset_minutes: int | None = None
    station_timezone: str | None = None
    machine_id: str | None = None
    config_hash: str | None = None
    run_config_uri: str | None = None
    fixture_definition: str | None = None
    fixture_serial_number: str | None = None
    fixture_manufacturer: str | None = None
    fixture_model: str | None = None
    outcome: str | None = None
    message: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    num_measurements: int | None = None
    num_steps: int | None = None
    test_phase: str | None = None
    run_rehearsal: bool | None = None
    sequence_id: str | None = None
    profile_id: str | None = None
    part_definition: str | None = None
    part_name: str | None = None
    part_revision: str | None = None
    station_location: str | None = None
    operator_id: str | None = None
    operator_name: str | None = None
    project_name: str | None = None
    git_commit: str | None = None
    git_branch: str | None = None
    git_remote: str | None = None
    python_version: str | None = None
    testerkit_version: str | None = None
    env_fingerprint: str | None = None
    duration_seconds: float | None = None


class RunSlimRow(BaseModel):
    """One row of :data:`RUNS_SLIM_COLUMNS` (docs/48 D19) — the BigQuery
    `runs` fact table's shape, one row per run."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    uut_serial_number: str | None = None
    outcome: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    test_phase: str | None = None
    run_rehearsal: bool | None = None
    sequence_id: str | None = None
    uut_part_number: str | None = None
    station_hostname: str | None = None
    part_definition: str | None = None
    station_definition: str | None = None
    fixture_definition: str | None = None
    station_utc_offset_minutes: int | None = None


class StepRow(BaseModel):
    """One row of `measurement_projection.STEPS_COLUMNS`."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    file_path: str | None = None
    session_id: str | None = None
    site_index: int | None = None
    site_name: str | None = None
    uut_serial_number: str | None = None
    uut_part_number: str | None = None
    uut_revision: str | None = None
    uut_lot_number: str | None = None
    uut_identity_source: str | None = None
    station_definition: str | None = None
    station_name: str | None = None
    station_hostname: str | None = None
    station_serial_number: str | None = None
    station_manufacturer: str | None = None
    station_model: str | None = None
    station_utc_offset_minutes: int | None = None
    station_timezone: str | None = None
    fixture_definition: str | None = None
    fixture_serial_number: str | None = None
    fixture_manufacturer: str | None = None
    fixture_model: str | None = None
    test_phase: str | None = None
    run_rehearsal: bool | None = None
    sequence_id: str | None = None
    profile_id: str | None = None
    part_definition: str | None = None
    part_name: str | None = None
    part_revision: str | None = None
    station_location: str | None = None
    operator_id: str | None = None
    operator_name: str | None = None
    project_name: str | None = None
    run_outcome: str | None = None
    step_path: str | None = None
    step_retry: int | None = None
    vector_outer_index: int | None = None
    step_index: int | None = None
    step_name: str | None = None
    outcome: str | None = None
    message: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    duration_seconds: float | None = None
    measurement_count: int | None = None
    markers: str | None = None
    step_type: str | None = None
    step_section: str | None = None
    step_target: str | None = None


class StepSlimRow(BaseModel):
    """One row of :data:`STEPS_SLIM_COLUMNS` (docs/48 D19) — the BigQuery
    `steps` fact table's shape, one row per step execution."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    uut_serial_number: str | None = None
    test_phase: str | None = None
    run_rehearsal: bool | None = None
    uut_part_number: str | None = None
    station_hostname: str | None = None
    part_definition: str | None = None
    station_definition: str | None = None
    fixture_definition: str | None = None
    run_outcome: str | None = None
    sequence_id: str | None = None
    step_path: str | None = None
    step_target: str | None = None
    step_retry: int | None = None
    outcome: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    station_utc_offset_minutes: int | None = None


class VectorRow(BaseModel):
    """One row of `measurement_projection.VECTORS_COLUMNS`."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    file_path: str | None = None
    session_id: str | None = None
    site_index: int | None = None
    site_name: str | None = None
    uut_serial_number: str | None = None
    uut_part_number: str | None = None
    uut_revision: str | None = None
    uut_lot_number: str | None = None
    uut_identity_source: str | None = None
    station_definition: str | None = None
    station_name: str | None = None
    station_hostname: str | None = None
    station_serial_number: str | None = None
    station_manufacturer: str | None = None
    station_model: str | None = None
    station_utc_offset_minutes: int | None = None
    station_timezone: str | None = None
    fixture_definition: str | None = None
    fixture_serial_number: str | None = None
    fixture_manufacturer: str | None = None
    fixture_model: str | None = None
    test_phase: str | None = None
    run_rehearsal: bool | None = None
    sequence_id: str | None = None
    profile_id: str | None = None
    part_definition: str | None = None
    part_name: str | None = None
    part_revision: str | None = None
    station_location: str | None = None
    operator_id: str | None = None
    operator_name: str | None = None
    project_name: str | None = None
    run_outcome: str | None = None
    step_path: str | None = None
    step_retry: int | None = None
    vector_outer_index: int | None = None
    vector_index: int | None = None
    vector_retry: int | None = None
    step_index: int | None = None
    step_name: str | None = None
    step_target: str | None = None
    outcome: str | None = None
    message: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    duration_seconds: float | None = None
    measurement_count: int | None = None


class MeasurementRow(BaseModel):
    """One row of `measurement_projection.MEASUREMENTS_COLUMNS` (full,
    60-column shape — used by :func:`run_detail`, not the slim ingest tuple)."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(description="Id of the run.")
    file_path: str | None = Field(default=None, description="Path of the run's file.")
    session_id: str | None = Field(
        default=None, description="Id of the session that the run belongs to."
    )
    site_index: int | None = Field(default=None, description="Number of the site, counted from 0.")
    site_name: str | None = Field(
        default=None, description="Name of the site, if the fixture gives one."
    )
    uut_serial_number: str | None = Field(default=None, description="Serial number of the unit.")
    uut_part_number: str | None = Field(default=None, description="Part number of the unit.")
    uut_revision: str | None = Field(default=None, description="Revision of the unit.")
    uut_lot_number: str | None = Field(default=None, description="Lot number of the unit.")
    uut_identity_source: str | None = Field(
        default=None,
        description=(
            "Where the serial number and part number came from: `reported` by the unit, "
            "`operator` (a person), `agent_relayed` or `agent` (an AI agent), or `config` "
            "(the part file or a CI job). Runs saved by 0.7 say `entered` for a given number."
        ),
    )
    station_definition: str | None = Field(
        default=None,
        description=(
            "Station definition that the run used: its file name in `stations/` without `.yaml`."
        ),
    )
    station_name: str | None = Field(default=None, description="Name of the station.")
    station_hostname: str | None = Field(
        default=None, description="Network name of the station's computer."
    )
    station_serial_number: str | None = Field(
        default=None, description="Serial number of the station."
    )
    station_manufacturer: str | None = Field(
        default=None, description="Manufacturer of the station."
    )
    station_model: str | None = Field(default=None, description="Model of the station.")
    station_utc_offset_minutes: int | None = Field(
        default=None,
        description=(
            "Local time of the station at the start of the run, in minutes ahead of UTC; "
            "negative west of it."
        ),
    )
    station_timezone: str | None = Field(
        default=None, description="Name of the station's time zone, such as `America/Los_Angeles`."
    )
    fixture_definition: str | None = Field(
        default=None,
        description=(
            "Fixture definition that the run used: its file name in `fixtures/` without `.yaml`."
        ),
    )
    fixture_serial_number: str | None = Field(
        default=None, description="Serial number of the fixture."
    )
    fixture_manufacturer: str | None = Field(
        default=None, description="Manufacturer of the fixture."
    )
    fixture_model: str | None = Field(default=None, description="Model of the fixture.")
    test_phase: str | None = Field(
        default=None, description="Phase of the run, such as `development` or `production`."
    )
    run_rehearsal: bool | None = Field(
        default=None, description="True for a rehearsal; empty for every other run."
    )
    sequence_id: str | None = Field(
        default=None, description="Sequence that the run used; empty without one."
    )
    profile_id: str | None = Field(
        default=None, description="Profile that the run used; empty without one."
    )
    part_definition: str | None = Field(
        default=None,
        description=(
            "Part definition that the run used: its file name in `parts/` without `.yaml`."
        ),
    )
    part_name: str | None = Field(default=None, description="Name of the part.")
    part_revision: str | None = Field(default=None, description="Revision in the part's file.")
    station_location: str | None = Field(default=None, description="Where the station is.")
    operator_id: str | None = Field(
        default=None, description="Who ran the test, such as a login name or badge number."
    )
    operator_name: str | None = Field(default=None, description="Name of the operator.")
    project_name: str | None = Field(default=None, description="Name of the project.")
    run_started_at: datetime | None = Field(
        default=None, description="When the run started, in UTC."
    )
    run_ended_at: datetime | None = Field(default=None, description="When the run ended, in UTC.")
    run_outcome: str | None = Field(default=None, description="Result of the run.")
    step_index: int | None = Field(
        default=None, description="Position of the step in the run, counted from 0."
    )
    step_path: str | None = Field(
        default=None,
        description=(
            "Path of the step: the names of the steps around it and its own, joined with `/`."
        ),
    )
    step_retry: int | None = Field(
        default=None, description="Attempt of the step: 0 for the first one, 1 for the first retry."
    )
    step_name: str | None = Field(default=None, description="Name of the step.")
    step_section: str | None = Field(
        default=None,
        description=(
            "Part of the sequence that the step belongs to: `setup`, `main` (the `steps` "
            "list) or `cleanup`; empty without a sequence."
        ),
    )
    step_target: str | None = Field(
        default=None,
        description="What the step runs, such as a test function with its file.",
    )
    step_outcome: str | None = Field(default=None, description="Result of the step.")
    step_started_at: datetime | None = Field(
        default=None, description="When the step started, in UTC."
    )
    step_ended_at: datetime | None = Field(default=None, description="When the step ended, in UTC.")
    vector_index: int | None = Field(
        default=None,
        description=(
            "Number of the vector within the step, counted from 0; empty for the step itself."
        ),
    )
    vector_outer_index: int | None = Field(
        default=None,
        description=(
            "Number of the enclosing step's vector, when that step is repeated with several values."
        ),
    )
    vector_retry: int | None = Field(
        default=None,
        description="Attempt of the vector: 0 for the first one, 1 for the first retry.",
    )
    vector_outcome: str | None = Field(default=None, description="Result of the vector.")
    ordinal: int | None = Field(
        default=None,
        description="Position among the measurements of the same record, counted from 0.",
    )
    index: int | None = Field(
        default=None,
        description=(
            "Which reading of this measurement name in the run it is, counted from 0; a "
            "retry keeps the number."
        ),
    )
    measurement_name: str | None = Field(default=None, description="Name of the measurement.")
    measurement_value: Number | None = Field(default=None, description="Value that was read.")
    measurement_outcome: str | None = Field(
        default=None,
        description="Result of the measurement; `done` means that no limit was checked.",
    )
    measurement_unit: str | None = Field(default=None, description="Unit of the value.")
    measured_at: datetime | None = Field(
        default=None, description="When the value was read, in UTC."
    )
    limit_low: Number | None = Field(default=None, description="Lowest value that passes.")
    limit_high: Number | None = Field(default=None, description="Highest value that passes.")
    limit_nominal: Number | None = Field(default=None, description="Expected value.")
    limit_comparator: str | None = Field(
        default=None, description="How the value is compared with the limit, such as `GELE`."
    )
    characteristic: str | None = Field(
        default=None, description="Characteristic of the part that was measured."
    )
    spec_ref: str | None = Field(
        default=None, description="Where the limit stands in the specification."
    )
    uut_pin: str | None = Field(
        default=None, description="Pin of the unit where the value was read."
    )
    fixture_connection: str | None = Field(
        default=None, description="Connection of the fixture that was used."
    )
    instrument_role: str | None = Field(
        default=None, description="Role of the instrument on the station, such as `dmm`."
    )
    instrument_channel: str | None = Field(default=None, description="Channel of the instrument.")
    git_commit: str | None = Field(
        default=None,
        description=(
            "Git commit of the project; `-dirty` at the end means that files had changes "
            "that were not committed."
        ),
    )
    git_branch: str | None = Field(default=None, description="Git branch of the project.")
    git_remote: str | None = Field(
        default=None, description="Address of the project's git repository."
    )
    python_version: str | None = Field(default=None, description="Version of Python.")
    testerkit_version: str | None = Field(default=None, description="Version of TesterKit.")
    env_fingerprint: str | None = Field(
        default=None, description="Checksum of the installed packages' lock file."
    )


class InputSetValueRow(MeasurementRow):
    """One row of the raw-values call: a :class:`MeasurementRow` plus the `inputs` and
    `outputs` values of its vector that the request's `include` named (only those; empty
    otherwise), keyed by field name like `MeasurementView` and `StepRow`."""

    attempt: Literal["final", "retried"] = Field(
        description="`final` for the last attempt, `retried` for one that a retry replaced."
    )
    inputs: Annotated[dict[str, Any], SPELLED] = Field(
        default={}, description="Conditions and other inputs, by name."
    )
    outputs: Annotated[dict[str, Any], SPELLED] = Field(
        default={}, description="Values that the test recorded without judging them, by name."
    )


class InputRow(BaseModel):
    """One row of `measurement_projection.IO_TABLE_COLUMNS` (the local
    ``inputs`` table's own shape — docs/44 §1: no ``role`` column, carrier
    keys + ``ordinal``/``index``/typed ``value_*``/``unit``/``uut_pin``)."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    file_path: str | None = None
    step_index: int | None = None
    step_path: str | None = None
    step_target: str | None = None
    step_retry: int | None = None
    vector_index: int | None = None
    vector_outer_index: int | None = None
    vector_retry: int | None = None
    ordinal: int | None = None
    index: int | None = None
    name: str | None = None
    value_type: str | None = None
    value_int: int | None = None
    value_float: Number | None = None
    value_bool: bool | None = None
    value_str: str | None = None
    value_datetime: datetime | None = None
    value_json: str | None = None
    unit: str | None = None
    uut_pin: str | None = None
    source_method: str | None = None


class OutputRow(BaseModel):
    """One row of `measurement_projection.IO_TABLE_COLUMNS` (the local
    ``outputs`` table's own shape). See :class:`InputRow`."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    file_path: str | None = None
    step_index: int | None = None
    step_path: str | None = None
    step_target: str | None = None
    step_retry: int | None = None
    vector_index: int | None = None
    vector_outer_index: int | None = None
    vector_retry: int | None = None
    ordinal: int | None = None
    index: int | None = None
    name: str | None = None
    value_type: str | None = None
    value_int: int | None = None
    value_float: Number | None = None
    value_bool: bool | None = None
    value_str: str | None = None
    value_datetime: datetime | None = None
    value_json: str | None = None
    unit: str | None = None
    uut_pin: str | None = None
    source_method: str | None = None


class MeasurementInputEntry(BaseModel):
    """One entry of a `measurements_slim` row's nested `inputs`
    (docs/48 §4b track A1) — the local `inputs` table's own per-entry
    fields (:data:`measurement_projection.IO_TABLE_COLUMNS`), minus the
    carrier keys already on the enclosing :class:`MeasurementSlimRow`
    (`run_id`/`step_path`/`step_retry`/`vector_index`/`vector_outer_index`).
    See :data:`MEASUREMENT_INPUT_ENTRY_COLUMNS`."""

    model_config = ConfigDict(extra="forbid")

    ordinal: int | None = None
    index: int | None = None
    name: str | None = None
    value_type: str | None = None
    value_int: int | None = None
    value_float: float | None = None
    value_bool: bool | None = None
    value_str: str | None = None
    value_datetime: datetime | None = None
    value_json: str | None = None
    unit: str | None = None
    uut_pin: str | None = None


class MeasurementSlimRow(BaseModel):
    """One row of :data:`MEASUREMENTS_SLIM_COLUMNS` (docs/48 D3), with the
    carrier's `inputs` nested (docs/48 §4b track A1) — no join needed for
    parametric/multivari reads."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    session_id: str | None = None
    run_started_at: datetime | None = None
    run_outcome: str | None = None
    uut_serial_number: str | None = None
    uut_part_number: str | None = None
    station_hostname: str | None = None
    part_definition: str | None = None
    station_definition: str | None = None
    fixture_definition: str | None = None
    test_phase: str | None = None
    run_rehearsal: bool | None = None
    sequence_id: str | None = None
    step_path: str | None = None
    step_name: str | None = None
    step_target: str | None = None
    step_retry: int | None = None
    step_outcome: str | None = None
    vector_index: int | None = None
    vector_outer_index: int | None = None
    vector_retry: int | None = None
    index: int | None = None
    measurement_name: str | None = None
    measurement_value: float | None = None
    measurement_outcome: str | None = None
    measurement_unit: str | None = None
    measured_at: datetime | None = None
    limit_low: float | None = None
    limit_high: float | None = None
    limit_nominal: float | None = None
    limit_comparator: str | None = None
    characteristic: str | None = None
    uut_pin: str | None = None
    station_utc_offset_minutes: int | None = None
    input_set_code: str
    inputs: list[MeasurementInputEntry]


class RunAtRestRow(BaseModel):
    """One row of :data:`RUNS_AT_REST_COLUMNS` (docs/48 D27) — :class:`RunRow` minus `file_path`."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    session_id: str | None = None
    site_index: int | None = None
    site_name: str | None = None
    uut_serial_number: str | None = None
    uut_part_number: str | None = None
    uut_revision: str | None = None
    uut_lot_number: str | None = None
    uut_identity_source: str | None = None
    station_definition: str | None = None
    station_name: str | None = None
    station_hostname: str | None = None
    station_serial_number: str | None = None
    station_manufacturer: str | None = None
    station_model: str | None = None
    station_utc_offset_minutes: int | None = None
    station_timezone: str | None = None
    machine_id: str | None = None
    config_hash: str | None = None
    run_config_uri: str | None = None
    fixture_definition: str | None = None
    fixture_serial_number: str | None = None
    fixture_manufacturer: str | None = None
    fixture_model: str | None = None
    outcome: str | None = None
    message: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    num_measurements: int | None = None
    num_steps: int | None = None
    test_phase: str | None = None
    run_rehearsal: bool | None = None
    sequence_id: str | None = None
    profile_id: str | None = None
    part_definition: str | None = None
    part_name: str | None = None
    part_revision: str | None = None
    station_location: str | None = None
    operator_id: str | None = None
    operator_name: str | None = None
    project_name: str | None = None
    git_commit: str | None = None
    git_branch: str | None = None
    git_remote: str | None = None
    python_version: str | None = None
    testerkit_version: str | None = None
    env_fingerprint: str | None = None
    duration_seconds: float | None = None


class StepAtRestRow(BaseModel):
    """One row of :data:`STEPS_AT_REST_COLUMNS` (docs/48 D27) — :class:`StepRow` minus `file_path`,
    plus the run's own `run_started_at`."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    session_id: str | None = None
    site_index: int | None = None
    site_name: str | None = None
    uut_serial_number: str | None = None
    uut_part_number: str | None = None
    uut_revision: str | None = None
    uut_lot_number: str | None = None
    uut_identity_source: str | None = None
    station_definition: str | None = None
    station_name: str | None = None
    station_hostname: str | None = None
    station_serial_number: str | None = None
    station_manufacturer: str | None = None
    station_model: str | None = None
    station_utc_offset_minutes: int | None = None
    station_timezone: str | None = None
    fixture_definition: str | None = None
    fixture_serial_number: str | None = None
    fixture_manufacturer: str | None = None
    fixture_model: str | None = None
    test_phase: str | None = None
    run_rehearsal: bool | None = None
    sequence_id: str | None = None
    profile_id: str | None = None
    part_definition: str | None = None
    part_name: str | None = None
    part_revision: str | None = None
    station_location: str | None = None
    operator_id: str | None = None
    operator_name: str | None = None
    project_name: str | None = None
    run_outcome: str | None = None
    step_path: str | None = None
    step_retry: int | None = None
    vector_outer_index: int | None = None
    step_index: int | None = None
    step_name: str | None = None
    outcome: str | None = None
    message: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    duration_seconds: float | None = None
    measurement_count: int | None = None
    markers: str | None = None
    step_type: str | None = None
    step_section: str | None = None
    step_target: str | None = None
    run_started_at: datetime | None = None


class MeasurementAtRestRow(BaseModel):
    """One row of :data:`MEASUREMENTS_AT_REST_COLUMNS` (docs/48 D27) — :class:`MeasurementRow`
    minus `file_path`, with the carrier's `inputs` nested."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    session_id: str | None = None
    site_index: int | None = None
    site_name: str | None = None
    uut_serial_number: str | None = None
    uut_part_number: str | None = None
    uut_revision: str | None = None
    uut_lot_number: str | None = None
    uut_identity_source: str | None = None
    station_definition: str | None = None
    station_name: str | None = None
    station_hostname: str | None = None
    station_serial_number: str | None = None
    station_manufacturer: str | None = None
    station_model: str | None = None
    station_utc_offset_minutes: int | None = None
    station_timezone: str | None = None
    fixture_definition: str | None = None
    fixture_serial_number: str | None = None
    fixture_manufacturer: str | None = None
    fixture_model: str | None = None
    test_phase: str | None = None
    run_rehearsal: bool | None = None
    sequence_id: str | None = None
    profile_id: str | None = None
    part_definition: str | None = None
    part_name: str | None = None
    part_revision: str | None = None
    station_location: str | None = None
    operator_id: str | None = None
    operator_name: str | None = None
    project_name: str | None = None
    run_started_at: datetime | None = None
    run_ended_at: datetime | None = None
    run_outcome: str | None = None
    step_index: int | None = None
    step_path: str | None = None
    step_retry: int | None = None
    step_name: str | None = None
    step_section: str | None = None
    step_target: str | None = None
    step_outcome: str | None = None
    step_started_at: datetime | None = None
    step_ended_at: datetime | None = None
    vector_index: int | None = None
    vector_outer_index: int | None = None
    vector_retry: int | None = None
    vector_outcome: str | None = None
    ordinal: int | None = None
    index: int | None = None
    measurement_name: str | None = None
    measurement_value: float | None = None
    measurement_outcome: str | None = None
    measurement_unit: str | None = None
    measured_at: datetime | None = None
    limit_low: float | None = None
    limit_high: float | None = None
    limit_nominal: float | None = None
    limit_comparator: str | None = None
    characteristic: str | None = None
    spec_ref: str | None = None
    uut_pin: str | None = None
    fixture_connection: str | None = None
    instrument_role: str | None = None
    instrument_channel: str | None = None
    git_commit: str | None = None
    git_branch: str | None = None
    git_remote: str | None = None
    python_version: str | None = None
    testerkit_version: str | None = None
    env_fingerprint: str | None = None
    inputs: list[MeasurementInputEntry]


class StepsCatalogRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    step_path: str | None = None
    step_name: str | None = None
    step_target: str | None = None


class MeasurementsCatalogRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    step_path: str | None = None
    step_name: str | None = None
    step_target: str | None = None
    measurement_name: str | None = None
    characteristic: str | None = None
    uut_pin: str | None = None
    measurement_unit: str | None = None


class InputsCatalogRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    unit: str | None = None


class OutputsCatalogRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    unit: str | None = None


class RunsCatalogRow(BaseModel):
    """One row of :data:`RUNS_CATALOG_COLUMNS` (`runs_catalog_select`) — the
    merged part/station/fixture identity catalog (docs/44 §1: one catalog
    per logical view)."""

    model_config = ConfigDict(extra="forbid")

    part_definition: str | None = None
    part_name: str | None = None
    part_revision: str | None = None
    station_definition: str | None = None
    station_name: str | None = None
    station_location: str | None = None
    fixture_definition: str | None = None
    git_branch: str | None = None
    uut_lot_number: str | None = None
    uut_part_number: str | None = None
    station_hostname: str | None = None


class InputsMeasurementsCatalogRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input_name: str | None = None
    step_path: str | None = None
    step_target: str | None = None
    measurement_name: str | None = None
    characteristic: str | None = None
    uut_pin: str | None = None


class InputSetsCatalogRow(BaseModel):
    """One row of :data:`INPUT_SETS_CATALOG_COLUMNS`: an input set seen on a measurement
    identity, as its short code and its full canonical text. Count-free."""

    model_config = ConfigDict(extra="forbid")

    step_path: str | None = None
    step_target: str | None = None
    measurement_name: str | None = None
    characteristic: str | None = None
    uut_pin: str | None = None
    input_set_code: str
    input_set: str


class MeasurementCombinationsCatalogRow(BaseModel):
    """One row of :data:`MEASUREMENT_COMBINATIONS_CATALOG_COLUMNS`: a measurement identity seen
    on a part and station. Count-free."""

    model_config = ConfigDict(extra="forbid")

    step_path: str | None = None
    step_target: str | None = None
    measurement_name: str | None = None
    characteristic: str | None = None
    uut_pin: str | None = None
    uut_part_number: str | None = None
    station_hostname: str | None = None
    station_definition: str | None = None


class StationDaysCatalogRow(BaseModel):
    """One row of :data:`STATION_DAYS_CATALOG_COLUMNS`: a station day on which a part ran at a
    station, with the UTC offset and zone name the runs recorded (both NULL for a run that
    recorded none, which sits on its UTC day). Count-free."""

    model_config = ConfigDict(extra="forbid")

    uut_part_number: str | None = None
    station_hostname: str | None = None
    station_definition: str | None = None
    day: date
    station_utc_offset_minutes: int | None = None
    station_timezone: str | None = None


class MeasurementDaySummaryRow(BaseModel):
    """One row of :data:`MEASUREMENTS_DAY_SUMMARY_COLUMNS`: the statistics of one key (a
    measurement identity, input set, scope, outcome, attempt and limit set) on one station day."""

    model_config = ConfigDict(extra="forbid")

    day: date
    step_path: str | None = None
    step_target: str | None = None
    measurement_name: str | None = None
    characteristic: str | None = None
    uut_pin: str | None = None
    input_set_code: str
    uut_part_number: str | None = None
    station_hostname: str | None = None
    station_definition: str | None = None
    test_phase: str | None = None
    run_rehearsal: bool | None = None
    sequence_id: str | None = None
    measurement_outcome: str | None = None
    attempt: Literal["final", "retried"]
    limit_low: Number | None = None
    limit_high: Number | None = None
    limit_comparator: str | None = None
    measurement_unit: str | None = None
    row_count: int
    n: int
    mean: Number | None = None
    m2: Number | None = None
    vmin: Number | None = None
    vmax: Number | None = None


class MeasurementRunSummaryRow(BaseModel):
    """One row of :data:`MEASUREMENTS_RUN_SUMMARY_COLUMNS`: one run's share of a day row."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    day: date
    step_path: str | None = None
    step_target: str | None = None
    measurement_name: str | None = None
    characteristic: str | None = None
    uut_pin: str | None = None
    input_set_code: str
    uut_part_number: str | None = None
    station_hostname: str | None = None
    station_definition: str | None = None
    test_phase: str | None = None
    run_rehearsal: bool | None = None
    sequence_id: str | None = None
    measurement_outcome: str | None = None
    attempt: Literal["final", "retried"]
    limit_low: Number | None = None
    limit_high: Number | None = None
    limit_comparator: str | None = None
    measurement_unit: str | None = None
    row_count: int
    n: int
    mean: Number | None = None
    m2: Number | None = None
    vmin: Number | None = None
    vmax: Number | None = None


class InputSetCell(BaseModel):
    """One row of :data:`MEASUREMENTS_CELLS_COLUMNS`: the statistics of one cell over a window
    of days (a day row folded across days)."""

    model_config = ConfigDict(extra="forbid")

    step_path: str | None = Field(
        default=None, description="Path of the step that has the measurement, such as `rail/check`."
    )
    step_target: str | None = Field(
        default=None,
        description="What the step runs, such as a test function with its file.",
    )
    measurement_name: str | None = Field(default=None, description="Name of the measurement.")
    characteristic: str | None = Field(
        default=None, description="Characteristic of the measurement; empty when it has none."
    )
    uut_pin: str | None = Field(
        default=None, description="Pin of the measurement; empty when it has none."
    )
    input_set_code: str = Field(
        description=(
            "Code of the input set: readings with the same code were taken with the same inputs."
        )
    )
    uut_part_number: str | None = Field(default=None, description="Part number of the units.")
    station_hostname: str | None = Field(
        default=None, description="Name of the station's computer."
    )
    station_definition: str | None = Field(
        default=None,
        description="Station definition that the runs used: its file name without `.yaml`.",
    )
    test_phase: str | None = Field(
        default=None, description="Phase of the runs, such as `production`."
    )
    run_rehearsal: bool | None = Field(
        default=None, description="True for a rehearsal; empty for every other run."
    )
    sequence_id: str | None = Field(
        default=None, description="Sequence of the runs; empty for runs without one."
    )
    measurement_outcome: str | None = Field(
        default=None, description="Result of the readings, such as `passed`."
    )
    attempt: Literal["final", "retried"] = Field(
        description="`final` for the last attempts, `retried` for those that a retry replaced."
    )
    limit_low: Number | None = Field(
        default=None, description="Lower limit that the readings were judged with."
    )
    limit_high: Number | None = Field(
        default=None, description="Upper limit that the readings were judged with."
    )
    limit_comparator: str | None = Field(
        default=None, description="How the readings were compared with the limits, such as `GELE`."
    )
    measurement_unit: str | None = Field(default=None, description="Unit of the readings.")
    row_count: int = Field(description="Number of readings, also those without a usable number.")
    n: int = Field(
        description="Number of readings that have a number; the statistics cover only these."
    )
    mean: Number | None = Field(default=None, description="Average of the readings.")
    m2: Number | None = Field(
        default=None,
        description=(
            "Sum of the squared distances from the average; divided by `n - 1` it gives "
            "the variance."
        ),
    )
    vmin: Number | None = Field(default=None, description="Lowest reading.")
    vmax: Number | None = Field(default=None, description="Highest reading.")


class StationTimeRow(BaseModel):
    """One distinct (station, UTC offset, zone name) among the runs of a view: what the day
    label is worked out from. Offset and name are NULL for a run that recorded none."""

    model_config = ConfigDict(extra="forbid")

    station_hostname: str | None = None
    station_utc_offset_minutes: int | None = None
    station_timezone: str | None = None


class StationDayLabel(BaseModel):
    """The axis label for the station days of a view, e.g. `Day (station time,
    America/Los_Angeles)`; `UTC day` when none of its runs recorded an offset."""

    model_config = ConfigDict(extra="forbid")

    label: str


def local_station_time_select(
    *,
    part: str | list[str] | None,
    station: str | list[str] | None,
    runs: str,
    since: str | None = None,
    until: str | None = None,
    station_definition: str | list[str] | None = None,
) -> str:
    """The distinct (station, offset, zone name) of the runs of `part` and `station` (each a
    value or a list of values; each narrows when given and non-empty, exact match) over the
    local index's `runs` relation. `since` and `until` (`YYYY-MM-DD`, inclusive) bound the
    runs' station days, so runs outside the view's window do not count."""
    narrowed = []
    for column, selected in (
        ("uut_part_number", part),
        ("station_hostname", station),
        ("station_definition", station_definition),
    ):
        values = [selected] if isinstance(selected, str) else [v for v in selected or []]
        values = [v for v in values if v]
        if values:
            literals = ", ".join(_string_literal(v, "duckdb") for v in values)
            narrowed.append(f"{column} IN ({literals})")
    day = station_day_expr("started_at", "station_utc_offset_minutes")
    for op, bound in ((">=", since), ("<=", until)):
        if bound is not None:
            narrowed.append(f"{day} {op} CAST({_string_literal(bound, 'duckdb')} AS DATE)")
    where = f" WHERE {' AND '.join(narrowed)}" if narrowed else ""
    return (
        "SELECT DISTINCT station_hostname, station_utc_offset_minutes, station_timezone "
        f"FROM {runs}{where} ORDER BY station_hostname, station_utc_offset_minutes"
    )


def _utc_offset_text(minutes: int) -> str:
    sign = "+" if minutes >= 0 else "−"
    hours, rest = divmod(abs(minutes), 60)
    return f"UTC{sign}{hours:02d}:{rest:02d}"


def station_day_label(rows: Sequence[StationTimeRow | StationDaysCatalogRow]) -> StationDayLabel:
    """The day label of a view whose runs are `rows`.

    With no run that has a recorded offset: `UTC day`. Otherwise the label describes the runs
    that have one: one zone name in view names it (`Day (station time, America/Los_Angeles)`,
    however many offsets it had) when every run with an offset carries it; else one offset in
    view shows it (`Day (station time, UTC−07:00)`); several offsets are one station's offsets
    across a DST change (`Day (station time)`) unless each station has one offset, which then
    differ between stations; several zones read `Day (each station's local time)`. When some
    runs in view have no offset (they sit on UTC days), `; older runs in UTC` ends the
    parenthesis: `Day (station time, America/Los_Angeles; older runs in UTC)`."""
    recorded = [row for row in rows if row.station_utc_offset_minutes is not None]
    if not recorded:
        return StationDayLabel(label="UTC day")
    text = _station_time_text(recorded)
    if len(recorded) < len(rows):
        text += "; older runs in UTC"
    return StationDayLabel(label=f"Day ({text})")


def station_day_label_for_view(
    days: Sequence[StationDaysCatalogRow],
    *,
    part: str | list[str] | None = None,
    station: str | list[str] | None = None,
    since: str | None = None,
    until: str | None = None,
) -> StationDayLabel:
    """The day label of the station days in `days` (the station-days catalog) that fall in the
    view: the same narrowing as the local read (`part` and `station` each a value or a list,
    exact match, each narrowing when given and non-empty; `since` and `until`, `YYYY-MM-DD`,
    inclusive, bound the station day), then :func:`station_day_label`."""
    parts = _selected(part)
    stations = _selected(station)
    first = date.fromisoformat(since) if since is not None else None
    last = date.fromisoformat(until) if until is not None else None
    in_view = [
        row
        for row in days
        if (not parts or row.uut_part_number in parts)
        and (not stations or row.station_hostname in stations)
        and (first is None or row.day >= first)
        and (last is None or row.day <= last)
    ]
    return station_day_label(in_view)


def _selected(selected: str | list[str] | None) -> set[str]:
    values = [selected] if isinstance(selected, str) else (selected or [])
    return {v for v in values if v}


def _station_time_text(recorded: Sequence[StationTimeRow | StationDaysCatalogRow]) -> str:
    """The text inside the parentheses of the day label for runs that all have an offset."""
    names = {row.station_timezone for row in recorded if row.station_timezone}
    offsets = {row.station_utc_offset_minutes for row in recorded}
    if len(names) > 1:
        return "each station's local time"
    if len(names) == 1 and all(row.station_timezone for row in recorded):
        return f"station time, {next(iter(names))}"
    if len(offsets) == 1:
        (offset,) = offsets
        assert offset is not None
        return f"station time, {_utc_offset_text(offset)}"
    per_station: dict[str | None, set[int | None]] = {}
    for row in recorded:
        per_station.setdefault(row.station_hostname, set()).add(row.station_utc_offset_minutes)
    if all(len(found) == 1 for found in per_station.values()):
        return "each station's local time"
    return "station time"


class CatalogDelta(BaseModel):
    """One run's catalog deltas (docs/48 §3 — monotone set-union, no counts).
    The cloud derive task set-unions each list into an org-wide Firestore
    catalog collection; a rebuild replays every run's `CatalogDelta` and
    unions them all."""

    model_config = ConfigDict(extra="forbid")

    steps: list[StepsCatalogRow]
    measurements: list[MeasurementsCatalogRow]
    inputs: list[InputsCatalogRow]
    outputs: list[OutputsCatalogRow]
    runs: list[RunsCatalogRow]
    inputs_measurements: list[InputsMeasurementsCatalogRow]
    input_sets: list[InputSetsCatalogRow]
    measurement_combinations: list[MeasurementCombinationsCatalogRow]
    station_days: list[StationDaysCatalogRow]


class RunDetail(BaseModel):
    """The row shapes plan-serving-cutover.md §2.1 designs for the cloud's
    ``GET /runs/{run_id}/detail`` reader. Deliberately does NOT include that
    plan's ``source`` field (GCS key/generation/bytes/rows) — that is a
    request-time fact about the object read, added by the server after
    calling :func:`run_detail`, not something derivable from the Parquet
    bytes alone.

    ``inputs``/``outputs`` mirror LOCAL TesterKit's own ``inputs``/``outputs``
    tables exactly (docs/44 §1: no EAV rows, no ``role`` column, no collapsed
    single ``value``, no ``lanes`` — ``ordinal``/``index``/``uut_pin`` all
    present), via `measurement_projection.inputs_projection_select`/
    `outputs_projection_select` — not the legacy, role-filtered
    `io_projection_select` shape this field used to be built from."""

    model_config = ConfigDict(extra="forbid")

    run: RunRow
    steps: list[StepRow]
    vectors: list[VectorRow]
    measurements: list[MeasurementRow]
    inputs: list[InputRow]
    outputs: list[OutputRow]


class DerivedRun(BaseModel):
    """The read-model rows plan-ingest-derivation.md §1.2 lists for cloud
    ingest: a run row (1 row), slim measurements rows (docs/48 D3), slim
    runs/steps rows for the BigQuery run/step fact tables (docs/48 D19), this
    run's catalog deltas, and the three at-rest tables' rows (docs/48 D27).

    ``runs``/``steps`` are ``list[...]`` — the SAME shape as ``.measurements``
    — even though ``runs_slim`` is always exactly one row per run (the same
    grain as ``.run``): every model a derive task stages into BigQuery
    (``measurements``, ``runs``, ``steps``) is uniformly "a list of rows to
    append", so the staging/loader code (track B) needs no special case for
    a single-row model. ``.run`` (singular ``RunRow``, the FULL header) stays
    as-is — it feeds the Firestore `runs` DOCUMENT (class B), a different
    consumer with a genuinely singular shape, not a table the batched loader
    appends rows to."""

    model_config = ConfigDict(extra="forbid")

    run: RunRow
    runs: list[RunSlimRow]
    measurements: list[MeasurementSlimRow]
    steps: list[StepSlimRow]
    catalog: CatalogDelta
    # The three at-rest tables' rows (docs/48 D27) — every row to append to the
    # BigQuery `runs`/`steps`/`measurements` tables, in the registry's
    # `*_at_rest` shapes.
    runs_at_rest: list[RunAtRestRow]
    steps_at_rest: list[StepAtRestRow]
    measurements_at_rest: list[MeasurementAtRestRow]
    # This run's share of the day summary (docs/48 D28), built over `measurements_at_rest`.
    measurements_run_summary: list[MeasurementRunSummaryRow]


# --------------------------------------------------------------------------- #
# Execution — in-memory DuckDB over ONE run's Arrow table. Never httpfs,      #
# never a network read; a fresh connection per call (serving-cutover.md      #
# §2.2's reader design).                                                     #
# --------------------------------------------------------------------------- #


def pad_additive_columns(table: pa.Table) -> pa.Table:
    """`table` with every additive run column it lacks (`ADDITIVE_RUN_COLUMNS`) added as a typed
    NULL column. A run Parquet written before such a column existed reads as "not recorded"
    (a run with no offset is on its UTC day) instead of failing the projections. A file of an
    earlier format gets the current names (`upgrade_run_table`)."""
    table = upgrade_run_table(table)
    for name in ADDITIVE_RUN_COLUMNS:
        if name not in table.column_names:
            arrow_type = _SCHEMA_DICT[name]
            table = table.append_column(
                pa.field(name, arrow_type), pa.nulls(table.num_rows, type=arrow_type)
            )
    return table


def _as_table(source: pa.Table | str | Path) -> tuple[pa.Table, str]:
    """Normalize `source` into `(table, default_file_path)` — a path reads
    the Parquet off disk and its own path becomes the default `file_path`; an
    already-in-memory `pa.Table` has no path of its own, so the default is
    empty (the caller passes `file_path=` explicitly when one is known, e.g.
    the object's GCS key). Additive columns the source predates are added as NULLs."""
    if isinstance(source, pa.Table):
        return pad_additive_columns(source), ""
    path = Path(source)
    return pad_additive_columns(pq.read_table(path)), str(path)


def _source_sql(con: duckdb.DuckDBPyConnection, table: pa.Table, file_path: str) -> str:
    """Register `table` and wrap it as a relation exposing a `filename`
    column — the shape every builder in `run_projection`/
    `measurement_projection` expects as `source_sql` (their own docstrings:
    "any relation exposing RUN_ROW_SCHEMA columns plus a filename column")."""
    con.register("run_src", table)
    escaped = file_path.replace("'", "''")
    return f"(SELECT *, '{escaped}' AS filename FROM run_src)"


_ModelT = TypeVar("_ModelT", bound=BaseModel)


def _validated(table: pa.Table, model: type[_ModelT]) -> list[_ModelT]:
    return [model.model_validate(row) for row in table.to_pylist()]


def _rows(con: duckdb.DuckDBPyConnection, select_sql: str, model: type[_ModelT]) -> list[_ModelT]:
    """Execute `select_sql` and validate every row into `model`."""
    return _validated(con.sql(select_sql).to_arrow_table(), model)


def run_detail(source: pa.Table | str | Path, *, file_path: str | None = None) -> RunDetail:
    """The run-page read model (plan-serving-cutover.md §2) — one run's row,
    steps, vectors, measurements (full columns) and `role='input'` IO
    rows, computed by TesterKit's own shared projections over `source`.

    `source` is either an already-read `pyarrow.Table` (one run's rows) or a
    path to that run's Parquet file. `file_path` overrides the `file_path`
    column stamped on every row (e.g. the object's real GCS key); when
    omitted it defaults to `source`'s own path, or `""` for an in-memory
    table with no path of its own.
    """
    return detail_from_parts(run_detail_parts(source, file_path=file_path))


def detail_from_parts(parts: RunDetailParts) -> RunDetail:
    """One run's :class:`RunDetail` from its projected lists; raises unless they hold
    exactly one run."""
    run_rows = parts.runs
    if len(run_rows) != 1:
        raise ValueError(f"expected exactly one run in the source, found {len(run_rows)}")
    return RunDetail(
        run=run_rows[0],
        steps=parts.steps,
        vectors=parts.vectors,
        measurements=parts.measurements,
        inputs=parts.inputs,
        outputs=parts.outputs,
    )


class RunDetailParts(BaseModel):
    """The lists :func:`run_detail` assembles, before its one-run check; a list not
    asked for (``only``) is empty. ``runs`` holds every run row in the source."""

    model_config = ConfigDict(extra="forbid")

    runs: list[RunRow] = []
    steps: list[StepRow] = []
    vectors: list[VectorRow] = []
    measurements: list[MeasurementRow] = []
    inputs: list[InputRow] = []
    outputs: list[OutputRow] = []


_ALL_PARTS = frozenset({"runs", "steps", "vectors", "measurements", "inputs", "outputs"})


def _has_io_entries(table: pa.Table, column: str) -> bool:
    """Whether any carrier row has an entry in the nested ``column`` list."""
    if column not in table.column_names:
        return False
    return any(entries for entries in table.column(column).to_pylist())


def run_detail_parts(
    source: pa.Table | str | Path,
    *,
    file_path: str | None = None,
    only: frozenset[str] = _ALL_PARTS,
    con: duckdb.DuckDBPyConnection | None = None,
) -> RunDetailParts:
    """The shared projections behind :func:`run_detail`, optionally limited to the
    lists named in ``only`` (a subset of ``runs, steps, vectors, measurements,
    inputs, outputs``): each is one DuckDB query with a fixed planning cost, so a
    caller that knows some can't have rows (the live pusher re-projecting one sweep
    bucket) skips them. Same SQL, same models — only fewer of them run. The IO lists
    also skip their query when no carrier row has an entry.

    ``con``: a caller-owned in-memory connection to run the queries on, for a caller that
    projects many small tables (the live pusher) and would otherwise pay a connect each
    time. It is left open, with ``source`` unregistered; the caller closes it and should
    drop it after an error. Omitted, a connection is opened and closed per call."""
    table, default_file_path = _as_table(source)
    resolved_file_path = default_file_path if file_path is None else file_path
    owned = con is None
    if con is None:
        con = duckdb.connect(":memory:")
    try:
        src = _source_sql(con, table, resolved_file_path)
        out = RunDetailParts()
        if "runs" in only:
            out.runs = _rows(con, runs_select(src), RunRow)
        if "steps" in only:
            out.steps = _rows(con, mp.steps_projection_select(src), StepRow)
        if "vectors" in only:
            out.vectors = _rows(con, mp.vectors_projection_select(src), VectorRow)
        if "measurements" in only:
            out.measurements = _rows(con, mp.measurements_projection_select(src), MeasurementRow)
        if "inputs" in only and _has_io_entries(table, "inputs"):
            out.inputs = _rows(con, mp.inputs_projection_select(src), InputRow)
        if "outputs" in only and _has_io_entries(table, "outputs"):
            out.outputs = _rows(con, mp.outputs_projection_select(src), OutputRow)
        return out
    finally:
        if owned:
            con.close()
        else:
            with contextlib.suppress(duckdb.Error):
                con.unregister("run_src")


def derive_run(source: pa.Table | str | Path, *, file_path: str | None = None) -> DerivedRun:
    """The cloud ingest read model (plan-ingest-derivation.md §1.2, §2.2) —
    the run header, slim runs/measurements/steps rows (docs/48 D3, D19), and
    this run's catalog deltas, computed by TesterKit's own shared projections
    over `source`.

    Same `source`/`file_path` contract as :func:`run_detail`.
    """
    table, default_file_path = _as_table(source)
    resolved_file_path = default_file_path if file_path is None else file_path
    con = duckdb.connect(":memory:")
    try:
        src = _source_sql(con, table, resolved_file_path)
        run_rows = _rows(con, runs_select(src), RunRow)
        if len(run_rows) != 1:
            raise ValueError(f"expected exactly one run in the source, found {len(run_rows)}")
        runs_slim = _rows(con, runs_slim_select(src), RunSlimRow)
        measurements = _rows(con, measurements_slim_select(src), MeasurementSlimRow)
        steps_slim = _rows(con, steps_slim_select(src), StepSlimRow)
        inputs_src = mp.inputs_projection_select(src)
        measurements_src = mp.measurements_projection_select(src)
        # The per-attempt rows are projected once, and each row's input set text and code
        # computed once into a second Arrow table (without the nested inputs) that the run
        # summary and the input-set catalog both read (registered, not copied into a DuckDB
        # table).
        at_rest_table = con.sql(measurements_at_rest_select(src)).to_arrow_table()
        con.register("at_rest_rows", at_rest_table)
        con.register(
            "summary_rows",
            con.sql(with_input_set("SELECT * FROM at_rest_rows")).to_arrow_table(),
        )
        summary_rows = "SELECT * FROM summary_rows"
        catalog = CatalogDelta(
            steps=_rows(con, steps_catalog_select(src), StepsCatalogRow),
            measurements=_rows(con, measurements_catalog_select(src), MeasurementsCatalogRow),
            inputs=_rows(con, inputs_catalog_select(src), InputsCatalogRow),
            outputs=_rows(con, outputs_catalog_select(src), OutputsCatalogRow),
            runs=_rows(con, runs_catalog_select(src), RunsCatalogRow),
            inputs_measurements=_rows(
                con,
                inputs_measurements_catalog_select(inputs_src, measurements_src),
                InputsMeasurementsCatalogRow,
            ),
            input_sets=_rows(con, input_sets_catalog_over(summary_rows), InputSetsCatalogRow),
            measurement_combinations=_rows(
                con,
                measurement_combinations_catalog_over(summary_rows),
                MeasurementCombinationsCatalogRow,
            ),
            station_days=_rows(con, station_days_catalog_select(src), StationDaysCatalogRow),
        )
        return DerivedRun(
            run=run_rows[0],
            runs=runs_slim,
            measurements=measurements,
            steps=steps_slim,
            catalog=catalog,
            runs_at_rest=_rows(con, runs_at_rest_select(src), RunAtRestRow),
            steps_at_rest=_rows(con, steps_at_rest_select(src), StepAtRestRow),
            measurements_at_rest=_validated(at_rest_table, MeasurementAtRestRow),
            measurements_run_summary=_rows(
                con,
                measurements_run_summary_over(summary_rows, vector_attempts_select(src)),
                MeasurementRunSummaryRow,
            ),
        )
    finally:
        con.close()


# --------------------------------------------------------------------------- #
# Registry + fingerprints (plan-ingest-derivation.md §1.3)                    #
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class ReadModelSpec:
    """One read model's identity for fingerprinting: its SQL builder, output
    column tuple, and a manual mapping-version escape hatch (the same
    residual edge `testerkit_server.fingerprints` documents for Python-side
    mapping changes the hashed SQL text wouldn't otherwise catch). A plain
    dataclass, not a Pydantic model — it holds a function reference, not
    validated data."""

    name: str
    builder: Callable[..., str]
    columns: tuple[tuple[str, ColumnType], ...]
    mapping_version: str
    builder_arity: int = 1


# Never actually run as SQL — every builder only needs a syntactically
# irrelevant `source_sql` placeholder to build its SELECT text; fingerprinting
# is a pure string operation, matching `testerkit_server.fingerprints`'s own
# `_SOURCE_PLACEHOLDER` convention.
_SOURCE_PLACEHOLDER = "__SOURCE__"

READ_MODELS: dict[str, ReadModelSpec] = {
    "runs": ReadModelSpec(
        name="runs",
        builder=runs_select,
        columns=RUNS_COLUMNS,
        mapping_version="1",
    ),
    "steps": ReadModelSpec(
        name="steps",
        builder=mp.steps_projection_select,
        columns=mp.STEPS_COLUMNS,
        mapping_version="1",
    ),
    "vectors": ReadModelSpec(
        name="vectors",
        builder=mp.vectors_projection_select,
        columns=mp.VECTORS_COLUMNS,
        mapping_version="1",
    ),
    "measurements": ReadModelSpec(
        name="measurements",
        builder=mp.measurements_projection_select,
        columns=mp.MEASUREMENTS_COLUMNS,
        mapping_version="1",
    ),
    "inputs": ReadModelSpec(
        name="inputs",
        builder=mp.inputs_projection_select,
        columns=mp.IO_TABLE_COLUMNS,
        mapping_version="1",
    ),
    "outputs": ReadModelSpec(
        name="outputs",
        builder=mp.outputs_projection_select,
        columns=mp.IO_TABLE_COLUMNS,
        mapping_version="1",
    ),
    "measurements_slim": ReadModelSpec(
        name="measurements_slim",
        builder=measurements_slim_select,
        columns=MEASUREMENTS_SLIM_COLUMNS,
        mapping_version="1",
    ),
    "runs_slim": ReadModelSpec(
        name="runs_slim",
        builder=runs_slim_select,
        columns=RUNS_SLIM_COLUMNS,
        mapping_version="1",
    ),
    "steps_slim": ReadModelSpec(
        name="steps_slim",
        builder=steps_slim_select,
        columns=STEPS_SLIM_COLUMNS,
        mapping_version="1",
    ),
    "runs_at_rest": ReadModelSpec(
        name="runs_at_rest",
        builder=runs_at_rest_select,
        columns=RUNS_AT_REST_COLUMNS,
        mapping_version="1",
    ),
    "steps_at_rest": ReadModelSpec(
        name="steps_at_rest",
        builder=steps_at_rest_select,
        columns=STEPS_AT_REST_COLUMNS,
        mapping_version="1",
    ),
    "measurements_at_rest": ReadModelSpec(
        name="measurements_at_rest",
        builder=measurements_at_rest_select,
        columns=MEASUREMENTS_AT_REST_COLUMNS,
        mapping_version="1",
    ),
    "steps_catalog": ReadModelSpec(
        name="steps_catalog",
        builder=steps_catalog_select,
        columns=STEPS_CATALOG_COLUMNS,
        mapping_version="1",
    ),
    "measurements_run_summary": ReadModelSpec(
        name="measurements_run_summary",
        builder=measurements_run_summary_select,
        columns=MEASUREMENTS_RUN_SUMMARY_COLUMNS,
        mapping_version="1",
    ),
    # The source is a per-run summary relation, not a run's Parquet; the fingerprint covers
    # both dialects of the fold.
    "measurements_day_summary": ReadModelSpec(
        name="measurements_day_summary",
        builder=_day_summary_fingerprint_select,
        columns=MEASUREMENTS_DAY_SUMMARY_COLUMNS,
        mapping_version="1",
    ),
    "input_sets_catalog": ReadModelSpec(
        name="input_sets_catalog",
        builder=input_sets_catalog_select,
        columns=INPUT_SETS_CATALOG_COLUMNS,
        mapping_version="1",
    ),
    "measurement_combinations_catalog": ReadModelSpec(
        name="measurement_combinations_catalog",
        builder=measurement_combinations_catalog_select,
        columns=MEASUREMENT_COMBINATIONS_CATALOG_COLUMNS,
        mapping_version="1",
    ),
    "station_days_catalog": ReadModelSpec(
        name="station_days_catalog",
        builder=station_days_catalog_select,
        columns=STATION_DAYS_CATALOG_COLUMNS,
        mapping_version="1",
    ),
    "measurements_catalog": ReadModelSpec(
        name="measurements_catalog",
        builder=measurements_catalog_select,
        columns=MEASUREMENTS_CATALOG_COLUMNS,
        mapping_version="1",
    ),
    "inputs_catalog": ReadModelSpec(
        name="inputs_catalog",
        builder=inputs_catalog_select,
        columns=INPUTS_CATALOG_COLUMNS,
        mapping_version="1",
    ),
    "outputs_catalog": ReadModelSpec(
        name="outputs_catalog",
        builder=outputs_catalog_select,
        columns=OUTPUTS_CATALOG_COLUMNS,
        mapping_version="1",
    ),
    "runs_catalog": ReadModelSpec(
        name="runs_catalog",
        builder=runs_catalog_select,
        columns=RUNS_CATALOG_COLUMNS,
        mapping_version="1",
    ),
    "inputs_measurements_catalog": ReadModelSpec(
        name="inputs_measurements_catalog",
        builder=inputs_measurements_catalog_select,
        columns=INPUTS_MEASUREMENTS_CATALOG_COLUMNS,
        mapping_version="1",
        builder_arity=2,
    ),
}


def _builder_sql_for_fingerprint(spec: ReadModelSpec) -> str:
    if spec.builder_arity == 2:
        return spec.builder(_SOURCE_PLACEHOLDER, _SOURCE_PLACEHOLDER)
    return spec.builder(_SOURCE_PLACEHOLDER)


def _column_type_token(kind: ColumnType) -> str:
    """Render one column's :data:`ColumnType` for the fingerprint payload: a
    scalar BigQuery type name unchanged, or — for a nested-struct column
    like `inputs` (a tuple of its own (name, type) sub-columns) —
    `ARRAY<STRUCT<name:type, ...>>`, so the fingerprint text also documents
    the physical BigQuery shape a change would force the server to rebuild."""
    if isinstance(kind, str):
        return kind
    inner = ", ".join(f"{sub_name}:{sub_kind}" for sub_name, sub_kind in kind)
    return f"ARRAY<STRUCT<{inner}>>"


def read_model_fingerprint(name: str) -> str:
    """Content-address of the `name` read model (plan-ingest-derivation.md
    §1.3): `sha256(builder SQL text + column name:type tuple + mapping
    version + source schema version)`. Extends
    `testerkit_server.fingerprints._hash`'s SQL-text-plus-version pattern
    (read for reference, never imported — testerkit does not depend on
    testerkit-server) with the model's column tuple and
    `schema_versions.CURRENT_SCHEMA_VERSION[SchemaStore.RUNS]` (the schema of
    the run Parquet every builder here reads), so a change to either the SQL
    OR the declared output shape OR the source schema forks the fingerprint.
    """
    spec = READ_MODELS[name]
    sql = _builder_sql_for_fingerprint(spec)
    normalized_sql = " ".join(sql.split())
    cols = "|".join(
        f"{col_name}:{_column_type_token(col_type)}" for col_name, col_type in spec.columns
    )
    schema_version = CURRENT_SCHEMA_VERSION[SchemaStore.RUNS]
    payload = "\n".join(
        [
            "--sql--",
            normalized_sql,
            "--cols--",
            cols,
            "--map--",
            spec.mapping_version,
            "--schema--",
            schema_version,
        ]
    )
    return hashlib.sha256(payload.encode()).hexdigest()
