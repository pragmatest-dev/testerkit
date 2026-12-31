"""Shared row-building helpers for the parquet backend.

Produces denormalized rows with run-level and measurement-level fields.
This module extracts the common logic so new columns only need to be
added in one place.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

from testerkit.data._catalog_keys import file_name_part
from testerkit.data._json_numbers import dumps_numbers, fits_int64, loads_numbers
from testerkit.data.models import Measurement, TestRun, TestVector
from testerkit.data.ref import classify_value, is_ref
from testerkit.environment import EnvironmentSnapshot
from testerkit.models.test_config import sweep_layer_rows

_log = logging.getLogger(__name__)

try:
    import importlib.util as _ilu

    HAS_NUMPY = _ilu.find_spec("numpy") is not None
except (ImportError, ValueError):
    HAS_NUMPY = False

# Canonical list of instrument struct field names for the at-rest
# ``instruments`` LIST<STRUCT> column. Lives here (data layer) so the
# daemon and parquet backend can import it without pulling in the
# execution framework.
INSTRUMENT_STRUCT_FIELDS: tuple[str, ...] = (
    "role",
    "definition",
    "driver",
    "resource_name",
    "protocol",
    "manufacturer",
    "model",
    "serial_number",
    "firmware",
    "cal_due",
    "cal_last",
    "cal_certificate",
    "cal_lab",
    "mocked",
    "identity_source",
    "cal_source",
    "connected",
)

# Prefix for path references in output columns (legacy, use file:// URIs)
REF_PATH_PREFIX = "_ref/"

# Vector ID prefix length for filename namespacing in _ref/ directories.
VECTOR_ID_LENGTH = 8

# EAV IO struct — the at-rest nested representation of one input / output
# entry. ``value_type`` is the value-type discriminator that selects which
# ``value_*`` field holds the value. The Arrow struct type in
# ``schemas._IO_STRUCT`` must match these names (guarded there).
IO_FIELDS: tuple[str, ...] = (
    "name",
    "value_type",
    "value_int",
    "value_float",
    "value_bool",
    "value_str",
    "value_datetime",
    "value_json",
    "unit",
    "uut_pin",
    "source_method",
)

# How a value written by code was captured; the other marks (``operator``, ``auto_answer``)
# come from a prompt answer.
DEFAULT_SOURCE_METHOD = "code"

# Fields of the at-rest nested measurement struct carried on the vector row.
MEASUREMENT_STRUCT_FIELDS: tuple[str, ...] = (
    "name",
    "value",
    "unit",
    "outcome",
    "measured_at",
    "limit_low",
    "limit_high",
    "limit_nominal",
    "limit_comparator",
    "characteristic",
    "spec_ref",
    "uut_pin",
    "fixture_connection",
    "instrument_role",
    "instrument_channel",
)

# Flat measurement scalar columns — present on the flat-fact / overlay / export
# row, but dropped from the at-rest parquet (at rest a measurement lives in the
# vector row's nested ``measurements`` list, not as flat columns).
_MEASUREMENT_SCALAR_FIELDS: frozenset[str] = frozenset(
    {
        "measurement_name",
        "measured_at",
        "measurement_value",
        "measurement_unit",
        "measurement_outcome",
        "limit_low",
        "limit_high",
        "limit_nominal",
        "limit_comparator",
        "characteristic",
        "spec_ref",
        "uut_pin",
        "fixture_connection",
        "instrument_role",
        "instrument_channel",
    }
)


def _decode_io_map(map_value: dict | list | None) -> dict[str, Any]:
    """Decode one query-time ``inputs_map``/``outputs_map`` VARCHAR map into a dict.

    Shared by :meth:`RunStore.get_measurements` and
    :meth:`StepsQuery._rows_from` / ``list_for_session``. Each call site
    receives the map as either a plain ``dict`` (DuckDB Arrow conversion) or
    a list of ``(key, value)`` tuples. ``None`` keys or values are skipped.
    VARCHAR values are coerced: ``"true"``/``"false"`` → ``bool``; numeric
    strings → ``float``.

    Replaces the old merged, ``in_``/``out_``-prefixed ``dynamic_attrs`` MAP
    decode (projection-normalization, 0.3.1) — callers now get one map per
    role (no prefix, no split) and call this once per map.
    """
    out: dict[str, Any] = {}
    if not map_value:
        return out
    pairs = map_value.items() if isinstance(map_value, dict) else map_value
    for k, v in pairs:
        if k is None or v is None:
            continue
        out[k] = _coerce_io_map_value(v)
    return out


def _decode_io_maps(
    inputs_map: dict | list | None,
    outputs_map: dict | list | None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Decode a ``(inputs_map, outputs_map)`` pair into ``(inputs, outputs)`` dicts."""
    return _decode_io_map(inputs_map), _decode_io_map(outputs_map)


def _coerce_io_map_value(v: Any) -> Any:
    """Coerce an inputs_map/outputs_map VARCHAR value to its native Python type."""
    if not isinstance(v, str):
        return v
    if v == "true":
        return True
    if v == "false":
        return False
    try:
        number = float(v)
        # A float rounds a whole number beyond 2**53, so that one stays an exact int.
        # Only a text that the int gives back: "0012..." is a serial number, not that number.
        if abs(number) >= 2**53 and v.removeprefix("-").isdigit():
            whole = int(v)
            if abs(whole) > 2**53 and str(whole) == v:
                return whole
    except ValueError:
        return v
    return number


