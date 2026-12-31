"""Canonical Arrow schema contract shared across all backends.

Defines the measurement schema, type inference for dynamic columns,
and helpers for constructing validated Arrow tables. Any backend
(Parquet, Flight, NATS) imports from here rather than defining its own
schema.
"""

from datetime import datetime
from typing import Any

import pyarrow as pa

from testerkit.data.backends._row_helpers import (
    INSTRUMENT_STRUCT_FIELDS,
    IO_FIELDS,
    MEASUREMENT_STRUCT_FIELDS,
)
from testerkit.data.schema_versions import CURRENT_SCHEMA_VERSION, SchemaStore

__all__ = [
    "RUN_ROW_SCHEMA",
    "SCHEMA_VERSION",
    "INSTRUMENT_STRUCT_FIELDS",
    "_INSTRUMENT_LIST",
    "_INSTRUMENT_STRUCT",
    "_IO_LIST",
    "_MEASUREMENT_LIST",
    "_MEASUREMENT_STRUCT",
    "_SCHEMA_DICT",
    "_build_write_schema",
    "table_from_rows",
]

# Runs parquet footer stamp. Sourced from the central registry (one home);
# see ``testerkit.data.schema_versions`` for the SemVer / migration contract.
SCHEMA_VERSION = CURRENT_SCHEMA_VERSION[SchemaStore.RUNS]

# EAV IO struct — the nested at-rest representation of one input / output
# entry. ``value_type`` selects which ``value_*`` field holds the value. Field
# names must match ``_row_helpers.IO_FIELDS`` / the encoder (guarded below).
_IO_STRUCT = pa.struct(
    [
        ("name", pa.string()),
        ("value_type", pa.string()),
        ("value_int", pa.int64()),
        ("value_float", pa.float64()),
        ("value_bool", pa.bool_()),
        ("value_str", pa.string()),
        ("value_datetime", pa.timestamp("us", tz="UTC")),
        ("value_json", pa.string()),
        ("unit", pa.string()),
        ("uut_pin", pa.string()),
        ("source_method", pa.string()),
    ]
)
assert [f.name for f in _IO_STRUCT] == list(IO_FIELDS), (
    "schemas._IO_STRUCT drifted from _row_helpers.IO_FIELDS"
)
_IO_LIST = pa.list_(_IO_STRUCT)

# Nested measurement struct — the at-rest representation of one measurement,
# carried in the vector row's ``measurements`` LIST. Field names must match
# ``_row_helpers.MEASUREMENT_STRUCT_FIELDS`` (guarded below). The daemon
# UNNESTs these into the flat measurement fact at ingest.
_MEASUREMENT_STRUCT = pa.struct(
    [
        ("name", pa.string()),
        ("value", pa.float64()),
        ("unit", pa.string()),
        ("outcome", pa.string()),
        ("measured_at", pa.timestamp("us", tz="UTC")),
        ("limit_low", pa.float64()),
        ("limit_high", pa.float64()),
        ("limit_nominal", pa.float64()),
        ("limit_comparator", pa.string()),
        ("characteristic", pa.string()),
        ("spec_ref", pa.string()),
        ("uut_pin", pa.string()),
        ("fixture_connection", pa.string()),
        ("instrument_role", pa.string()),
        ("instrument_channel", pa.string()),
    ]
)
assert [f.name for f in _MEASUREMENT_STRUCT] == list(MEASUREMENT_STRUCT_FIELDS), (
    "schemas._MEASUREMENT_STRUCT drifted from _row_helpers.MEASUREMENT_STRUCT_FIELDS"
)
_MEASUREMENT_LIST = pa.list_(_MEASUREMENT_STRUCT)

# Instrument inventory struct — the at-rest representation of one instrument
# connected during a run. Carried as a ``LIST<STRUCT>`` on every row
# (dense, self-describing). The daemon UNNESTs these into the flat
# ``instruments_materialized`` table for queries. Field names must match
# ``_row_helpers.INSTRUMENT_STRUCT_FIELDS`` (guarded below).
_INSTRUMENT_STRUCT = pa.struct(
    [
        ("role", pa.string()),
        ("definition", pa.string()),
        ("driver", pa.string()),
        ("resource_name", pa.string()),
        ("protocol", pa.string()),
        ("manufacturer", pa.string()),
        ("model", pa.string()),
        ("serial_number", pa.string()),
        ("firmware", pa.string()),
        ("cal_due", pa.string()),
        ("cal_last", pa.string()),
        ("cal_certificate", pa.string()),
        ("cal_lab", pa.string()),
        ("mocked", pa.bool_()),
        ("identity_source", pa.string()),
        ("cal_source", pa.string()),
        ("connected", pa.bool_()),
    ]
)
assert [f.name for f in _INSTRUMENT_STRUCT] == list(INSTRUMENT_STRUCT_FIELDS), (
    "schemas._INSTRUMENT_STRUCT drifted from _row_helpers.INSTRUMENT_STRUCT_FIELDS"
)
_INSTRUMENT_LIST = pa.list_(_INSTRUMENT_STRUCT)

