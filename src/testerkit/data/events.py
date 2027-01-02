"""Typed event hierarchy for the TesterKit event log.

Events are normalized: ``SessionStarted`` captures run metadata once,
``MeasurementRecorded`` carries only measurement-specific fields.
Subscribers (e.g. ParquetSubscriber) denormalize at write time.
"""

from __future__ import annotations

import os
import socket
import sys
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, ClassVar, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator, model_validator

from testerkit.data._process import process_uuid
from testerkit.data._process import site_count as launch_site_count
from testerkit.data.data_dir import get_or_create_machine_id
from testerkit.data.models import Outcome, RefusesOldNames, _utcnow
from testerkit.data.schema_versions import CURRENT_SCHEMA_VERSION, SchemaStore

# Event *payload* catalog version — the second of events' two coordinates
# (the first is the storage envelope, ``event_log.EVENT_LOG_SCHEMA_VERSION``).
# MAJOR only on a breaking payload change; new event types / fields are MINOR
# (they ride inside the lossless ``json`` blob). A single catalog version for
# all event types — per-event-type versions are deferred until one must break
# on its own cadence. Sourced from the central registry (one home); see
# ``testerkit.data.schema_versions``.
EVENT_CATALOG_VERSION = CURRENT_SCHEMA_VERSION[SchemaStore.EVENT_CATALOG]

# The Arrow file-metadata key under which the catalog version is stamped (the
# second events coordinate, parallel to ``schema_version`` for the envelope).
# One home, used at write (event_log `_IPC_SCHEMA`) and read (daemon ingest).
EVENT_CATALOG_VERSION_KEY = b"event_catalog_version"


def _detect_client() -> str:
    """Derive a human-readable client name from the running process."""
    if not sys.argv:
        return "unknown"
    name = Path(sys.argv[0]).name
    # Common runners → friendly names
    if name in ("pytest", "py.test") or "pytest" in name:
        return "pytest"
    if name in ("jupyter", "ipykernel_launcher"):
        return "jupyter"
    return name


# ---------------------------------------------------------------------------
# Base
# ---------------------------------------------------------------------------


# Identifier and name fields promoted from the JSON payload into typed
# DuckDB columns so the daemon can push WHERE filters down instead of
# round-tripping rows to Python for post-filtering. The user-facing
# rule: "all ids and names" — enough to uniquify any event and walk
# its follow-ons.
#
# Three groups, by reason:
#
# * **Pairing IDs** — an open-event ``file_id`` / ``prompt_id`` /
#   ``channel_id`` has a matching close-event with the same value.
#   The pushdown answers "did this open ever close?"
# * **Operator-facing identifiers** — ``uut_serial_number`` /
#   ``station_hostname`` are how operators name what they're querying
#   ("everything that happened to SN001 on bench-3").
# * **Names + roles + enums** — recognition fields and the small set
#   of kind/state enums that drive routine filters (``outcome``,
#   ``reason``, ``format``, ``prompt_type``, ``response_type``).
#
# Adding a column is two edits — extend this tuple and the parallel
# ``_EVENTS_COLUMNS`` in ``_duckdb_daemon.py``. The daemon's
# ``ALTER TABLE ADD COLUMN IF NOT EXISTS`` auto-migrates existing DBs.
TYPED_PAYLOAD_COLUMNS: tuple[str, ...] = (
    # Pairing IDs
    "file_id",
    "prompt_id",
    "channel_id",
    # Operator-facing identifiers
    "uut_serial_number",
    "station_hostname",
    # Other IDs
    "definition",
    "resource_name",
    "step_target",
    "step_path",
    "fixture_definition",
    "operator_id",
    "station_definition",
    # Names
    "step_name",
    "measurement_name",
    "name",
    "instrument_role",
    # Kind/state enums
    "outcome",
    "reason",
    "format",
    "prompt_type",
    "response_type",
)


class EventBase(BaseModel):
    """Base for all event log events.

    Subclasses must define ``event_type`` as a ``Literal`` field.
    """

    # NaN and infinity in a float field are written as the words (the default writes null, which
    # reads back as no value). Free-form fields are handled by testerkit.data._event_json.
    model_config = ConfigDict(ser_json_inf_nan="strings")

    id: UUID = Field(default_factory=uuid4, description="Id of the event.")
    occurred_at: datetime = Field(default_factory=_utcnow, description="When it happened, in UTC.")
    received_at: datetime | None = Field(
        default=None, description="When the event was saved, in UTC."
    )
    session_id: UUID = Field(
        default_factory=uuid4, description="Id of the session that the event belongs to."
    )
    run_id: UUID | None = Field(
        default=None,
        description="Id of the run that the event belongs to; empty for an event outside a run.",
    )
    # ``True`` for events the spine itself derives (the reaper's synthetic closes,
    # a materializer's ``RunMaterialized``) vs. a producer observation. A derived
    # event is never late, and a derived end makes nothing late — so a run's async
    # ``RunMaterialized`` still lands after its session has ended. Producers never
    # set it.
    derived: bool = Field(
        default=False,
        description=(
            "True for an event that TesterKit added afterwards, such as the end of a "
            "session whose program died."
        ),
    )
    # ``True`` for events arriving via the replication path — already judged at
    # their source daemon and re-ingested here (re-ingest / replay after outage).
    # They are never late, for the same reason as ``derived``: both are trusted,
    # non-producer origin. Stamped by the
    # replication ingest primitive (GH-65); local producers never set it. JSON-only
    # (no typed column) so the events DDL / projection fingerprint is unchanged.
    replicated: bool = Field(
        default=False, description="True for an event that was copied from another computer."
    )

    @property
    def saved_at_once(self) -> bool:
        """Whether the event log writes the event, and those before it, to disk as soon as
        it is emitted, so that a killed program leaves it behind. Others wait for a group.
        They are sent to the events service with their group either way."""
        return False

    def typed_payload_values(self) -> dict[str, str | None]:
        """Return promoted column values for this event as ``{col: str | None}``.

        Reads each column in :data:`TYPED_PAYLOAD_COLUMNS` via
        ``getattr``, stringifying UUIDs and coercing empty strings to
        ``None`` so the columns stay sparse (``WHERE col IS NOT NULL``
        cleanly distinguishes "field absent" from "field set to "").
        Events that don't declare a given column return ``None`` for
        it — every event produces every column slot.
        """
        out: dict[str, str | None] = {}
        for col in TYPED_PAYLOAD_COLUMNS:
            val = getattr(self, col, None)
            if val is None:
                out[col] = None
            elif isinstance(val, str):
                out[col] = val or None
            else:
                # UUID stringifies; ints/floats coerce.
                out[col] = str(val)
        return out


# ---------------------------------------------------------------------------
# Session events
# ---------------------------------------------------------------------------