def _as_utc(value: datetime) -> datetime:
    """Normalise a datetime to tz-aware UTC (assume UTC if naive)."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _io_entry(
    name: str,
    value: Any,
    unit: str | None = None,
    uut_pin: str | None = None,
    source_method: str | None = None,
) -> dict[str, Any]:
    """Encode one ``(name, value)`` into an EAV IO struct dict.

    ``observation_kind`` routes the value to exactly one ``value_*`` field;
    the others stay ``None``. ``unit`` carries the optional engineering unit;
    ``uut_pin`` carries the pin this observation belongs to (or None = all pins);
    ``source_method`` is how the value was captured (``code`` unless stated).
    """
    value_type = observation_kind(value)
    entry: dict[str, Any] = dict.fromkeys(IO_FIELDS)
    entry["name"] = name
    entry["value_type"] = value_type
    entry["unit"] = unit
    entry["uut_pin"] = uut_pin
    entry["source_method"] = source_method or DEFAULT_SOURCE_METHOD
    if value_type == "bool":
        entry["value_bool"] = bool(value)
    elif value_type == "int":
        number = int(value)
        # One that the 64-bit column can't hold is written as its digits (Y342).
        if fits_int64(number):
            entry["value_int"] = number
        else:
            entry["value_str"] = str(number)
    elif value_type == "float":
        entry["value_float"] = float(value)
    elif value_type == "datetime":
        entry["value_datetime"] = _as_utc(value)
    elif value_type in ("str", "uri"):
        entry["value_str"] = str(value)
    elif is_json_kind(value_type):
        entry["value_json"] = dumps_numbers(value, default=str)
    else:  # other:*
        entry["value_str"] = repr(value)
    return entry


def encode_io_structs(
    values: dict[str, Any],
    units: dict[str, str] | None = None,
    pins: dict[str, str] | None = None,
    source_methods: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Encode an inputs or outputs dict into a list of IO structs.

    ``units`` maps a slot name to its engineering unit; ``pins`` maps a slot
    name to its ``uut_pin``; ``source_methods`` maps a slot name to how it was
    captured (a name not listed is ``code``). All ride into the IO entry's named fields.
    """
    units = units or {}
    pins = pins or {}
    source_methods = source_methods or {}
    return [
        _io_entry(name, value, units.get(name), pins.get(name), source_methods.get(name))
        for name, value in values.items()
    ]


def int_value(value_int: int | None, value_str: str | None) -> int | None:
    """The whole number of a ``int`` IO entry: ``value_int``, and when that is empty, the
    digits in ``value_str``."""
    if value_int is not None:
        return value_int
    return None if value_str is None else int(value_str)


def _io_value(entry: dict[str, Any]) -> Any:
    """Inverse of :func:`_io_entry` — read the value from its IO entry by ``value_type``."""
    value_type = entry.get("value_type")
    if value_type == "bool":
        return entry.get("value_bool")
    if value_type == "int":
        return int_value(entry.get("value_int"), entry.get("value_str"))
    if value_type == "float":
        return entry.get("value_float")
    if value_type == "datetime":
        return entry.get("value_datetime")
    if is_json_kind(value_type):
        raw = entry.get("value_json")
        return loads_numbers(raw) if raw is not None else None
    return entry.get("value_str")  # str, uri, other:*


def decode_io_structs(entries: list[dict[str, Any]] | None) -> dict[str, Any]:
    """Decode a list of IO structs back into a ``{name: value}`` dict."""
    return {entry["name"]: _io_value(entry) for entry in (entries or [])}


def _to_datetime(value: Any) -> datetime | None:
    """Coerce a value to ``datetime`` if possible, else ``None``.

    Accepts a ``datetime`` (returned as-is), an ISO-8601 string (parsed
    via ``datetime.fromisoformat``), or anything else (``None``).
    Malformed strings return ``None`` rather than raising.
    """
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None
    return None