# Canonical row schema for the unified per-run parquet — a chronological
# telling of the run. Every row carries an explicit ``record_type``
# discriminator with one of three values:
#   * ``record_type = 'run'`` — one row per run; run / UUT / station /
#     environment context. Step / vector columns are NULL.
#   * ``record_type = 'step'`` — one step-execution, keyed ``(step_path,
#     step_retry, vector_outer_index)``; carries code identity + timing +
#     rolled-up outcome, and its OWN ``inputs``/``outputs``/``measurements``
#     (a non-looping step can have zero vector rows — the step row carries
#     its own data, no synthesized scope vector). ``vector_index`` is always
#     NULL on this row kind.
#   * ``record_type = 'vector'`` — one condition-point execution carrier: a
#     swept step's own sweep variant, or an in-body ``vectors`` loop
#     iteration. Holds the ``inputs``/``outputs`` IO lists and the nested
#     ``measurements`` list for that execution; ``vector_index`` is its own
#     0..N position.
#
# ``inputs`` / ``outputs`` are nested ``LIST<STRUCT<io>>`` columns (see
# ``_IO_STRUCT``), not wide ``in_*``/``out_*`` columns; the DuckDB daemon
# UNNESTs them into the honestly-named ``inputs``/``outputs`` EAV tables (one
# per role, no ``role`` column) for queries. ``measurements`` is a nested
# ``LIST<STRUCT>`` on the vector row; the daemon UNNESTs it into the flat
# measurement fact for queries.
RUN_ROW_SCHEMA = pa.schema(
    [
        # Discriminator — 'run', 'step', or 'vector'
        ("record_type", pa.string()),
        # Identity & timing
        ("session_id", pa.string()),
        ("run_id", pa.string()),
        ("site_index", pa.int64()),
        ("site_name", pa.string()),
        ("run_started_at", pa.timestamp("us", tz="UTC")),
        ("run_ended_at", pa.timestamp("us", tz="UTC")),
        ("step_name", pa.string()),
        ("step_index", pa.int64()),
        ("step_path", pa.string()),
        ("step_started_at", pa.timestamp("us", tz="UTC")),
        ("step_ended_at", pa.timestamp("us", tz="UTC")),
        ("step_target", pa.string()),
        ("step_type", pa.string()),
        # Which list of its sequence the step sat in: ``setup``, ``main`` or ``cleanup``;
        # NULL for a plain pytest run. Additive, nullable.
        ("step_section", pa.string()),
        ("step_markers", pa.string()),
        # step_retry: 0-based outer (item) retry — pytest-rerunfailures rerun
        # count of this step. Distinct from vector_retry (the inner per-vector
        # retry). Both stamp every execution so a rerun is a distinct row.
        ("step_retry", pa.int64()),
        ("vector_index", pa.int64()),
        ("vector_outer_index", pa.int64()),
        ("vector_retry", pa.int64()),
        ("vector_started_at", pa.timestamp("us", tz="UTC")),
        ("vector_ended_at", pa.timestamp("us", tz="UTC")),
        # Who
        ("operator_id", pa.string()),
        ("operator_name", pa.string()),
        # UUT
        ("uut_serial_number", pa.string()),
        ("uut_part_number", pa.string()),
        ("uut_revision", pa.string()),
        ("uut_lot_number", pa.string()),
        ("uut_identity_source", pa.string()),
        # Part
        ("part_definition", pa.string()),
        ("part_name", pa.string()),
        ("part_revision", pa.string()),
        # Station
        ("station_definition", pa.string()),
        ("station_name", pa.string()),
        ("station_location", pa.string()),
        ("station_hostname", pa.string()),
        ("station_serial_number", pa.string()),
        ("station_manufacturer", pa.string()),
        ("station_model", pa.string()),
        # Machine — a random uuid4 identifying the physical controller (one
        # per machine, shared across every project on it); distinct from
        # ``station_definition`` (config-assigned test-station identity). Additive,
        # nullable — old parquet predates it and null-fills via
        # ``union_by_name`` (schema_versions.py's additive-column note).
        ("machine_id", pa.string()),
        # SHA-256 of the run's run_config.yaml. Additive, nullable, like ``machine_id``.
        ("config_hash", pa.string()),
        ("run_config_uri", pa.string()),
        # Station local time at the run's start: minutes east of UTC (decides the summary
        # day) and the IANA zone name (label only). Additive, nullable, like ``machine_id``.
        ("station_utc_offset_minutes", pa.int32()),
        ("station_timezone", pa.string()),
        # Fixture
        ("fixture_definition", pa.string()),
        ("fixture_serial_number", pa.string()),
        ("fixture_manufacturer", pa.string()),
        ("fixture_model", pa.string()),
        # Test context
        ("test_phase", pa.string()),
        ("run_rehearsal", pa.bool_()),
        ("sequence_id", pa.string()),
        ("profile_id", pa.string()),
        ("project_name", pa.string()),
        ("git_commit", pa.string()),
        ("git_branch", pa.string()),
        ("git_remote", pa.string()),
        # Rollup
        ("step_outcome", pa.string()),
        ("vector_outcome", pa.string()),
        ("run_outcome", pa.string()),
        # Why the record ended as it did — any explicitly stated reason, on any outcome
        # (skip reason, error text, termination cause, ``fail("…")`` text). One column per
        # level, named like the outcome columns; NULL when none was stated. The run's is
        # filled only when the run ended abnormally.
        ("step_message", pa.string()),
        ("vector_message", pa.string()),
        ("run_message", pa.string()),
        # Environment traceability
        ("python_version", pa.string()),
        ("testerkit_version", pa.string()),
        ("env_fingerprint", pa.string()),
        # Dynamic attributes — nested EAV IO lists (see _row_helpers). Names are
        # values inside the structs, so there is no column explosion.
        ("inputs", _IO_LIST),
        ("outputs", _IO_LIST),
        # Nested measurements on the vector row; the daemon UNNESTs these into
        # the flat measurement fact at ingest.
        ("measurements", _MEASUREMENT_LIST),
        # Instrument inventory on every row (dense, self-describing); the daemon
        # UNNESTs these into the flat ``instruments_materialized`` table.
        ("instruments", _INSTRUMENT_LIST),
    ],
    # Stamp the schema itself with its version (like events' ``_IPC_SCHEMA``), so
    # every table built with ``schema=RUN_ROW_SCHEMA`` carries the stamp by
    # construction — the real write path overrides this metadata with the fuller
    # ``_build_parquet_metadata`` dict (still schema_version), and fixtures that
    # write directly are stamped automatically instead of silently unstamped.
    metadata={b"schema_version": SCHEMA_VERSION.encode()},
)