class SessionStarted(EventBase):
    """Emitted once at the start of a session (interactive or test orchestrator).

    Contains session-wide metadata only. Run-level fields (UUT, config snapshots)
    live in ``RunStarted``. Session events must NOT carry run_id.
    """

    event_type: Literal["session.started"] = "session.started"
    session_type: str = Field(
        default="test_run",
        description=(
            "What opened the session: `test_run` for a run, `interactive` for a "
            "connection from a script."
        ),
    )
    mock_instruments: bool | None = Field(
        default=None,
        description=(
            "Whether the session used mocks in place of the instruments (a role's own "
            "`mock: true` is not counted); empty on a session saved by an earlier version."
        ),
    )

    # Station — id is None for bringup tier (no station YAML loaded)
    station_definition: str | None = Field(
        default=None, description="Station definition of the session; empty without a station file."
    )

    @field_validator("station_definition")
    @classmethod
    def _empty_definition_is_none(cls, value: str | None) -> str | None:
        return value or None

    station_name: str | None = Field(default=None, description="Name of the station.")
    station_location: str | None = Field(default=None, description="Where the station is.")
    station_hostname: str | None = Field(
        default=None, description="Network name of the station's computer."
    )

    # Machine — a random uuid4 identifying the physical controller (one per
    # machine, shared across every project on it), sourced from
    # ``get_or_create_machine_id()``. Distinct from ``station_definition`` (the
    # config-assigned test-station identity) and from the OS/systemd
    # machine-id. This is the SOURCE OF TRUTH capture point — a session can
    # exist with no run (streaming channels / uploading files with no test
    # executing), so ``RunStarted.machine_id`` and the denormalized
    # ``channels``/``files`` columns all trace back to this event rather than
    # to run-level stamping.
    machine_id: str | None = Field(
        default=None, description="Random id of the computer, the same for all its projects."
    )

    # Process
    pid: int | None = Field(default=None, description="Process number of the program.")
    client: str = Field(
        default_factory=_detect_client, description="Program that opened the session."
    )

    # Operator
    operator_id: str | None = Field(
        default=None, description="Who ran the test, such as a login name or badge number."
    )
    operator_name: str | None = Field(default=None, description="Name of the operator.")

    # Fixture & site
    fixture_definition: str | None = Field(
        default=None, description="Fixture definition of the session."
    )
    site_count: int = Field(
        default=1, description="Number of sites that are tested at the same time."
    )

    # The will — the owner's liveness policy, read by the reaper off this event
    # (never config). ``process_uuid`` pairs with pid + station_hostname as the
    # producer identity (disambiguates a recycled pid). ``idle_lease_seconds`` /
    # ``abandon_grace_seconds`` / ``abandon_reason`` are resolved producer-side
    # from ``SessionOptions`` and stamped here at open.
    process_uuid: str | None = Field(
        default=None,
        description=(
            "Random id of the process, because an operating system uses process numbers again."
        ),
    )
    idle_lease_seconds: float | None = Field(
        default=None,
        description="Seconds without a sign of life after which the session counts as lost.",
    )
    abandon_grace_seconds: float | None = Field(
        default=None, description="Further seconds before a lost session is closed."
    )
    abandon_reason: str | None = Field(
        default=None,
        description="Reason that is saved when the session is closed because it was lost.",
    )

    @model_validator(mode="after")
    def _reject_run_id(self) -> SessionStarted:
        if self.run_id is not None:
            raise ValueError("SessionStarted must not have run_id; use RunStarted for run context")
        return self

    @classmethod
    def from_station(
        cls,
        *,
        session_id: UUID,
        mock_instruments: bool,
        station_definition: str | None,
        station_name: str | None = None,
        station_location: str | None = None,
        station_hostname: str | None = None,
        machine_id: str | None = None,
        operator_id: str | None = None,
        operator_name: str | None = None,
        fixture_definition: str | None = None,
        site_count: int | None = None,
        session_type: str = "test_run",
        idle_lease_seconds: float | None = None,
        abandon_grace_seconds: float | None = None,
        abandon_reason: str | None = None,
    ) -> SessionStarted:
        """Build a SessionStarted with common station fields.

        Shared by plugin.py (pytest) and connect.py (interactive).
        If ``site_count`` is None, reads ``_TESTERKIT_SITE_COUNT`` env var
        (defaults to 1). The will fields (``idle_lease_seconds`` /
        ``abandon_grace_seconds`` / ``abandon_reason``) are resolved
        producer-side from ``SessionOptions`` by the caller; ``process_uuid``
        is stamped automatically, like ``pid``. ``machine_id`` defaults to
        :func:`get_or_create_machine_id` (same fallback idiom as
        ``station_hostname``) so every session — even a bare orchestrator
        session with no station config — carries it without every call site
        having to remember to pass it.
        """
        if site_count is None:
            site_count = launch_site_count()

        return cls(
            session_id=session_id,
            mock_instruments=mock_instruments,
            station_definition=station_definition,
            station_name=station_name,
            station_location=station_location,
            station_hostname=station_hostname or socket.gethostname(),
            machine_id=machine_id or get_or_create_machine_id(),
            operator_id=operator_id,
            operator_name=operator_name,
            fixture_definition=fixture_definition,
            site_count=site_count,
            session_type=session_type,
            pid=os.getpid(),
            process_uuid=process_uuid(),
            idle_lease_seconds=idle_lease_seconds,
            abandon_grace_seconds=abandon_grace_seconds,
            abandon_reason=abandon_reason,
        )


class SessionEnded(EventBase):
    """Emitted at the end of a session. Must NOT carry run_id.

    A clean close (owner leaving) carries the defaults. The reaper emits a
    *derived* close for an abandoned session — ``derived=True`` and ``reason``
    from the will (e.g. ``"abandoned"``) — so the synthetic seal is
    operator-visible and never confused with a cooperative end.
    """

    event_type: Literal["session.ended"] = "session.ended"
    reason: str | None = Field(
        default=None, description="Why TesterKit closed the session; empty for a normal end."
    )

    @model_validator(mode="after")
    def _reject_run_id(self) -> SessionEnded:
        if self.run_id is not None:
            raise ValueError("SessionEnded must not have run_id; use RunEnded for run lifecycle")
        return self


# ---------------------------------------------------------------------------
# Run events (test run lifecycle)
# ---------------------------------------------------------------------------