class RunParquetRow(BaseModel):
    """A single denormalized row for streaming and storage.

    Three row kinds, distinguished by the explicit ``record_type``
    discriminator:

    * ``record_type = 'run'`` — one row per run; carries run-level
      identity / UUT / station / fixture / environment context. Step
      and vector columns are NULL. Provides an addressable
      "runs table" within the unified per-run parquet (lakehouse
      adopters can ``WHERE record_type = 'run'`` for clean ingest).
    * ``record_type = 'step'`` — one per ``(step_path, step_retry,
      vector_outer_index)`` execution; carries code identity + timing +
      rolled-up outcome. ``vector_index`` is always NULL on this row kind.
    * ``record_type = 'vector'`` — one execution carrier; holds the
      ``inputs``/``outputs`` IO lists and the nested ``measurements``
      list for that execution.

    Run rows are keyed by ``run_id``; steps and vectors share grain
    ``(run_id, step_path, step_retry, vector_outer_index)`` — a step row's
    own ``vector_index`` is always NULL, while its vector rows carry
    ``vector_index`` 0..N within that same grain.
    """

    model_config = ConfigDict(extra="forbid")

    # Discriminator. ``measurement`` is the flat one-row-per-measurement fact
    # (the overlay / export shape + what the daemon UNNESTs into
    # ``measurements_materialized``); its ``vector_index`` mirrors its carrier
    # (NULL for an ambient/step-scope measurement, 0..N for a vector-scope one).
    record_type: Literal["run", "step", "vector", "measurement"]

    # Session / run identity
    session_id: str
    run_id: str
    # None only pre-RunStarted-correlation (see the ``run_started is None``
    # placeholder branch below) — a streaming transient, never a persisted
    # "no site" state. Corrected to ``run_started.site_index`` (always 0+)
    # once RunStarted arrives.
    site_index: int | None = None
    site_name: str | None = None
    run_started_at: datetime | None = None
    run_ended_at: datetime | None = None

    # Operator
    operator_id: str | None = None
    operator_name: str | None = None

    # UUT
    uut_serial_number: str
    uut_part_number: str | None = None
    uut_revision: str | None = None
    uut_lot_number: str | None = None
    uut_identity_source: str | None = None

    # Part
    part_definition: str | None = None
    part_name: str | None = None
    part_revision: str | None = None

    # Station — id is None for bringup tier (no station YAML loaded)
    station_definition: str | None = None
    station_name: str | None = None
    station_location: str | None = None
    station_hostname: str | None = None
    station_serial_number: str | None = None
    station_manufacturer: str | None = None
    station_model: str | None = None
    # Station local time at the run's start (minutes east of UTC; IANA name for labels).
    station_utc_offset_minutes: int | None = None
    station_timezone: str | None = None

    # Machine — a random uuid4 identifying the physical controller (one per
    # machine, shared across every project on it), sourced from
    # ``get_or_create_machine_id()`` rather than station config. Distinct
    # from ``station_definition``.
    machine_id: str | None = None

    # SHA-256 of the run's run_config.yaml.
    config_hash: str | None = None
    run_config_uri: str | None = None

    # Fixture
    fixture_definition: str | None = None
    fixture_serial_number: str | None = None
    fixture_manufacturer: str | None = None
    fixture_model: str | None = None

    # Test context
    test_phase: str | None = None
    run_rehearsal: bool | None = None
    sequence_id: str | None = None
    profile_id: str | None = None
    project_name: str | None = None
    git_commit: str | None = None
    git_branch: str | None = None
    git_remote: str | None = None

    # Environment traceability
    python_version: str | None = None
    testerkit_version: str | None = None
    env_fingerprint: str | None = None

    # Step/vector context
    step_name: str
    step_index: int
    step_path: str = ""
    step_started_at: datetime | None = None
    step_ended_at: datetime | None = None
    step_target: str | None = None
    step_type: str | None = None
    step_section: str | None = None
    step_markers: str | None = None
    # 0-based outer (item) retry — pytest-rerunfailures rerun count of this
    # step. On step + scope-vector rows; NULL on run/measurement rows. The
    # inner per-vector retry is ``vector_retry``.
    step_retry: int | None = None
    # NULL on step rows (step.vector_index is always NULL at rest).
    vector_index: int | None = None
    # The vector_index of the outer (class-level) vector a step or vector
    # record belongs to; NULL for top-level steps.
    vector_outer_index: int | None = None
    # 0-based retry counter — 0 for the first execution, N for the Nth retry.
    # Per-measurement (NULL on step / run rows). Companion to ``RetryConfig.max_retries``
    # which bounds the count (max_retries=0 → no retries; max_retries=N → up to N retries).
    vector_retry: int | None = None
    vector_started_at: datetime | None = None
    vector_ended_at: datetime | None = None

    # Measurement payload — populated only when record_type == 'measurement'.
    measurement_name: str | None = None
    measured_at: datetime | None = None
    measurement_value: float | None = None
    measurement_unit: str | None = None
    measurement_outcome: str | None = None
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

    # Outcomes (cascade rollups: measurement → vector → step → run)
    step_outcome: str | None = None
    vector_outcome: str | None = None
    run_outcome: str | None = None

    # Why the record ended as it did (any explicitly stated reason); one per level.
    step_message: str | None = None
    vector_message: str | None = None
    run_message: str | None = None

    # Dynamic namespaced columns
    inputs: dict[str, Any] = Field(default_factory=dict)
    outputs: dict[str, Any] = Field(default_factory=dict)
    instruments: list[dict[str, Any]] = Field(default_factory=list)
    # Optional per-site engineering unit for inputs / outputs (name → unit),
    # flowed into the IO entry's ``unit`` field at encode time.
    input_units: dict[str, str] = Field(default_factory=dict)
    output_units: dict[str, str] = Field(default_factory=dict)
    output_pins: dict[str, str] = Field(default_factory=dict)
    # How each input / output was captured (name → ``operator`` / ``auto_answer`` / ``code``).
    input_source_methods: dict[str, str] = Field(default_factory=dict)
    output_source_methods: dict[str, str] = Field(default_factory=dict)
    # Nested measurements carried on the vector row (LIST<STRUCT>).
    measurements: list[dict[str, Any]] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_grain_invariant(self) -> RunParquetRow:
        """Enforce the grain law: ``vector_index IS NULL`` ⟺ the logical step.

        A ``vector`` row is a real condition point and ALWAYS carries a concrete
        ``vector_index`` (0..N); ``run`` and ``step`` rows are the ambient /
        logical grain and carry NULL. ``measurement`` rows mirror their carrier
        (NULL = ambient, 0..N = vector-scope) and are unconstrained. This makes
        a malformed row — e.g. a ``vector`` with NULL index — impossible to
        construct, rather than a silent leak into a grain-typed query later.
        """
        if self.record_type == "vector" and self.vector_index is None:
            raise ValueError(
                "record_type='vector' requires a concrete vector_index (0..N); "
                "NULL vector_index marks the logical step grain"
            )
        if self.record_type in ("run", "step") and self.vector_index is not None:
            raise ValueError(
                f"record_type='{self.record_type}' requires vector_index=None "
                f"(NULL ⟺ the logical step / ambient grain); got {self.vector_index}"
            )
        return self

    def to_flat_dict(self, *, at_rest: bool = False) -> dict[str, Any]:
        """Flatten to denormalized dict for the Parquet write boundary.

        ``inputs`` / ``outputs`` are encoded as nested EAV IO structs
        (``LIST<STRUCT>``; see :func:`encode_io_structs`) under the
        ``inputs`` / ``outputs`` keys. ``input_units`` / ``output_units``
        ride into each IO entry's ``unit`` field. ``instruments`` passes
        through as a ``list[dict]`` (nested LIST<STRUCT> at rest).

        ``at_rest=True`` drops the flat measurement scalar columns: at rest a
        measurement lives in the vector row's nested ``measurements`` list, not
        as flat columns. The flat-fact path (overlay / export) keeps them.

        Datetime values are left as ``datetime`` objects — callers must
        serialise them at the actual write boundary (e.g. ``.isoformat()``).
        """
        exclude = {
            "inputs",
            "outputs",
            "input_units",
            "output_units",
            "output_pins",
            "input_source_methods",
            "output_source_methods",
        }
        if at_rest:
            exclude |= _MEASUREMENT_SCALAR_FIELDS
        row = self.model_dump(exclude=exclude)
        row["inputs"] = encode_io_structs(
            self.inputs, self.input_units, source_methods=self.input_source_methods
        )
        row["outputs"] = encode_io_structs(
            self.outputs, self.output_units, self.output_pins, self.output_source_methods
        )
        return row


def build_run_metadata(test_run: TestRun) -> dict[str, Any]:
    """Extract run-level metadata fields from a TestRun.

    These fields are identical on every row in a run.  Returns raw
    Python objects (datetime, str, None) — callers that need JSON
    serialisation should post-process timestamps.
    """
    return {
        "session_id": str(test_run.session_id),
        "run_id": str(test_run.run_id),
        "site_index": test_run.site_index,
        "site_name": test_run.site_name,
        "run_started_at": test_run.started_at,
        "run_ended_at": test_run.ended_at,
        # WHO
        "operator_id": test_run.operator_id,
        "operator_name": test_run.operator_name,
        # UUT
        "uut_serial_number": test_run.uut.uut_serial_number,
        "uut_part_number": test_run.uut.uut_part_number,
        "uut_revision": test_run.uut.uut_revision,
        "uut_lot_number": test_run.uut.uut_lot_number,
        # Part
        "part_definition": test_run.part_definition,
        "part_name": test_run.part_name,
        "part_revision": test_run.part_revision,
        # Station
        "station_definition": test_run.station_definition,
        "station_name": test_run.station_name,
        "station_serial_number": test_run.station_serial_number,
        "station_location": test_run.station_location,
        "station_hostname": test_run.station_hostname,
        "station_utc_offset_minutes": test_run.station_utc_offset_minutes,
        "station_timezone": test_run.station_timezone,
        # Machine
        "machine_id": test_run.machine_id,
        "config_hash": test_run.config_hash,
        "run_config_uri": test_run.run_config_uri,
        # Fixture
        "fixture_definition": test_run.fixture_definition,
        # Test context
        "test_phase": test_run.test_phase,
        "run_rehearsal": test_run.run_rehearsal,
        "sequence_id": test_run.sequence_id,
        "profile_id": test_run.profile_id,
        "project_name": test_run.project_name,
        "git_commit": test_run.git_commit,
        "git_branch": test_run.git_branch,
        "git_remote": test_run.git_remote,
        # Environment traceability (scalars from environment snapshot)
        **_env_columns(test_run.environment_json),
    }