_SCHEMA_DICT = {f.name: f.type for f in RUN_ROW_SCHEMA}

# Columns added after the first run Parquet was written, additive and nullable (no schema-version
# bump). A file written before one existed lacks it, and every read boundary adds it as a typed
# NULL (`read_models.pad_additive_columns`, the daemon's `_runs_parquet_source`), so an old run
# reads as "not recorded" (no offset: its UTC day).
ADDITIVE_RUN_COLUMNS: tuple[str, ...] = (
    "machine_id",
    "config_hash",
    "run_config_uri",
    "station_utc_offset_minutes",
    "station_timezone",
    "step_message",
    "vector_message",
    "run_message",
    "step_section",
    "run_rehearsal",
)


def _infer_type_from_value(value: Any) -> pa.DataType:
    """Infer Arrow type from a Python value. None → string (safe default)."""
    if value is None:
        return pa.string()
    if isinstance(value, bool):
        return pa.bool_()
    if isinstance(value, (int, float)):
        return pa.float64()
    if isinstance(value, datetime):
        return pa.timestamp("us", tz="UTC")
    if isinstance(value, list):
        return pa.list_(pa.string())
    return pa.string()


def _build_write_schema(rows: list[dict[str, Any]]) -> pa.Schema:
    """Build complete Arrow schema: fixed canonical + dynamic columns.

    Fixed columns (including the nested ``inputs``/``outputs`` IO lists and
    the ``instruments`` struct list) use ``RUN_ROW_SCHEMA`` types. Any other
    stray column is inferred from its first non-None value. Passed to
    ``pa.Table.from_pylist()`` so Arrow validates at construction time.

    Single pass over rows to collect keys and first non-None values.
    """
    first_values: dict[str, Any] = {}
    all_keys: set[str] = set()
    for row in rows:
        for k, v in row.items():
            all_keys.add(k)
            if k not in first_values and v is not None:
                first_values[k] = v

    fields: list[pa.Field] = []
    used: set[str] = set()

    # Fixed columns first, in canonical order
    for field in RUN_ROW_SCHEMA:
        if field.name in all_keys:
            fields.append(field)
            used.add(field.name)

    # Remaining dynamic columns inferred from values
    for key in sorted(all_keys - used):
        fields.append(pa.field(key, _infer_type_from_value(first_values.get(key))))

    # Carry the version stamp (as RUN_ROW_SCHEMA does), so tables built from this
    # dynamic schema are stamped by construction. The real write path overrides
    # with the fuller _build_parquet_metadata dict; direct writers are covered.
    return pa.schema(fields, metadata={b"schema_version": SCHEMA_VERSION.encode()})


def table_from_rows(rows: list[dict[str, Any]], schema: pa.Schema) -> pa.Table:
    """Build a PyArrow Table from row dicts against ``schema``.

    Wraps ``pa.Table.from_pylist`` so a build failure carries row context.
    """
    try:
        return pa.Table.from_pylist(rows, schema=schema)
    except (pa.ArrowInvalid, pa.ArrowTypeError, pa.ArrowNotImplementedError) as exc:
        raise pa.ArrowInvalid(f"Cannot build measurement table from rows: {exc}") from exc