class RunStarted(EventBase):
    """Emitted once per test run. Contains full run context.

    In single-UUT mode, one RunStarted follows SessionStarted.
    In multi-UUT mode, each worker emits its own RunStarted.
    """

    event_type: Literal["run.started"] = "run.started"

    # Station — id is None for bringup tier (no station YAML loaded)
    station_definition: str | None = Field(
        default=None,
        description="Station definition that the run used; empty without a station file.",
    )

    @field_validator("station_definition")
    @classmethod
    def _empty_definition_is_none(cls, value: str | None) -> str | None:
        return value or None

    station_name: str | None = Field(default=None, description="Name of the station.")
    station_location: str | None = Field(default=None, description="Where the station is.")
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
    site_index: int = Field(default=0, description="Number of the site, counted from 0.")
    site_name: str | None = Field(
        default=None, description="Name of the site, if the fixture gives one."
    )

    # Station local time at the run's start. The offset is minutes EAST of UTC (local = UTC +
    # offset; Los Angeles in summer is -420, Nepal +345) and decides the run's summary day;
    # the IANA name is a label only. Both None when not recorded (the run counts on its UTC
    # day). Run-scoped: a session with no run has no day.
    station_utc_offset_minutes: int | None = Field(
        default=None,
        ge=-720,
        le=840,
        description=(
            "Local time of the station at the start of the run, in minutes ahead of UTC; "
            "negative west of it."
        ),
    )
    station_timezone: str | None = Field(
        default=None, description="Name of the station's time zone, such as `America/Los_Angeles`."
    )

    # Machine — a random uuid4 identifying the physical controller (one per
    # machine, shared across every project on it), sourced from
    # ``get_or_create_machine_id()``. Distinct from ``station_definition`` (the
    # config-assigned test-station identity) and from the OS/systemd
    # machine-id.
    machine_id: str | None = Field(
        default=None, description="Random id of the computer, the same for all its projects."
    )

    config_hash: str | None = Field(
        default=None,
        description=(
            "Checksum of the configuration that the run used; two runs with the same one "
            "had the same configuration."
        ),
    )
    run_config_uri: str | None = Field(
        default=None, description="Address of the `run_config.yaml` that the run saved."
    )

    # Process
    pid: int | None = Field(default=None, description="Process number of the program.")
    client: str = Field(default_factory=_detect_client, description="Program that started the run.")

    # UUT
    uut_serial_number: str = Field(default="", description="Serial number of the unit.")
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

    # Part
    part_definition: str | None = Field(
        default=None,
        description=(
            "Part definition that the run used: its file name in `parts/` without `.yaml`."
        ),
    )
    part_name: str | None = Field(default=None, description="Name of the part.")
    part_revision: str | None = Field(default=None, description="Revision in the part's file.")

    # Operator
    operator_id: str | None = Field(
        default=None, description="Who ran the test, such as a login name or badge number."
    )
    operator_name: str | None = Field(default=None, description="Name of the operator.")

    # Test context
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
    project_name: str | None = Field(default=None, description="Name of the project.")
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

    # Environment snapshot (small — python/testerkit versions + fingerprint)
    environment_json: str | None = Field(
        default=None,
        description=(
            "Versions of Python and TesterKit and the checksum of the installed packages, as JSON."
        ),
    )


class RunEnded(EventBase):
    """Emitted at the end of a test run."""

    event_type: Literal["run.ended"] = "run.ended"
    outcome: str | None = Field(default=None, description="Result of the run.")
    message: str | None = Field(
        default=None, description="Why the run ended early; empty for a normal end."
    )
    # The run's own recorded values, shaped like ``StepEnded``'s: inputs and outputs by name,
    # with optional unit / pin per name. They fill the run row's ``inputs`` / ``outputs``.
    inputs: dict[str, Any] = Field(
        default_factory=dict, description="Inputs of the run as a whole, by name."
    )
    outputs: dict[str, Any] = Field(
        default_factory=dict, description="Outputs of the run as a whole, by name."
    )
    input_units: dict[str, str] = Field(
        default_factory=dict, description="Units of the inputs, by name."
    )
    output_units: dict[str, str] = Field(
        default_factory=dict, description="Units of the outputs, by name."
    )
    output_pins: dict[str, str] = Field(
        default_factory=dict, description="Pins of the unit where the outputs were read, by name."
    )
    input_source_methods: dict[str, str] = Field(
        default_factory=dict,
        description=(
            "Who or what gave each input, by name: `operator`, `agent_relayed`, `agent`, "
            "`auto_answer` or `config`; code wrote those that are not listed."
        ),
    )
    output_source_methods: dict[str, str] = Field(
        default_factory=dict,
        description=(
            "Who or what gave each output, by name: `operator`, `agent_relayed`, `agent` or "
            "`auto_answer`; code wrote those that are not listed."
        ),
    )


# Values of ``RunMaterialized.materializer`` that leave the run open, so it is replayed (and
# saved again) at the next attach: its file could not be written (``unsaved``), or an older
# version said ``failed``, which meant either that or a file it could not add.
UNSAVED = "unsaved"
KEEPS_RUN_OPEN = frozenset({UNSAVED, "failed"})
# The key the replay adds to every event of a run whose save is being tried again. No event
# field may have this name.
SAVE_RETRIED = "_save_retried"


class RunMaterialized(EventBase):
    """Emitted by a materializer after a run's state has been written to a
    durable, query-optimized backend.

    Today the only materializer is the runs service writing parquet +
    ingesting into ``runs_materialized`` / ``steps_materialized`` /
    ``measurements_materialized``. Future materializers (Postgres,
    Snowflake, Delta Lake, etc.) emit the same event with their own
    ``materializer`` name and ``destination`` URI/path.

    Lifecycle handshake:

    * Tells the live materializer pool (in the runs service) to evict
      the run — its in-memory accumulator is no longer the source of
      truth for it; the materialized view is.
    * Tells retention the run's event cohort is safe to retire from
      the EventStore. Events remain persisted in the EventStore until
      retention prunes them; the run is *materialized* when this
      event lands.

    Distinct from ``RunEnded``: a run can be RunEnded (the test
    finished) without yet being RunMaterialized (no durable read
    model exists). The bigger refactor closes this window to ~ms.
    """

    event_type: Literal["run.materialized"] = "run.materialized"
    materializer: str = Field(
        description=(
            "Format of the run's file, `parquet`, or why the run is not in the lists: "
            "`empty`, `unsaved` (no file could be written) or `refused` (the file "
            "could not be added)."
        )
    )
    destination: str = Field(description="Where the run's file is; empty when none was written.")
    materialized_at: datetime = Field(
        default_factory=_utcnow, description="When the run's file was written, in UTC."
    )


class WarningRaised(EventBase):
    """A warning of TesterKit, in a run or, after several sites have started, in their session.

    The same text is saved once per step. With several sites, a warning that the starting
    process gives after it has started them has no run."""

    event_type: Literal["warning.raised"] = "warning.raised"
    message: str = Field(description="Text of the warning.")
    step_path: str | None = Field(
        default=None, description="Path of the step that it belongs to; empty outside a step."
    )
    step_index: int | None = Field(
        default=None,
        description="Position of the step in the run, counted from 0; empty outside a step.",
    )


# ---------------------------------------------------------------------------
# Site events (multi-UUT)
# ---------------------------------------------------------------------------


class SiteStarted(EventBase):
    """Emitted when a UUT site begins execution."""

    event_type: Literal["site.started"] = "site.started"
    site_index: int = Field(description="Number of the site, counted from 0.")
    site_name: str | None = Field(
        default=None, description="Name of the site, if the fixture gives one."
    )
    uut_serial_number: str = Field(description="Serial number of the unit.")


class SiteEnded(EventBase, RefusesOldNames):
    """Emitted when a UUT site finishes execution."""

    renamed_fields: ClassVar[Mapping[str, str]] = {"error_message": "message"}

    event_type: Literal["site.ended"] = "site.ended"
    site_index: int = Field(description="Number of the site, counted from 0.")
    site_name: str | None = Field(
        default=None, description="Name of the site, if the fixture gives one."
    )
    outcome: str = Field(description="Result of the site's run.")
    message: str | None = Field(
        default=None, description="Why the site ended without a normal result."
    )


class SyncArrived(EventBase):
    """Only in runs from before 0.8.0."""

    event_type: Literal["sync.arrived"] = "sync.arrived"
    site_index: int = Field(description="Number of the site, counted from 0.")
    name: str = Field(description="Name of the point where the sites waited for each other.")


class SyncReleased(EventBase):
    """Only in runs from before 0.8.0."""

    event_type: Literal["sync.released"] = "sync.released"
    name: str = Field(description="Name of the point where the sites waited for each other.")