def _env_columns(environment_json: str | None) -> dict[str, str | None]:
    """Extract queryable environment columns from the JSON snapshot."""
    if not environment_json:
        return {"python_version": None, "testerkit_version": None, "env_fingerprint": None}

    snapshot = EnvironmentSnapshot.model_validate_json(environment_json)
    return {
        "python_version": snapshot.python_version,
        "testerkit_version": snapshot.testerkit_version,
        "env_fingerprint": snapshot.lockfile_hash,
    }


def run_context_from_run_started(
    run_started: Any | None,
    event: Any,
    *,
    include_env: bool = False,
) -> dict[str, Any]:
    """Run-level context kwargs derived from a cached ``RunStarted`` event.

    Streaming-path counterpart to :func:`build_run_metadata` (which
    operates on a ``TestRun`` model).

    ``event`` supplies the row's ``run_id`` (a measurement event may carry
    it before ``RunStarted`` arrives). When ``run_started`` is ``None``
    (events arrived before RunStarted), falls back to a sparse dict with
    placeholder defaults.

    Set ``include_env=True`` to include environment columns
    (``python_version``, ``testerkit_version``, ``env_fingerprint``). The
    measurement schema exposes them; the steps schema does not.
    """
    if run_started is None:
        kwargs: dict[str, Any] = {
            "session_id": str(event.session_id),
            "run_id": str(event.run_id) if event.run_id else "",
            "site_index": None,
            "site_name": None,
            "run_started_at": None,
            "run_ended_at": None,
            "operator_id": None,
            "operator_name": None,
            "uut_serial_number": "unknown",
            "uut_part_number": None,
            "uut_revision": None,
            "uut_lot_number": None,
            "uut_identity_source": None,
            "part_definition": None,
            "part_name": None,
            "part_revision": None,
            "station_definition": "unknown",
            "station_name": None,
            "station_location": None,
            "station_hostname": None,
            "station_serial_number": None,
            "station_manufacturer": None,
            "station_model": None,
            "station_utc_offset_minutes": None,
            "station_timezone": None,
            "machine_id": None,
            "config_hash": None,
            "run_config_uri": None,
            "fixture_definition": None,
            "fixture_serial_number": None,
            "fixture_manufacturer": None,
            "fixture_model": None,
            "test_phase": None,
            "run_rehearsal": None,
            "sequence_id": None,
            "profile_id": None,
            "project_name": None,
            "git_commit": None,
            "git_branch": None,
            "git_remote": None,
        }
    else:
        kwargs = {
            "session_id": str(run_started.session_id),
            "run_id": str(event.run_id) if event.run_id else "",
            "site_index": run_started.site_index,
            "site_name": run_started.site_name,
            "run_started_at": run_started.occurred_at,
            "run_ended_at": None,
            "operator_id": run_started.operator_id,
            "operator_name": run_started.operator_name,
            "uut_serial_number": run_started.uut_serial_number,
            "uut_part_number": run_started.uut_part_number,
            "uut_revision": run_started.uut_revision,
            "uut_lot_number": run_started.uut_lot_number,
            "uut_identity_source": run_started.uut_identity_source,
            "part_definition": run_started.part_definition,
            "part_name": run_started.part_name,
            "part_revision": run_started.part_revision,
            "station_definition": run_started.station_definition,
            "station_name": run_started.station_name,
            "station_location": run_started.station_location,
            "station_hostname": run_started.station_hostname,
            "station_serial_number": run_started.station_serial_number,
            "station_manufacturer": run_started.station_manufacturer,
            "station_model": run_started.station_model,
            "station_utc_offset_minutes": run_started.station_utc_offset_minutes,
            "station_timezone": run_started.station_timezone,
            "machine_id": run_started.machine_id,
            "config_hash": run_started.config_hash,
            "run_config_uri": run_started.run_config_uri,
            "fixture_definition": run_started.fixture_definition,
            "fixture_serial_number": run_started.fixture_serial_number,
            "fixture_manufacturer": run_started.fixture_manufacturer,
            "fixture_model": run_started.fixture_model,
            "test_phase": run_started.test_phase,
            "run_rehearsal": run_started.run_rehearsal,
            "sequence_id": run_started.sequence_id,
            "profile_id": run_started.profile_id,
            "project_name": run_started.project_name,
            "git_commit": run_started.git_commit,
            "git_branch": run_started.git_branch,
            "git_remote": run_started.git_remote,
        }
    if include_env:
        env_json = run_started.environment_json if run_started else None
        kwargs.update(_env_columns(env_json))
    return kwargs


def build_measurement_fields(measurement: Measurement) -> dict[str, Any]:
    """Extract measurement-level fields from a Measurement."""
    return {
        "measurement_name": measurement.name,
        "measured_at": measurement.measured_at,
        "measurement_value": measurement.value,
        "measurement_unit": measurement.unit,
        # measurement.outcome is contractually set by log_measurement
        # (RuntimeError raised in execution/run_scope.py if None reaches here).
        "measurement_outcome": measurement.outcome.value if measurement.outcome else None,
        # Limits
        "limit_low": measurement.limit_low,
        "limit_high": measurement.limit_high,
        "limit_nominal": measurement.limit_nominal,
        "limit_comparator": measurement.limit_comparator,
        # Spec traceability
        "characteristic": measurement.characteristic,
        "spec_ref": measurement.spec_ref,
        # Signal path
        "uut_pin": measurement.uut_pin,
        "fixture_connection": measurement.fixture_connection,
        "instrument_role": measurement.instrument_role,
        "instrument_channel": measurement.instrument_channel,
    }


def build_measurement_struct(measurement: Measurement) -> dict[str, Any]:
    """Encode a Measurement into the at-rest nested struct on the vector row.

    Field order/names must match ``MEASUREMENT_STRUCT_FIELDS`` (and
    ``schemas._MEASUREMENT_STRUCT``, guarded there).
    """
    return {
        "name": measurement.name,
        "value": measurement.value,
        "unit": measurement.unit,
        "outcome": measurement.outcome.value if measurement.outcome else None,
        "measured_at": measurement.measured_at,
        "limit_low": measurement.limit_low,
        "limit_high": measurement.limit_high,
        "limit_nominal": measurement.limit_nominal,
        "limit_comparator": measurement.limit_comparator,
        "characteristic": measurement.characteristic,
        "spec_ref": measurement.spec_ref,
        "uut_pin": measurement.uut_pin,
        "fixture_connection": measurement.fixture_connection,
        "instrument_role": measurement.instrument_role,
        "instrument_channel": measurement.instrument_channel,
    }


def build_input_columns(vector: TestVector) -> dict[str, Any]:
    """Build inputs dict from vector params.

    Keys are unprefixed (e.g. ``"vin"``); the result is encoded as the
    ``inputs`` IO struct list by ``to_flat_dict()``.
    """
    cols: dict[str, Any] = {}

    for param, value in vector.params.items():
        if param.startswith("_"):
            continue
        cols[param] = value

    return cols


def observation_kind(value: Any) -> str:
    """Classify a value into its EAV value-type tag.

    Returns the type as Python writes it (``int``, ``float``, ``bool``, ``str``, ``datetime``,
    ``list[float]``, ``list[list[float]]``, ``list``, ``dict``), or ``uri`` / ``other:*``. It is
    stored as the ``value_type`` field, and :func:`_io_entry` routes the value to its
    ``value_*`` field by it.

    URIs (``channel://`` and ``file://``) are tagged ``"uri"`` even
    though they're ``str`` — keeps a claim-check ref distinct from a free
    string (both share the ``value_str`` field, disambiguated by ``value_type``).
    """
    if is_ref(value):
        return "uri"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    if isinstance(value, str):
        return "str"
    if isinstance(value, datetime):
        return "datetime"
    if isinstance(value, list):
        return _list_kind(value)
    if isinstance(value, dict):
        return "dict"
    return f"other:{type(value).__name__}"


_LEAF_KINDS = frozenset({"bool", "int", "float", "str", "datetime"})


def _list_kind(values: list[Any]) -> str:
    """``list[float]`` and ``list[list[float]]`` for a list of one type, else ``list`` (Y368)."""
    kinds = {observation_kind(v) for v in values}
    if len(kinds) != 1:
        return "list"
    kind = kinds.pop()
    if kind in _LEAF_KINDS or (kind.startswith("list[") and not kind.startswith("list[list[")):
        return f"list[{kind}]"
    return "list"


def is_json_kind(value_type: str | None) -> bool:
    """Whether a value of this ``value_type`` is saved as JSON text, in ``value_json``."""
    return value_type == "dict" or (value_type or "").startswith("list")


def build_output_columns(
    vector: TestVector,
    ref_saver: Callable[[str, str, Any], str] | None = None,
) -> dict[str, Any]:
    """Build outputs dict from vector observations.

    Keys are unprefixed (e.g. ``"temperature"``); the result is encoded as
    the ``outputs`` IO struct list by ``to_flat_dict()``.

    By the time this runs, observations already contain URIs (from
    Context.observe() writing to ChannelStore) or inline scalars.

    Routing:
    - **ref URI** (``channel://``, ``file://``) → pass through as-is
    - **scalar** → inline value
    - **blob** → ``ref_saver()`` → ``file://`` URI, or ``repr()``
    """
    cols: dict[str, Any] = {}

    for key, value in vector.observations.items():
        if key.startswith("_"):
            continue

        # Already a URI (from proxy or context.observe writing to stores)
        if is_ref(value):
            cols[key] = value
            continue

        vtype = classify_value(value)

        if vtype == "scalar":
            cols[key] = value
        elif vtype == "blob" and ref_saver is not None:
            cols[key] = ref_saver(str(vector.id)[:VECTOR_ID_LENGTH], key, value)
        elif isinstance(value, (list, dict)):
            cols[key] = value
        elif ref_saver is not None:
            cols[key] = ref_saver(str(vector.id)[:VECTOR_ID_LENGTH], key, value)
        else:
            cols[key] = repr(value)

    return cols


def save_ref_to_dir(ref_dir: Path, vector_id: str, key: str, value: Any) -> str:
    """Save observation data to a _ref/ directory and return the reference path.

    Both materialization paths use this helper to save out-of-row
    artifacts alongside the parquet (the ``_ref/`` sibling directory
    convention). The dispatch table itself lives in
    :mod:`testerkit.data.files.serializers` (build item 12); this
    helper just owns the ``_ref/`` filename / URI shape.

    Args:
        ref_dir: Target directory for reference files.
        vector_id: Vector ID prefix.
        key: Key name for the data.
        value: Data to save. Routed through
            :func:`~testerkit.data.files.serializers.find_serializer`
            — see that module for the convention table and the
            ``testerkit_serialize`` / :func:`register_serializer`
            extension points.

    Returns:
        Reference string like ``"file://_ref/abc123_waveform.npz"``.
    """
    from testerkit.data.files.serializers import find_serializer

    serializer = find_serializer(value)
    # Path values: source suffix wins over the serializer's default
    # ``.bin`` so e.g. ``capture.tdms`` stays ``.tdms`` on disk.
    if isinstance(value, Path):
        ext = value.suffix or serializer.extension
    else:
        ext = serializer.extension
    filename = f"{vector_id}_{file_name_part(key, prefix=f'{vector_id}_', suffix=ext)}{ext}"
    serializer.write(value, ref_dir / filename)
    return f"file://{REF_PATH_PREFIX}{filename}"