# ---------------------------------------------------------------------------
# Fixture events
# ---------------------------------------------------------------------------


class InstrumentConnected(EventBase, RefusesOldNames):
    """Emitted when an instrument is connected and identified."""

    renamed_fields: ClassVar[Mapping[str, str]] = {"role": "instrument_role"}

    event_type: Literal["instrument.connected"] = "instrument.connected"

    instrument_role: str = Field(
        description="Role of the instrument on the station, such as `dmm`."
    )
    definition: str | None = Field(default=None, description="Instrument definition of the role.")
    driver: str | None = Field(default=None, description="Import path of the driver.")
    resource_name: str = Field(description="Address of the instrument.")
    protocol: str = Field(
        default="visa", description="How the instrument is connected, such as `visa` or `serial`."
    )
    manufacturer: str | None = Field(default=None, description="Manufacturer of the instrument.")
    model: str | None = Field(default=None, description="Model of the instrument.")
    serial_number: str | None = Field(default=None, description="Serial number of the instrument.")
    firmware: str | None = Field(default=None, description="Firmware version of the instrument.")
    cal_due: str | None = Field(default=None, description="Date on which the calibration expires.")
    cal_last: str | None = Field(default=None, description="Date of the last calibration.")
    cal_certificate: str | None = Field(
        default=None, description="Number or name of the calibration certificate."
    )
    cal_lab: str | None = Field(default=None, description="Laboratory that did the calibration.")
    identity_source: Literal["reported", "config", "none"] | None = Field(
        default=None,
        description=(
            "Where the serial number came from: `reported` by the instrument, `config` or `none`."
        ),
    )
    cal_source: Literal["reported", "config", "none"] | None = Field(
        default=None,
        description=(
            "Where the calibration date came from: `reported` by the instrument, `config` "
            "or `none`."
        ),
    )
    mocked: bool = Field(
        default=False, description="True when a mock was used in place of the instrument."
    )
    connected: bool = Field(
        default=False,
        description=(
            "True: the instrument was connected. Runs of 0.7 and earlier also saved `false`, "
            "for an instrument of the station that nothing connected."
        ),
    )


class InstrumentIdentityVerified(EventBase, RefusesOldNames):
    renamed_fields: ClassVar[Mapping[str, str]] = {"role": "instrument_role"}

    event_type: Literal["instrument.identity_verified"] = "instrument.identity_verified"
    instrument_role: str = Field(
        description="Role of the instrument on the station, such as `dmm`."
    )
    expected: dict[str, Any] = Field(
        default_factory=dict,
        description="Manufacturer, model and serial number that were expected.",
    )
    actual: dict[str, Any] = Field(
        default_factory=dict,
        description="Manufacturer, model and serial number that the instrument reported.",
    )
    matches: bool = Field(default=True, description="True when the instrument is the expected one.")
    mismatches: list[str] = Field(
        default_factory=list, description="What differs, one text for each difference."
    )


class InstrumentDisconnected(EventBase, RefusesOldNames):
    """Emitted when an instrument is disconnected during teardown."""

    renamed_fields: ClassVar[Mapping[str, str]] = {"role": "instrument_role"}

    event_type: Literal["instrument.disconnected"] = "instrument.disconnected"
    instrument_role: str = Field(
        description="Role of the instrument on the station, such as `dmm`."
    )
    definition: str | None = Field(default=None, description="Instrument definition of the role.")
    serial_number: str | None = Field(default=None, description="Serial number of the instrument.")


# ---------------------------------------------------------------------------
# Test events
# ---------------------------------------------------------------------------


class StepStarted(EventBase, RefusesOldNames):
    renamed_fields: ClassVar[Mapping[str, str]] = {"retry": "step_retry"}

    event_type: Literal["step.started"] = "step.started"
    step_name: str = Field(description="Name of the step.")
    step_index: int = Field(description="Position of the step in the run, counted from 0.")
    step_path: str = Field(
        default="",
        description=(
            "Path of the step: the names of the steps around it and its own, joined with `/`."
        ),
    )
    description: str | None = Field(default=None, description="Description of the step.")

    # A step has NO own vector_index — canonically NULL, matching the at-rest
    # step row. The ENCLOSING sweep condition (the class-level vector this step
    # runs under) lives in ``vector_outer_index``, never here. ``inputs`` carries
    # the enclosing condition's commanded parameters. (A step's own sweep points
    # are separate ``VectorStarted`` events, which DO carry their own
    # ``vector_index`` 0..N.)
    vector_index: int | None = Field(
        default=None, description="Always empty: a step has no number of its own."
    )
    vector_outer_index: int | None = Field(
        default=None,
        description=(
            "Number of the enclosing step's vector, when that step is repeated with several values."
        ),
    )
    # 0-based retry of this execution. 0 for first run, N for the Nth retry.
    # Meaningful for the Mode-1 fused step-execution≡vector boundary (parametrize
    # item rerun, or class-container re-execution).
    step_retry: int = Field(
        default=0, description="Attempt of the step: 0 for the first one, 1 for the first retry."
    )
    inputs: dict[str, Any] = Field(
        default_factory=dict, description="Conditions under which the step runs, by name."
    )
    input_units: dict[str, str] = Field(
        default_factory=dict, description="Units of the inputs, by name."
    )

    step_type: str | None = Field(
        default=None, description="Kind of step: `test`, `action`, `prompt` or `sequence`."
    )
    step_section: str | None = Field(
        default=None,
        description=(
            "Part of the sequence that the step belongs to: `setup`, `main` (the `steps` "
            "list) or `cleanup`; empty without a sequence."
        ),
    )
    step_target: str | None = Field(
        default=None,
        description="What the step runs: a test function, a sequence or the text of a prompt.",
    )

    @property
    def saved_at_once(self) -> bool:
        return True


class MeasurementRecorded(EventBase, RefusesOldNames):
    """A single measurement. Normalized: carries only measurement-specific fields.

    Run metadata (station, UUT, operator, etc.) lives in ``RunStarted``.
    Instrument arrays live in ``InstrumentConnected`` events.
    Subscribers denormalize at write time.
    """

    renamed_fields: ClassVar[Mapping[str, str]] = {
        "measurement_timestamp": "measured_at",
        "retry": "vector_retry",
    }

    event_type: Literal["measurement.recorded"] = "measurement.recorded"

    # Step/vector context
    step_name: str = Field(description="Name of the step.")
    step_index: int = Field(description="Position of the step in the run, counted from 0.")
    step_path: str = Field(
        default="",
        description=(
            "Path of the step: the names of the steps around it and its own, joined with `/`."
        ),
    )
    # NULL ⟺ an ambient / step-scope measurement (no owning vector);
    # 0..N ⟺ the owning vector's index. The enclosing outer condition rides
    # ``vector_outer_index``. Defaults to None (ambient) — a measurement with no
    # known vector is step-scope, NOT a fake vector 0; defaulting to 0 would let
    # an un-stamped ambient measurement collide with the in-body loop's real
    # vector 0. The live path (``run_scope.log_measurement``) sets it explicitly.
    vector_index: int | None = Field(
        default=None,
        description=(
            "Number of the vector within the step, counted from 0; empty for a "
            "measurement outside a vector."
        ),
    )
    vector_outer_index: int | None = Field(
        default=None,
        description=(
            "Number of the enclosing step's vector, when that step is repeated with several values."
        ),
    )
    step_retry: int = Field(
        default=0, description="Attempt of the step: 0 for the first one, 1 for the first retry."
    )
    vector_retry: int = Field(
        default=0, description="Attempt of the vector: 0 for the first one, 1 for the first retry."
    )

    # Measurement fields
    measurement_name: str = Field(description="Name of the measurement.")
    measured_at: datetime | None = Field(
        default=None, description="When the value was read, in UTC."
    )
    value: float | None = Field(default=None, description="Value that was read.")
    unit: str | None = Field(default=None, description="Unit of the value.")
    outcome: str | None = Field(
        default=None,
        description="Result of the measurement; `done` means that no limit was checked.",
    )
    limit_low: float | None = Field(default=None, description="Lowest value that passes.")
    limit_high: float | None = Field(default=None, description="Highest value that passes.")
    limit_nominal: float | None = Field(default=None, description="Expected value.")
    limit_comparator: str | None = Field(
        default=None, description="How the value is compared with the limit, such as `GELE`."
    )
    characteristic: str | None = Field(
        default=None, description="Characteristic of the part that was measured."
    )
    spec_ref: str | None = Field(
        default=None, description="Where the limit stands in the specification."
    )

    # Signal path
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

    # Carried by in-flight events (live daemon path). At rest, parquet
    # reconstruction reads conditions from the enclosing vector record.
    inputs: dict[str, Any] = Field(
        default_factory=dict, description="Conditions under which the value was read, by name."
    )
    outputs: dict[str, Any] = Field(
        default_factory=dict,
        description="Values that the test had recorded without judging them, by name.",
    )

    @property
    def saved_at_once(self) -> bool:
        return self.outcome in (Outcome.FAILED, Outcome.ERRORED)


class OutputRecorded(EventBase, RefusesOldNames):
    """Emitted by ``Context.observe(key, value)``.

    Carries the output that landed in the vector's outputs IO entry
    (role ``output``, name = the output key). Value is the scalar
    inline when scalar, or the claim URI string (``channel://…`` or
    ``file://…``) when the value was routed to a store.

    Item 4 in the v0.2.0 data-architecture lift — closes the gap
    where ``observe()`` calls were silent on the event timeline.
    """

    renamed_fields: ClassVar[Mapping[str, str]] = {"retry": "vector_retry"}

    event_type: Literal["output.recorded"] = "output.recorded"

    # Step/vector context (matches MeasurementRecorded shape). vector_index
    # defaults to None (ambient / step-scope) — an output with no owning
    # vector must not default to a fake vector 0 (it would key into
    # ``obs_by_key`` at vector 0 and collide with the loop's real vector 0).
    step_name: str = Field(default="", description="Name of the step.")
    step_index: int = Field(
        default=0, description="Position of the step in the run, counted from 0."
    )
    step_path: str = Field(
        default="",
        description=(
            "Path of the step: the names of the steps around it and its own, joined with `/`."
        ),
    )
    vector_index: int | None = Field(
        default=None,
        description=(
            "Number of the vector within the step, counted from 0; empty for an output "
            "outside a vector."
        ),
    )
    step_retry: int | None = Field(
        default=None,
        description=(
            "Attempt of the step: 0 for the first one, 1 for the first retry; empty in runs "
            "from before 0.8.0."
        ),
    )
    vector_retry: int = Field(
        default=0, description="Attempt of the vector: 0 for the first one, 1 for the first retry."
    )

    # Output
    name: str = Field(description="Name of the output.")
    value: Any = Field(default=None, description="Value of the output.")
    unit: str | None = Field(default=None, description="Unit of the value.")
    uut_pin: str | None = Field(
        default=None, description="Pin of the unit where the value was read."
    )
    source_method: str | None = Field(
        default=None,
        description=(
            "Who or what gave the value: `operator`, `agent_relayed`, `agent` or `auto_answer` "
            "for the answer of a prompt; empty when code wrote it."
        ),
    )
    level: Literal["run"] | None = Field(
        default=None,
        description="`run` for an output of the run as a whole; empty for one of the step.",
    )


class StepEnded(EventBase, RefusesOldNames):
    renamed_fields: ClassVar[Mapping[str, str]] = {"retry": "step_retry"}

    event_type: Literal["step.ended"] = "step.ended"
    step_name: str = Field(description="Name of the step.")
    step_index: int = Field(description="Position of the step in the run, counted from 0.")
    step_path: str = Field(
        default="",
        description=(
            "Path of the step: the names of the steps around it and its own, joined with `/`."
        ),
    )
    # ``None`` is a valid value: a step that opened but never recorded
    # a measurement (and never had an outcome cascaded into it) ends
    # with no outcome stamped. The unified parquet preserves that signal —
    # measurement rows, by construction, only exist for steps that recorded
    # measurements; step-summary rows fill the gap.
    outcome: str | None = Field(
        default=None, description="Result of the step; empty when the step recorded none."
    )
    message: str | None = Field(
        default=None,
        description=(
            "Reason for the result, such as the text of an error; empty when there is none."
        ),
    )

    # A step has NO own vector_index — canonically NULL (see StepStarted). The
    # enclosing sweep condition lives in ``vector_outer_index``. ``outputs``
    # carries step-level outputs not tied to a specific measurement.
    vector_index: int | None = Field(
        default=None, description="Always empty: a step has no number of its own."
    )
    vector_outer_index: int | None = Field(
        default=None,
        description=(
            "Number of the enclosing step's vector, when that step is repeated with several values."
        ),
    )
    # 0-based retry of this execution (Mode-1 fused boundary). Companion to
    # ``StepStarted.step_retry``.
    step_retry: int = Field(
        default=0, description="Attempt of the step: 0 for the first one, 1 for the first retry."
    )
    inputs: dict[str, Any] = Field(
        default_factory=dict, description="Conditions under which the step ran, by name."
    )
    outputs: dict[str, Any] = Field(
        default_factory=dict,
        description="Values that the test recorded without judging them, by name.",
    )
    input_units: dict[str, str] = Field(
        default_factory=dict, description="Units of the inputs, by name."
    )
    output_units: dict[str, str] = Field(
        default_factory=dict, description="Units of the outputs, by name."
    )
    output_pins: dict[str, str] = Field(
        default_factory=dict, description="Pins of the unit where the outputs were read, by name."
    )
    input_source_methods: dict[str, str] = Field(
        default_factory=dict,
        description=(
            "Who or what gave each input, by name: `operator`, `agent_relayed`, `agent`, "
            "`auto_answer` or `config`; code wrote those that are not listed."
        ),
    )
    output_source_methods: dict[str, str] = Field(
        default_factory=dict,
        description=(
            "Who or what gave each output, by name: `operator`, `agent_relayed`, `agent` or "
            "`auto_answer`; code wrote those that are not listed."
        ),
    )

    step_type: str | None = Field(
        default=None, description="Kind of step: `test`, `action`, `prompt` or `sequence`."
    )
    step_section: str | None = Field(
        default=None,
        description=(
            "Part of the sequence that the step belongs to: `setup`, `main` (the `steps` "
            "list) or `cleanup`; empty without a sequence."
        ),
    )
    step_target: str | None = Field(
        default=None,
        description="What the step runs: a test function, a sequence or the text of a prompt.",
    )