def build_run_row(
    *,
    run_context: dict[str, Any],
    run_outcome: str | None,
    run_ended_at: datetime | None,
    instruments: list[dict[str, Any]],
    run_message: str | None = None,
    inputs: dict[str, Any] | None = None,
    outputs: dict[str, Any] | None = None,
    input_units: dict[str, str] | None = None,
    output_units: dict[str, str] | None = None,
    output_pins: dict[str, str] | None = None,
    input_source_methods: dict[str, str] | None = None,
    output_source_methods: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Build the single ``record_type = 'run'`` row for a parquet.

    Carries run-level identity / UUT / station / fixture / environment
    columns. Step and measurement columns stay NULL. Provides an
    addressable run-row inside the unified per-run parquet so lakehouse
    adopters can ``WHERE record_type = 'run'`` for clean ingest into a
    ``runs`` table without ``SELECT DISTINCT`` over the denormalized
    step + measurement rows.

    Conventionally written first in the parquet so readers / row-group
    pruners reach the run identity at the start of the file.
    """
    ctx = dict(run_context)
    ctx["run_ended_at"] = run_ended_at
    row = RunParquetRow(
        record_type="run",
        **ctx,
        # Step / vector context: NULL on run rows. ``step_name`` and
        # ``step_index`` are required-non-None on the model so they
        # carry sentinel "" / 0 values.
        step_name="",
        step_index=0,
        step_path="",
        step_started_at=None,
        step_ended_at=None,
        step_target=None,
        step_type=None,
        step_section=None,
        step_markers=None,
        step_outcome=None,
        vector_index=None,
        vector_retry=None,
        # Measurement payload: NULL on run rows.
        measurement_name=None,
        run_outcome=run_outcome,
        run_message=run_message,
        inputs=dict(inputs or {}),
        outputs=dict(outputs or {}),
        input_units=dict(input_units or {}),
        output_units=dict(output_units or {}),
        output_pins=dict(output_pins or {}),
        input_source_methods=dict(input_source_methods or {}),
        output_source_methods=dict(output_source_methods or {}),
        instruments=instruments,
    )
    return row.to_flat_dict(at_rest=True)


def build_step_row(
    *,
    run_context: dict[str, Any],
    entry: dict[str, Any],
    run_outcome: str | None,
    run_ended_at: datetime | None,
    instruments: list[dict[str, Any]],
    run_message: str | None = None,
) -> dict[str, Any]:
    """Build one ``record_type = 'step'`` row from a step manifest entry.

    Single source of truth for step-row construction. Used by BOTH the
    streaming subscriber path
    (``materialize_run_to_parquet``) and the batch path
    (``ParquetBackend._append_step_rows``) so the on-disk shape is
    identical regardless of which writer produced it.

    Every ``(step_path, vector_index)`` pair gets a step row — including
    pairs that also have measurement rows. Step rows are independent of
    measurements; queries count steps via
    ``COUNT(*) FILTER (WHERE record_type = 'step')`` instead of
    deduping over measurement rows.

    ``run_context`` is the dict returned by ``build_run_metadata`` or
    ``run_context_from_run_started`` (with ``run_ended_at`` overridden
    by the caller for the streaming case). ``entry`` is one step
    manifest entry as produced by ``step_entry_dict`` /
    ``_append_not_started``.
    """
    ctx = dict(run_context)
    ctx["run_ended_at"] = run_ended_at
    raw_vi = entry.get("vector_index")
    raw_idx = entry.get("index")
    row = RunParquetRow(
        record_type="step",
        **ctx,
        step_name=entry.get("name") or "",
        step_index=int(raw_idx) if raw_idx is not None else 0,
        step_path=entry.get("step_path") or "",
        step_started_at=_to_datetime(entry.get("started_at")),
        step_ended_at=_to_datetime(entry.get("ended_at")),
        step_target=entry.get("step_target"),
        step_type=entry.get("step_type"),
        step_section=entry.get("step_section"),
        step_markers=entry.get("markers"),
        step_outcome=entry.get("outcome"),
        step_message=entry.get("message"),
        step_retry=entry.get("step_retry") or 0,
        vector_index=raw_vi,
        vector_outer_index=entry.get("vector_outer_index"),
        vector_retry=None,
        measurement_name=None,
        run_outcome=run_outcome,
        run_message=run_message,
        inputs=dict(entry.get("inputs") or {}),
        outputs=dict(entry.get("outputs") or {}),
        input_units=dict(entry.get("input_units") or {}),
        output_units=dict(entry.get("output_units") or {}),
        output_pins=dict(entry.get("output_pins") or {}),
        input_source_methods=dict(entry.get("input_source_methods") or {}),
        output_source_methods=dict(entry.get("output_source_methods") or {}),
        measurements=entry.get("measurements") or [],
        instruments=instruments,
    )
    return row.to_flat_dict(at_rest=True)


def build_vector_row(
    *,
    run_context: dict[str, Any],
    entry: dict[str, Any],
    run_outcome: str | None,
    run_ended_at: datetime | None,
    instruments: list[dict[str, Any]],
    run_message: str | None = None,
) -> dict[str, Any]:
    """Build one ``record_type = 'vector'`` row from a vector manifest entry.

    Vector rows are the leaf carriers for ALL emitted VectorStarted/VectorEnded
    events — Mode-1 (parametrize outer), class-outer sweeps, and Mode-2
    in-body iterations (the ``vectors`` fixture / ``run_vector`` loop). Each
    carries the iteration's own ``(step_path, vector_index, retry)`` identity,
    ``inputs`` (this iteration's conditions), ``outputs``, nested
    ``measurements``, and ``vector_outcome``. ``measurement_*`` scalar
    columns are NULL (measurements live in the nested list).

    ``entry`` is one vector manifest entry as produced by
    ``vector_entry_dict``. Mirrors :func:`build_step_row` so both record
    kinds share the same write boundary.
    """
    ctx = dict(run_context)
    ctx["run_ended_at"] = run_ended_at
    raw_vi = entry.get("vector_index")
    raw_retry = entry.get("retry")
    raw_idx = entry.get("index")
    row = RunParquetRow(
        record_type="vector",
        **ctx,
        step_name=entry.get("name") or "",
        step_index=int(raw_idx) if raw_idx is not None else 0,
        step_path=entry.get("step_path") or "",
        step_started_at=_to_datetime(entry.get("step_started_at")),
        step_ended_at=_to_datetime(entry.get("step_ended_at")),
        step_target=entry.get("step_target"),
        step_type=entry.get("step_type"),
        step_section=entry.get("step_section"),
        step_markers=entry.get("markers"),
        step_outcome=None,
        step_retry=entry.get("step_retry") or 0,
        # A vector row MUST have a concrete index (0..N) — vector_entry_dict
        # always supplies one; a None here is a real bug, caught loudly by
        # RunParquetRow._check_grain_invariant rather than masked as vector 0.
        vector_index=raw_vi,
        vector_outer_index=entry.get("vector_outer_index"),
        vector_retry=raw_retry if raw_retry is not None else 0,
        vector_started_at=_to_datetime(entry.get("started_at")),
        vector_ended_at=_to_datetime(entry.get("ended_at")),
        vector_outcome=entry.get("outcome"),
        vector_message=entry.get("message"),
        measurement_name=None,
        run_outcome=run_outcome,
        run_message=run_message,
        inputs=dict(entry.get("inputs") or {}),
        outputs=dict(entry.get("outputs") or {}),
        input_units=dict(entry.get("input_units") or {}),
        output_units=dict(entry.get("output_units") or {}),
        output_pins=dict(entry.get("output_pins") or {}),
        input_source_methods=dict(entry.get("input_source_methods") or {}),
        output_source_methods=dict(entry.get("output_source_methods") or {}),
        measurements=entry.get("measurements") or [],
        instruments=instruments,
    )
    return row.to_flat_dict(at_rest=True)


def vector_entry_dict(
    *,
    index: int,
    name: str,
    step_target: str | None,
    step_type: str | None,
    step_path: str,
    markers: str | None,
    step_started_at: datetime | None,
    step_ended_at: datetime | None,
    vector_index: int,
    vector_outer_index: int | None = None,
    retry: int,
    step_retry: int = 0,
    step_section: str | None = None,
    outcome: str | None,
    message: str | None = None,
    started_at: datetime | None,
    ended_at: datetime | None,
    inputs: dict[str, Any] | None = None,
    outputs: dict[str, Any] | None = None,
    input_units: dict[str, str] | None = None,
    output_units: dict[str, str] | None = None,
    output_pins: dict[str, str] | None = None,
    input_source_methods: dict[str, str] | None = None,
    output_source_methods: dict[str, str] | None = None,
    measurements: list[dict[str, Any]] | None = None,
    instrument_records: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Single source of truth for one in-body vector manifest entry's shape.

    Distinct from :func:`step_entry_dict` — a vector entry keys on
    ``(step_path, vector_outer_index, vector_index, retry)`` and carries
    vector-grain timing and outcome. ``step_retry`` is the enclosing step's
    outer (item) attempt. Timestamps are serialised here.
    """
    return {
        "index": index,
        "name": name,
        "step_target": step_target,
        "step_type": step_type,
        "step_section": step_section,
        "step_path": step_path,
        "markers": markers,
        "step_started_at": step_started_at.isoformat() if step_started_at else None,
        "step_ended_at": step_ended_at.isoformat() if step_ended_at else None,
        "vector_index": vector_index,
        "vector_outer_index": vector_outer_index,
        "retry": retry,
        "step_retry": step_retry,
        "outcome": outcome,
        "message": message,
        "started_at": started_at.isoformat() if started_at else None,
        "ended_at": ended_at.isoformat() if ended_at else None,
        "inputs": inputs or {},
        "outputs": outputs or {},
        "input_units": input_units or {},
        "output_units": output_units or {},
        "output_pins": output_pins or {},
        "input_source_methods": input_source_methods or {},
        "output_source_methods": output_source_methods or {},
        "measurements": measurements or [],
        "instrument_records": instrument_records or [],
    }


def step_entry_dict(
    *,
    index: int,
    name: str,
    step_target: str | None,
    step_type: str | None,
    step_path: str,
    description: str | None,
    markers: str | None,
    outcome: str | None,
    message: str | None = None,
    started_at: datetime | None,
    ended_at: datetime | None,
    vector_index: int | None = None,
    vector_outer_index: int | None = None,
    inputs: dict[str, Any] | None = None,
    outputs: dict[str, Any] | None = None,
    input_units: dict[str, str] | None = None,
    output_units: dict[str, str] | None = None,
    output_pins: dict[str, str] | None = None,
    input_source_methods: dict[str, str] | None = None,
    output_source_methods: dict[str, str] | None = None,
    measurements: list[dict[str, Any]] | None = None,
    measurement_count: int,
    step_retry: int = 0,
    step_section: str | None = None,
    instrument_records: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Single source of truth for one step manifest entry's shape.

    Shared by the batch path (``ParquetBackend._append_step_rows``) and the
    streaming path (``EventAccumulator._build_step_results_from_events``);
    both pre-compute their values and pass them as kwargs. Timestamps are
    serialised here, ``duration_seconds`` derived from start/end.

    ``vector_index`` is always NULL at rest (step rows never carry their
    own sweep index). ``vector_outer_index`` identifies which outer (class-
    level) vector this step ran inside; NULL for top-level steps.
    """
    duration_seconds: float | None = None
    if started_at and ended_at:
        duration_seconds = (ended_at - started_at).total_seconds()
    return {
        "index": index,
        "name": name,
        "step_target": step_target,
        "step_type": step_type,
        "step_section": step_section,
        "step_path": step_path,
        "description": description,
        "markers": markers,
        "outcome": outcome,
        "message": message,
        "started_at": started_at.isoformat() if started_at else None,
        "ended_at": ended_at.isoformat() if ended_at else None,
        "duration_seconds": duration_seconds,
        "vector_index": vector_index,
        "vector_outer_index": vector_outer_index,
        "inputs": inputs or {},
        "outputs": outputs or {},
        "input_units": input_units or {},
        "output_units": output_units or {},
        "output_pins": output_pins or {},
        "input_source_methods": input_source_methods or {},
        "output_source_methods": output_source_methods or {},
        "measurements": measurements or [],
        "measurement_count": measurement_count,
        "step_retry": step_retry,
        "instrument_records": instrument_records or [],
    }


def _not_started_name(step_target: str, step_path: str | int) -> str:
    """A never-ran step's name: the node id's tail, or the step's own name for a sequence step."""
    tail = step_target.rsplit("::", 1)[-1]
    leaf = str(step_path).rsplit("/", 1)[-1]
    return tail if not leaf or tail.split("[", 1)[0] == leaf else leaf


def planned_passes(item: dict[str, JsonValue]) -> list[int | None]:
    """The ``vector_outer_index`` of each planned pass of a plan entry.

    A step outside every swept group runs one pass (``None``). Otherwise the passes are the
    rows of its ``outer_sweeps`` layers, expanded here, never stored one per pass.
    """
    layers = item.get("outer_sweeps")
    if not isinstance(layers, list) or not layers:
        return [None]
    rows = _plan_sweep_rows([layer for layer in layers if isinstance(layer, dict)], item)
    return [None] if rows is None else list(range(len(rows)))


def _plan_sweep_rows(
    layers: list[dict[str, JsonValue]], item: dict[str, JsonValue]
) -> list[dict[str, Any]] | None:
    """The rows of a plan entry's sweep layers; ``None`` (and a warning naming the entry) when
    they do not expand. A plan entry comes from any producer, so a bad one costs its own
    sweep records, never the run's whole materialization."""
    try:
        return sweep_layer_rows(layers)
    except (ValueError, TypeError, KeyError, StopIteration) as exc:
        _log.warning("plan entry %r has sweeps that do not expand: %s", item.get("step_path"), exc)
        return None


def _call_reason(call_reasons: dict[str, str], step_path: str) -> str | None:
    """``not started: <why>`` for a step at or inside a call that a ``stop`` inside ended."""
    parts = step_path.split("/")
    for depth in range(len(parts), 0, -1):
        reason = call_reasons.get("/".join(parts[:depth]))
        if reason:
            return f"not started: {reason}"
    return None


def _append_not_started(
    manifest: list[dict[str, Any]],
    collected_items: list[dict[str, JsonValue]],
    executed_passes: set[tuple[tuple[str, str], int | None]],
    not_started_message: str | None = None,
    shared_paths: set[str] | None = None,
) -> None:
    """Append ``planned`` entries for each planned pass of a step that never started.

    A step the plan marks skipped (narrowed away at collection) is a SKIPPED record with its
    reason; any other is not-started, with ``not_started_message`` saying why.

    Used by the streaming path
    (``EventAccumulator._build_step_results_from_events``); the offline
    batch path (``ParquetBackend._append_step_rows``) writes exactly the
    steps present on the ``TestRun`` and has no separate not-started notion.

    The plan holds one entry per step; its passes are expanded from the entry
    (:func:`planned_passes`). A pass gets a "not-started" entry iff its
    ``((step_path, step_target), vector_outer_index)`` did not appear in the executed events,
    the target "" for a path not in ``shared_paths`` (tests of one file only).
    """
    shared_paths = shared_paths or set()
    # A call a ``stop`` inside ended says why on its own row; the rows of the call that never
    # started carry that reason, not the run's.
    call_reasons = {
        str(m["step_path"]): str(m["message"])
        for m in manifest
        if m.get("step_type") == "sequence" and m.get("message")
    }
    for position, ci in enumerate(collected_items):
        raw_index = ci.get("step_index")
        # The one index rule: a step's position in the plan, as the producer assigned it.
        index = raw_index if isinstance(raw_index, int) else position
        raw_target = ci.get("step_target")
        step_target = raw_target if isinstance(raw_target, str) else ""
        raw_path = ci.get("step_path")
        step_path = raw_path if isinstance(raw_path, str) else ""
        raw_type = ci.get("step_type")
        step_type = raw_type if isinstance(raw_type, str) else "test"
        raw_section = ci.get("step_section")
        step_section = raw_section if isinstance(raw_section, str) else None
        raw_skip = ci.get("skip_reason")
        skip_reason = raw_skip if isinstance(raw_skip, str) else None
        node = (step_path, step_target if step_path in shared_paths else "")
        for outer in planned_passes(ci):
            if (node, outer) in executed_passes:
                continue
            manifest.append(
                {
                    "index": index,
                    "name": _not_started_name(step_target, step_path),
                    "step_target": step_target,
                    "step_type": step_type,
                    "step_section": step_section,
                    "step_path": step_path,
                    "description": None,
                    # No outcome stamped — the absence IS the receipt
                    # that this step did not start (the row was collected
                    # but its turn never came). Display layer renders
                    # "Not Started" for outcome=None at finalize time.
                    # An empty reason is a call whose steps are all skipped: SKIPPED, no message.
                    "outcome": "skipped" if skip_reason is not None else None,
                    "message": (skip_reason or None)
                    if skip_reason is not None
                    else _call_reason(call_reasons, step_path) or not_started_message,
                    "started_at": None,
                    "ended_at": None,
                    # A never-ran marker is the logical step grain (vector_index NULL),
                    # in the pass it was planned for.
                    "vector_index": None,
                    "vector_outer_index": outer,
                    "inputs": {},
                    "outputs": {},
                    "measurement_count": 0,
                    "step_retry": 0,
                }
            )


def planned_vector_placeholders(
    collected_items: list[dict[str, JsonValue]],
    executed_vectors: set[tuple[tuple[str, str], int | None, int]],
    step_index_of: dict[tuple[tuple[str, str], int | None], int],
    not_started_message: str | None,
    shared_paths: set[str],
) -> list[dict[str, Any]]:
    """Vector entries for every planned sweep point that never ran.

    Each is expanded from the plan entry's sweep definitions (never stored per point): no
    outcome, the point's values (with its pass's outer values) as ``inputs``, and the
    not-started message. A vector's index runs on across the passes of its step, as a
    running vector's does. ``executed_vectors`` holds ``(node, outer, vector_index)``
    of every vector that started or ended; ``step_index_of`` maps ``(node, outer)`` to
    the index of the step record the placeholder sits under. A skipped step has none. A
    ``node`` is ``(step_path, step_target)``, the target "" for a path not in
    ``shared_paths``.
    """
    out: list[dict[str, Any]] = []
    # The vector indices that ran, once per (step, pass) rather than scanned per pass.
    ran_by_pass: dict[tuple[tuple[str, str], int | None], set[int]] = {}
    for ran_node, o, vi in executed_vectors:
        ran_by_pass.setdefault((ran_node, o), set()).add(vi)
    for ci in collected_items:
        layers = ci.get("sweeps")
        if not isinstance(layers, list) or not layers or ci.get("skip_reason") is not None:
            continue
        raw_path = ci.get("step_path")
        step_path = raw_path if isinstance(raw_path, str) else ""
        raw_target = ci.get("step_target")
        step_target = raw_target if isinstance(raw_target, str) else ""
        raw_type = ci.get("step_type")
        step_type = raw_type if isinstance(raw_type, str) else "test"
        raw_section = ci.get("step_section")
        step_section = raw_section if isinstance(raw_section, str) else None
        points = _plan_sweep_rows([layer for layer in layers if isinstance(layer, dict)], ci)
        raw_outer = ci.get("outer_sweeps")
        outer_layers = (
            [layer for layer in raw_outer if isinstance(layer, dict)]
            if isinstance(raw_outer, list)
            else []
        )
        outer_rows = _plan_sweep_rows(outer_layers, ci) if outer_layers else [{}]
        if points is None or outer_rows is None:
            continue
        node = (step_path, step_target if step_path in shared_paths else "")
        for position, outer_row in enumerate(outer_rows):
            outer = position if outer_layers else None
            index = step_index_of.get((node, outer))
            if index is None:
                continue
            ran = ran_by_pass.get((node, outer), set())
            # A step that walks its own vectors numbers them from 0 in every pass; a step
            # whose vectors are items numbers them on across the passes.
            walked = position > 0 and any(vi < len(points) for vi in ran)
            for j, point in enumerate(points):
                vector_index = j if walked else position * len(points) + j
                if vector_index in ran:
                    continue
                out.append(
                    vector_entry_dict(
                        index=index,
                        name=_not_started_name(step_target, step_path),
                        step_target=step_target,
                        step_type=step_type,
                        step_section=step_section,
                        step_path=step_path,
                        markers=None,
                        step_started_at=None,
                        step_ended_at=None,
                        vector_index=vector_index,
                        vector_outer_index=outer,
                        retry=0,
                        outcome=None,
                        message=not_started_message,
                        started_at=None,
                        ended_at=None,
                        inputs={**outer_row, **point},
                    )
                )
    return out