class VectorStarted(EventBase, RefusesOldNames):
    """An in-body loop vector is entered (Mode 2: the ``vectors`` fixture or a
    ``run_vector`` loop). One per iteration, so every vector — including ones
    that record no measurement — announces itself, closing the data-less-vector
    gap and the offline/streaming drift.

    Mode 1 (parametrize / single) and class containers reuse ``StepStarted`` as
    the fused step-execution≡vector boundary; this event is the in-body analog,
    nested inside the enclosing leaf step. The measurement's full condition is
    the merge of this vector's ``inputs`` with the enclosing steps' inputs along
    the step hierarchy.
    """

    renamed_fields: ClassVar[Mapping[str, str]] = {"retry": "vector_retry"}

    event_type: Literal["vector.started"] = "vector.started"
    step_name: str = Field(description="Name of the step.")
    step_index: int = Field(description="Position of the step in the run, counted from 0.")
    step_path: str = Field(
        default="",
        description=(
            "Path of the step: the names of the steps around it and its own, joined with `/`."
        ),
    )
    vector_index: int = Field(
        default=0, description="Number of the vector within the step, counted from 0."
    )
    vector_outer_index: int | None = Field(
        default=None,
        description=(
            "Number of the enclosing step's vector, when that step is repeated with several values."
        ),
    )
    vector_retry: int = Field(
        default=0, description="Attempt of the vector: 0 for the first one, 1 for the first retry."
    )
    step_retry: int = Field(
        default=0, description="Attempt of the step: 0 for the first one, 1 for the first retry."
    )
    inputs: dict[str, Any] = Field(
        default_factory=dict, description="Values of the vector, by name."
    )
    input_units: dict[str, str] = Field(
        default_factory=dict, description="Units of the inputs, by name."
    )
    step_target: str | None = Field(
        default=None,
        description="What the step runs: a test function, a sequence or the text of a prompt.",
    )


class VectorEnded(EventBase, RefusesOldNames):
    """Completion of an in-body loop vector (Mode 2). Carries the vector's
    verdict and its outputs, mirroring ``StepEnded`` at vector grain.
    """

    renamed_fields: ClassVar[Mapping[str, str]] = {"retry": "vector_retry"}

    event_type: Literal["vector.ended"] = "vector.ended"
    step_name: str = Field(description="Name of the step.")
    step_index: int = Field(description="Position of the step in the run, counted from 0.")
    step_path: str = Field(
        default="",
        description=(
            "Path of the step: the names of the steps around it and its own, joined with `/`."
        ),
    )
    vector_index: int = Field(
        default=0, description="Number of the vector within the step, counted from 0."
    )
    vector_outer_index: int | None = Field(
        default=None,
        description=(
            "Number of the enclosing step's vector, when that step is repeated with several values."
        ),
    )
    vector_retry: int = Field(
        default=0, description="Attempt of the vector: 0 for the first one, 1 for the first retry."
    )
    step_retry: int = Field(
        default=0, description="Attempt of the step: 0 for the first one, 1 for the first retry."
    )
    outcome: str | None = Field(default=None, description="Result of the vector.")
    message: str | None = Field(
        default=None,
        description=(
            "Reason for the result, such as the text of an error; empty when there is none."
        ),
    )
    inputs: dict[str, Any] = Field(
        default_factory=dict, description="Values of the vector, by name."
    )
    outputs: dict[str, Any] = Field(
        default_factory=dict,
        description="Values that the test recorded without judging them, by name.",
    )
    input_units: dict[str, str] = Field(
        default_factory=dict, description="Units of the inputs, by name."
    )
    output_units: dict[str, str] = Field(
        default_factory=dict, description="Units of the outputs, by name."
    )
    output_pins: dict[str, str] = Field(
        default_factory=dict, description="Pins of the unit where the outputs were read, by name."
    )
    input_source_methods: dict[str, str] = Field(
        default_factory=dict,
        description=(
            "Who or what gave each input, by name: `operator`, `agent_relayed`, `agent`, "
            "`auto_answer` or `config`; code wrote those that are not listed."
        ),
    )
    output_source_methods: dict[str, str] = Field(
        default_factory=dict,
        description=(
            "Who or what gave each output, by name: `operator`, `agent_relayed`, `agent` or "
            "`auto_answer`; code wrote those that are not listed."
        ),
    )
    step_target: str | None = Field(
        default=None,
        description="What the step runs: a test function, a sequence or the text of a prompt.",
    )


class StepsDiscovered(EventBase):
    """Emitted after instruments connect, before steps execute.

    Carries the run's plan so subscribers can build a complete step manifest
    (including ``not_started`` entries for steps that never ran due to abort /
    ``--maxfail``).

    One event per run, one entry per planned step. An entry holds the step's sweep
    definitions (``sweeps``, and ``outer_sweeps`` for the groups it runs inside), never one
    entry per vector or pass; vectors and passes are expanded from the definitions when a
    record is built.
    """

    event_type: Literal["steps.discovered"] = "steps.discovered"
    # Strings for step_target, step_path, step_type, step_section and markers; ints for
    # step_index and vector_count_planned; nested lists for the sweep definitions.
    items: list[dict[str, JsonValue]] = Field(
        default_factory=list,
        description=(
            "Steps that the run is going to run, in order, with their kind and number of vectors."
        ),
    )


# ---------------------------------------------------------------------------
# Route events (signal switching)
# ---------------------------------------------------------------------------


class RouteClosed(EventBase, RefusesOldNames):
    """Emitted when the switch channels of a route are closed."""

    renamed_fields: ClassVar[Mapping[str, str]] = {"connection_name": "fixture_connection"}

    event_type: Literal["route.closed"] = "route.closed"
    fixture_connection: str = Field(
        description="Connection of the fixture that the channels belong to."
    )
    switch_role: str = Field(description="Role of the switch on the station.")
    channels: list[str] = Field(description="Channels of the switch that were closed.")


class RouteOpened(EventBase, RefusesOldNames):
    """Emitted when the switch channels of a route are opened."""

    renamed_fields: ClassVar[Mapping[str, str]] = {"connection_name": "fixture_connection"}

    event_type: Literal["route.opened"] = "route.opened"
    fixture_connection: str = Field(
        description="Connection of the fixture that the channels belong to."
    )
    switch_role: str = Field(description="Role of the switch on the station.")
    channels: list[str] = Field(description="Channels of the switch that were opened.")


# ---------------------------------------------------------------------------
# Instrument events
# ---------------------------------------------------------------------------


class ChannelStarted(EventBase, RefusesOldNames):
    """A stream received its first sample in this session.

    Position 2 lifecycle event: emitted once per stream — a channel name read
    through one wiring (``instrument_role``, ``instrument_channel``, ``uut_pin``)
    — per session. Replaces the per-sample ``InstrumentRead`` event (retired in
    v0.2.0). Sample data lives in ChannelStore — subscribers wanting
    per-sample access subscribe to ChannelStore via Flight ``do_get``.

    Carries enough context to let consumers find + subscribe to the
    channel without further discovery. Instrument fields are populated
    when the source is an instrument observer; null otherwise (for
    ``stream(...)`` / ``channels.write`` / service-driven writes).
    """

    renamed_fields: ClassVar[Mapping[str, str]] = {"source_method": "driver_method"}

    event_type: Literal["channel.started"] = "channel.started"
    channel_id: str = Field(description="Name of the channel.")
    unit: str | None = Field(default=None, description="Unit of the samples.")
    # Instrument source fields — populated for observer.read; null otherwise.
    instrument_role: str | None = Field(
        default=None,
        description=(
            "Role of the instrument that the samples come from; empty when a script wrote them."
        ),
    )
    driver_method: str | None = Field(
        default=None,
        description=(
            "Method of the driver that read or set the value; empty when the test's own code "
            "recorded it."
        ),
    )
    instrument_resource_name: str | None = Field(
        default=None, description="Address of the instrument."
    )
    # Signal path of a wired port (Y169): same fields a measurement carries.
    instrument_channel: str | None = Field(default=None, description="Channel of the instrument.")
    uut_pin: str | None = Field(
        default=None, description="Pin of the unit where the samples were read."
    )
    site_index: int | None = Field(
        default=None,
        description="Number of the site that recorded the channel; empty with one site.",
    )


class ChannelEnded(EventBase):
    """A channel was sealed for this session.

    Position 2 lifecycle event. Fires when a session ends (all of its
    channels close) or when retention pruning removes a channel.
    Consumers tracking "still being written to" vs "no more data
    coming" key off this event. One per stream: a name read through two
    wirings ends twice, each carrying the name.

    Emission wiring lives downstream — for v0.2.0 initial cut the
    class exists; SessionEnded-tied emission lands in a follow-up.
    """

    event_type: Literal["channel.ended"] = "channel.ended"
    channel_id: str = Field(description="Name of the channel.")
    site_index: int | None = Field(
        default=None,
        description="Number of the site that recorded the channel; empty with one site.",
    )
    reason: str = Field(description="Why the recording ended.")


class ChannelCheckpointed(EventBase):
    """Low-rate liveness + progress marker from an active channel producer.

    A channel's samples ride the off-spine fan-out, so a long active channel
    emits nothing durable between ``ChannelStarted`` and ``ChannelEnded``. The
    producer's write path emits one of these when more than the configured
    cadence (``StreamTuning.checkpoint_interval_seconds``, default ``lease/3``) has
    elapsed since its last spine event, carrying the sample offset reached so far.

    It renews the session lease like any spine event (so the reaper tells a live
    channel apart from a crashed one) and records resumable progress. Bounded to
    one per cadence regardless of sample rate — never per-sample.
    """

    event_type: Literal["channel.checkpointed"] = "channel.checkpointed"
    uri: str = Field(description="Address of the recording.")
    sample_offset: int = Field(default=0, description="Number of samples that are saved so far.")


class InstrumentSet(EventBase):
    """Only in runs from before 0.8.0: a driver's set method was called."""

    event_type: Literal["instrument.set"] = "instrument.set"
    instrument_role: str = Field(
        description="Role of the instrument on the station, such as `dmm`."
    )
    channel_id: str = Field(description="Channel name under which the setting is recorded.")
    attribute: str = Field(description="Setting that was changed.")
    value: Any = Field(default=None, description="New value.")
    unit: str | None = Field(default=None, description="Unit of the value.")
    resource_name: str = Field(default="", description="Address of the instrument.")


class InstrumentConfigured(EventBase):
    """Only in runs from before 0.8.0: a driver's configure method was called."""

    event_type: Literal["instrument.configured"] = "instrument.configured"
    instrument_role: str = Field(
        description="Role of the instrument on the station, such as `dmm`."
    )
    method: str = Field(description="Method of the driver that was called.")
    parameters: dict[str, Any] = Field(
        default_factory=dict, description="Arguments of the call, by name."
    )
    resource_name: str = Field(default="", description="Address of the instrument.")


# ---------------------------------------------------------------------------
# Reservation events
# ---------------------------------------------------------------------------


class InstrumentReserved(EventBase, RefusesOldNames):
    """Emitted by the pool when an exclusive instrument reservation is acquired.

    ``waited_seconds`` is the monotonic duration of the acquire call — 0.0 when
    uncontended, positive when another holder was blocking.  Hold duration is
    derivable as ``InstrumentReleased.occurred_at − InstrumentReserved.occurred_at``.
    """

    renamed_fields: ClassVar[Mapping[str, str]] = {
        "role": "instrument_role",
        "waited_ms": "waited_seconds",
    }

    event_type: Literal["instrument.reserved"] = "instrument.reserved"
    instrument_role: str = Field(
        description="Role of the instrument on the station, such as `dmm`."
    )
    resource_name: str = Field(description="Address of the instrument.")
    waited_seconds: float = Field(
        description="Seconds that the step waited until the instrument was free."
    )
    step_index: int | None = Field(
        default=None, description="Position of the step in the run, counted from 0."
    )
    step_retry: int | None = Field(
        default=None, description="Attempt of the step: 0 for the first one, 1 for the first retry."
    )


class InstrumentReleased(EventBase, RefusesOldNames):
    """Emitted by the pool when an instrument reservation is released."""

    renamed_fields: ClassVar[Mapping[str, str]] = {"role": "instrument_role"}

    event_type: Literal["instrument.released"] = "instrument.released"
    instrument_role: str = Field(
        description="Role of the instrument on the station, such as `dmm`."
    )
    resource_name: str = Field(description="Address of the instrument.")
    step_index: int | None = Field(
        default=None, description="Position of the step in the run, counted from 0."
    )
    step_retry: int | None = Field(
        default=None, description="Attempt of the step: 0 for the first one, 1 for the first retry."
    )


# ---------------------------------------------------------------------------
# File events (Phase 2+)
# ---------------------------------------------------------------------------


class FileStarted(EventBase):
    """Emitted when a FileStore streaming sink opens.

    Once per ``file_id``. Announces an open stream for discovery
    ("what streams are open / done"); the final ``file://`` URI is
    announced via :class:`FileEnded` at close (it can't be known until
    the sink resolves a collision-free name).

    **File events are lifecycle-only** (the FileStore parallel of
    Position 2 for channels). Per-chunk events would flood the
    EventStore at high write rates (kHz captures, 30 fps video, etc.)
    for no real subscriber gain. Live consumers receive each chunk
    push-style via ephemeral frames (the files service, not the event
    log); they use EventStore only for discovery.
    """

    event_type: Literal["file.started"] = "file.started"
    file_id: UUID = Field(description="Id of the file.")
    name: str = Field(default="", description="Name of the file.")
    format: str = Field(default="", description="Format of the file, such as `png`.")


class FileEnded(EventBase):
    """Emitted when a FileStore streaming sink closes.

    Once per ``file_id``. ``uri`` is the final ``file://`` claim that
    callers can stash into the vector's outputs IO entry or hand to the
    artifact viewer. ``size_bytes`` is the total appended-byte count
    at close.
    """

    event_type: Literal["file.ended"] = "file.ended"
    file_id: UUID = Field(description="Id of the file.")
    uri: str | None = Field(default=None, description="Address of the file.")
    size_bytes: int | None = Field(default=None, description="Size of the file in bytes.")


class FileCheckpointed(EventBase):
    """Low-rate liveness + progress marker from an active file sink.

    A file stream's frames ride the off-spine fan-out, so a long active stream
    emits nothing durable between ``FileStarted`` and ``FileEnded``. The sink's
    write path emits one of these when more than the configured cadence
    (``StreamTuning.checkpoint_interval_seconds``, default ``lease/3``) has elapsed since
    its last spine event, carrying the byte offset reached so far.

    It renews the session lease like any spine event (so the reaper tells a live
    stream apart from a crashed one) and records resumable progress. Bounded to
    one per cadence regardless of write rate — never per-write.
    """

    event_type: Literal["file.checkpointed"] = "file.checkpointed"
    uri: str = Field(description="Address of the file.")
    byte_offset: int = Field(default=0, description="Number of bytes that are saved so far.")


# ---------------------------------------------------------------------------
# Prompt events
# ---------------------------------------------------------------------------


class PromptOpened(EventBase):
    """Emitted when an operator prompt is shown, pausing test execution."""

    event_type: Literal["prompt.opened"] = "prompt.opened"
    prompt_id: UUID = Field(description="Id of the prompt.")
    prompt_type: str | None = Field(
        description=(
            "Kind of prompt: `confirm`, `choice`, `text` or `number`; empty where an event "
            "saved by an earlier release does not say whether it asked for text or a number."
        )
    )
    title: str = Field(description="Title of the prompt.")
    message: str = Field(description="Text that the operator reads.")
    step_name: str | None = Field(default=None, description="Name of the step that asks.")
    blocking: bool = Field(default=True, description="True when the run waits for the answer.")
    choices: list[str] | None = Field(default=None, description="Answers to choose from, in order.")
    input_type: str | None = Field(default=None, description="What is entered: `text` or `number`.")
    agent_answers_allowed: bool | None = Field(
        default=None, description="True when an AI agent may give an answer of its own."
    )
    suggestions: list[str] | None = Field(
        default=None, description="Values that were entered for this prompt before, newest first."
    )
    image: str | None = Field(
        default=None,
        description=(
            "Address of the picture shown with the question, as `file://_content/<sha256>.<ext>`."
        ),
    )


class PromptAnswer(BaseModel):
    """An answer to an operator prompt, in the terms the prompt asks in."""

    confirmed: bool = Field(default=False, description="True to continue, for a confirm prompt.")
    choice: int | None = Field(
        default=None, description="Position of the chosen answer in `choices`, counted from 0."
    )
    value: str | None = Field(default=None, description="Text or number that was entered.")
    stopped: bool = Field(default=False, description="True to stop the run.")

    @model_validator(mode="before")
    @classmethod
    def _renamed(cls, data: Any) -> Any:
        if isinstance(data, dict) and "cancelled" in data:
            raise ValueError("`cancelled` is now `stopped`")
        return data


#: Who chose an answer to a prompt (Y280).
AnsweredBy = Literal["operator", "agent", "agent_relayed"]


class PromptAnswerOffered(EventBase):
    """Emitted by any process that answers an open prompt. The asking run is the sole judge:
    it takes the first valid offer and records ``PromptAnswered``; an offer it does not take
    stays in the log as an unmatched offer."""

    event_type: Literal["prompt.answer_offered"] = "prompt.answer_offered"
    prompt_id: UUID = Field(description="Id of the prompt.")
    answer: PromptAnswer = Field(description="Answer that was given.")
    answered_by: AnsweredBy = Field(
        default="operator",
        description=(
            "Who chose the answer: `operator`; `agent_relayed`, a person's answer that an AI "
            "agent passed on; or `agent`, an AI agent's own answer."
        ),
    )


class PromptAnswered(EventBase):
    """Emitted when an operator prompt receives a response."""

    event_type: Literal["prompt.answered"] = "prompt.answered"
    prompt_id: UUID = Field(description="Id of the prompt.")
    prompt_type: str | None = Field(
        description=(
            "Kind of prompt: `confirm`, `choice`, `text` or `number`; empty where an event "
            "saved by an earlier release does not say whether it asked for text or a number."
        )
    )
    response_type: str = Field(
        description=(
            "How the prompt ended: `answered`, `auto_answered`, `agent_answered`, "
            "`stopped` or `timed_out`."
        )
    )
    duration_seconds: float = Field(description="Seconds that the prompt was open.")
    value: str | None = Field(default=None, description="Text or number that was entered.")
    choice: int | None = Field(
        default=None, description="Position of the chosen answer in `choices`, counted from 0."
    )


# ---------------------------------------------------------------------------
# Category grouping constants
# ---------------------------------------------------------------------------

SESSION_EVENTS = {SessionStarted, SessionEnded}
RUN_EVENTS = {RunStarted, RunEnded, RunMaterialized, WarningRaised}
SITE_EVENTS = {SiteStarted, SiteEnded, SyncArrived, SyncReleased}
FIXTURE_EVENTS = {
    InstrumentConnected,
    InstrumentIdentityVerified,
    InstrumentDisconnected,
}
TEST_EVENTS = {
    StepStarted,
    MeasurementRecorded,
    OutputRecorded,
    StepEnded,
    VectorStarted,
    VectorEnded,
    StepsDiscovered,
}
ROUTE_EVENTS = {RouteClosed, RouteOpened}
INSTRUMENT_EVENTS = {InstrumentSet, InstrumentConfigured, InstrumentReserved, InstrumentReleased}
CHANNEL_EVENTS = {ChannelStarted, ChannelEnded, ChannelCheckpointed}
FILE_EVENTS = {FileStarted, FileEnded, FileCheckpointed}
PROMPT_EVENTS = {PromptOpened, PromptAnswerOffered, PromptAnswered}
ALL_EVENTS = (
    SESSION_EVENTS
    | RUN_EVENTS
    | SITE_EVENTS
    | FIXTURE_EVENTS
    | TEST_EVENTS
    | ROUTE_EVENTS
    | INSTRUMENT_EVENTS
    | CHANNEL_EVENTS
    | FILE_EVENTS
    | PROMPT_EVENTS
)

# What an event filter accepts.
EVENT_TYPE_NAMES: tuple[str, ...] = tuple(
    sorted(cls.model_fields["event_type"].default for cls in ALL_EVENTS)
)

# Discriminated union type for deserialization
Event = Annotated[
    SessionStarted
    | SessionEnded
    | RunStarted
    | RunEnded
    | RunMaterialized
    | WarningRaised
    | SiteStarted
    | SiteEnded
    | SyncArrived
    | SyncReleased
    | InstrumentConnected
    | InstrumentIdentityVerified
    | InstrumentDisconnected
    | StepStarted
    | MeasurementRecorded
    | OutputRecorded
    | StepEnded
    | VectorStarted
    | VectorEnded
    | StepsDiscovered
    | RouteClosed
    | RouteOpened
    | InstrumentSet
    | InstrumentConfigured
    | InstrumentReserved
    | InstrumentReleased
    | ChannelStarted
    | ChannelEnded
    | ChannelCheckpointed
    | FileStarted
    | FileEnded
    | FileCheckpointed
    | PromptOpened
    | PromptAnswerOffered
    | PromptAnswered,
    Field(discriminator="event_type"),
]
