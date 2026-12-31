"""Test run logging for accumulating measurements."""

from __future__ import annotations

import contextlib
import hashlib
import os
import socket
from collections.abc import Callable, Iterable, Mapping
from contextvars import Token
from datetime import datetime, tzinfo
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from tzlocal import get_localzone_name

from testerkit.config_errors import ConfigError
from testerkit.data._json_safe import coerce_dict
from testerkit.data.backends._row_helpers import build_input_columns, build_output_columns
from testerkit.data.data_dir import get_or_create_machine_id
from testerkit.data.events import (
    MeasurementRecorded,
    RunEnded,
    StepEnded,
    StepStarted,
    VectorEnded,
    VectorStarted,
)
from testerkit.data.models import (
    UUT,
    Measurement,
    Outcome,
    TestRun,
    TestStep,
    TestVector,
    _utcnow,
    escalate_outcome,
)
from testerkit.execution._state import (
    characteristic_of_the_call,
    characteristic_taken_as_given,
    get_active_characteristic,
    get_active_connection,
    get_active_limits,
    get_active_part_context,
    get_active_vector_params,
    get_current_context,
    get_current_site_index,
    get_current_site_name,
    get_current_step,
    get_current_vector,
    get_limit_layers,
    get_removed_limits,
    names_its_connection,
    note_measured,
    push_current_step,
    push_current_vector,
    reset_current_step,
    reset_current_vector,
)
from testerkit.execution.fixture_phase import refuse_in_fixture
from testerkit.execution.limits import limit_in_unit
from testerkit.execution.sidecar import check_one_unit as check_one_unit_of
from testerkit.execution.sidecar import (
    resolve_characteristic_limit,
    resolve_limit,
    unknown_characteristic_error,
)
from testerkit.models.test_config import Limit, coerce_limit, numeric_nominal

if TYPE_CHECKING:
    from testerkit.data.event_log import EventLog
    from testerkit.environment import EnvironmentSnapshot
    from testerkit.execution.phase_policy import PhaseRules
    from testerkit.models.instrument import InstrumentRecord
    from testerkit.models.test_config import FixtureConnection


# Re-exported from the data layer — lives there to avoid importing the
# execution framework just for a tuple of field name strings.
from testerkit.data.backends._row_helpers import (
    INSTRUMENT_STRUCT_FIELDS as INSTRUMENT_STRUCT_FIELDS,  # noqa: F401
)

# Sentinel distinguishing "caller didn't pass site_name" from "caller
# explicitly passed None" — unlike site_index (always an int, so a bare
# ``None`` default is unambiguous), site_name's real value can itself be
# None, so a plain None default can't tell "unset" from "explicitly no name".
_UNSET: Any = object()


def mark_judged(step_id: str) -> None:
    """Flag the step as judged, so a clean exit lands as PASSED rather than DONE.

    A no-op outside pytest, where the flag is unused.
    """
    try:
        from testerkit.pytest_plugin.hooks import mark_step_judgment_intent
    except ImportError:
        return
    mark_step_judgment_intent(step_id)


def instrument_info_fields(rec: InstrumentRecord, *, connected: bool) -> dict[str, Any]:
    """Return ``{manufacturer, model, serial_number, firmware}`` from a record.

    The role's serial pin stands in only for a *connected* instrument that reports none: a role
    that nothing connected did not use that unit.

    Used by the plugin's ``InstrumentConnected`` event emitter — keeps the
    ``if rec.info else None`` dance in one place.
    """
    info = rec.info
    return {
        "manufacturer": info.manufacturer if info else None,
        "model": info.model if info else None,
        "serial_number": rec.recorded_serial() if connected else info.serial,
        "firmware": info.firmware if info else None,
    }


def _stringify_comparator(cmp_raw: Any) -> str | None:
    """Render a comparator value for the ``Measurement.comparator`` string field.

    Accepts a :class:`Comparator` enum, a raw string, or ``None``. Enums
    return their ``.value`` attribute; other non-``None`` values are
    coerced via ``str(...)``. Used by :meth:`RunScope.measure` to
    produce the canonical row shape.
    """
    if cmp_raw is None:
        return None
    return str(cmp_raw.value) if hasattr(cmp_raw, "value") else str(cmp_raw)


def _normalize_comparator(val: Any) -> Any:
    """Coerce a comparator value (str / enum / None) to a :class:`Comparator`.

    Shared by inline-kwarg resolution (:func:`_resolve_measurement_limit`)
    and config parsing (``plugin._parse_limits_block``) so both paths
    produce identical enum values. ``None`` maps to the default ``GELE``.
    """
    # Inline import: breaks runtime cycle with plugin (which imports this module).
    from testerkit.models.enums import Comparator

    if val is None:
        return Comparator.GELE
    if isinstance(val, Comparator):
        return val
    return Comparator(val)


def _limit_from_dict(spec: Any, *, unit_override: str | None = None) -> Limit:
    """Build a :class:`Limit` from a mapping of low/high/nominal/unit/comparator.

    Shared by config parsing (``plugin._parse_limits_block``) and any
    future dict-shaped limit source. The ``unit_override`` lets callers
    prefer a caller-supplied unit when the dict itself has no ``unit``.
    """
    return Limit(
        low=spec.get("low"),
        high=spec.get("high"),
        nominal=spec.get("nominal"),
        unit=spec.get("unit", unit_override or ""),
        spec_ref=spec.get("spec_ref"),
        comparator=_normalize_comparator(spec.get("comparator")),
    )


def _auto_traceability(name: str) -> dict[str, Any]:
    """Resolve traceability fields for a measurement ``name``.

    Resolution order:

    1. **Active :class:`FixtureConnection`** (from ``_active_connection_var``,
       pushed by ``ConnectionIterator`` while the test iterates
       ``ctx.connections``). When set, this is the authoritative source
       for ``uut_pin`` / ``net`` / ``fixture_connection`` /
       ``instrument_role`` / ``instrument_channel`` /
       ``instrument_terminal`` — the connection IS the row's pin.
    2. **Legacy name-match against the active PartContext**: when no
       connection is active, fall back to ``spec.get_pin_info(name)``
       for rows whose measurement label happens to equal a characteristic
       id. This branch exists for the transition period and will be
       dropped once demos and tests have moved to the spec/connections markers.

    Returns a dict with any of ``uut_pin``, ``net``, ``fixture_connection``,
    ``instrument_role``, ``instrument_channel``,
    ``instrument_terminal``, ``characteristic``, ``spec_ref`` — callers use
    ``.get(...)`` so pure-pytest runs (no spec, no connections) fall through
    silently.
    """
    result: dict[str, Any] = {}

    conn = get_active_connection()
    if conn is not None:
        if conn.uut_pin is not None:
            result["uut_pin"] = conn.uut_pin
        if conn.net is not None:
            result["net"] = conn.net
        result["fixture_connection"] = conn.name
        result["instrument_role"] = conn.instrument_role
        if conn.instrument_channel is not None:
            result["instrument_channel"] = conn.instrument_channel
        if conn.instrument_terminal is not None:
            result["instrument_terminal"] = conn.instrument_terminal
        return result

    spec = get_active_part_context()
    if spec is None:
        return result

    try:
        pin_info = spec.get_pin_info(name)
    except KeyError:
        return result
    if not pin_info:
        return result

    result["uut_pin"] = pin_info.get("uut_pin")
    result["fixture_connection"] = pin_info.get("fixture_connection")
    result["instrument_channel"] = pin_info.get("instrument_channel")
    result["characteristic"] = name

    fc_name = pin_info.get("fixture_connection")
    if fc_name and spec.fixture is not None:
        fc = spec.fixture.connections.get(fc_name)
        if fc is not None:
            result["instrument_role"] = fc.instrument_role

    return result


def _characteristic_to_save(
    name: str, of_the_limit: str | None, spec: Any, refused: ConfigError | None
) -> tuple[str | None, ConfigError | None]:
    """The characteristic that the row of reading *name* saves, for pytest's verbs and for
    ``TestHarness``, and why the reading is refused.

    It is the limit's, else the one the call names, else the one the reading is named after,
    else the one the loop or the test's marker names. One that the part doesn't have refuses
    the reading. A reading already *refused* keeps only what its name says.
    """
    named = characteristic_of_the_call()
    of_its_name = None
    if spec is not None and get_active_connection() is None and name in spec.part.characteristics:
        of_its_name = name
    if refused is None and spec is not None:
        for char_id in (of_the_limit, named):
            if char_id and char_id not in spec.part.characteristics:
                refused = unknown_characteristic_error(spec.part, char_id, field=name)
    if refused is not None:
        return of_its_name, refused
    found = of_the_limit or named or of_its_name
    return found or (None if spec is None else _characteristic_of_the_reading()), None


def _resolve_measurement_limit(
    name: str,
    inline_any: bool,
    low: float | None,
    high: float | None,
    nominal: float | None,
    comparator: Any,
    limit: Limit | None,
    unit: str | None,
) -> Limit | None:
    """Return a Limit or None per :meth:`RunScope.measure`'s resolution chain.

    Chain order: inline low/high/nominal/comparator → explicit ``limit=``
    → active configured limits → active part context → unchecked (None).

    Graceful degradation: both ``get_active_limits`` (config) and
    ``get_active_part_context`` (part YAML) may be empty/None in
    pure-pytest runs; in that case returns ``None`` and the measurement
    is recorded unchecked. The spec read is a one-way ContextVar snapshot
    at write time — not a runtime call on the spec module — so the
    ``test → spec → logger`` data-flow rule from the plugin plan still
    holds. Lives at module scope so it can be tested in isolation from
    ``RunScope`` instance state.
    """
    if inline_any:
        return _limit_from_dict(
            {
                "low": low,
                "high": high,
                "nominal": nominal,
                "unit": unit or "",
                "comparator": comparator,
            }
        )
    if limit is not None:
        return limit

    cfg = get_active_limits().get(name)
    if cfg is not None:
        # cfg is a MeasurementLimitConfig — resolve against active state
        # (vector params, spec context) at measurement
        # time, including band matching with sibling-as-catch-all fallback.
        return resolve_limit(cfg, test_char=get_active_characteristic(), name=name)

    if name in get_removed_limits():  # ``null``: the part's limit does not apply either
        return None

    return resolve_characteristic_limit(get_active_part_context(), name, get_active_vector_params())


def check_one_unit(name: str, unit: str | None, value: Any, resolved: Limit) -> None:
    """The one-unit check of the running test's limits and part, for `verify` and `measure`.

    `resolved` is the limit about to judge, which a function or the call may have built.
    """
    context = get_active_part_context()
    cfg = get_active_limits().get(name)
    check_one_unit_of(
        name,
        unit,
        value,
        (*get_limit_layers().get(name, ()), *(() if cfg is None else (cfg,)), resolved),
        part=None if context is None else context.part,
        params=get_active_vector_params(),
        test_char=get_active_characteristic(),
        named_char=_characteristic_of_the_reading(),
    )


def _characteristic_of_the_reading() -> str | None:
    """The characteristic whose unit the reading is in: the named one, and with ``connection=``
    only when the call itself names it or it is measured at that connection."""
    named = get_active_characteristic()
    if not names_its_connection():
        return named
    given = characteristic_taken_as_given()
    return given or (None if named is None or _elsewhere(named) else named)


def _elsewhere(characteristic: str) -> tuple[FixtureConnection, str, str] | None:
    """When *characteristic* is not on the active connection: that connection, its place on the
    part, and where the characteristic is. ``None`` when it is there or nothing can tell."""
    connection, spec = get_active_connection(), get_active_part_context()
    if connection is None or spec is None:
        return None
    owner, pins = spec.part.characteristics.get(characteristic), spec.part.pins
    place = connection.uut_pin or connection.net
    if owner is None or place is None:
        return None
    group = spec.part.signal_groups.get(owner.signal_group) if owner.signal_group else None
    own = owner.resolved_pins or ([signal.pin for signal in group.signals] if group else [])
    if place in own:
        return None
    # Pins on one net are one place, and a connection may name only its net.
    here = {connection.net, pins[place].net if place in pins else None} - {None}
    if owner.net in here or any(pin in pins and pins[pin].net in here for pin in own):
        return None
    return connection, place, f"pin {', '.join(own)}" if own else f"net {owner.net}"


def _refuse_another_pin(name: str, characteristic: str | None) -> None:
    """Stop a reading whose characteristic is not on the connection the test's loop is at.

    One loop over the pins of several characteristics runs a check on each of them, so without
    this a ground current is also stored as a reading of the output pin. A characteristic the
    test names itself (``verify(..., characteristic=)``, ``for_characteristic``) is taken as given
    when it is the limit's own.
    """
    if characteristic is None or characteristic == characteristic_taken_as_given():
        return
    found = _elsewhere(characteristic)
    if found is None:
        return
    connection, place, where = found
    if names_its_connection():
        at = f"but `connection=` names {connection.name!r}, on {place}"
        fix = f"name the connection at {where}, or leave this limit's measurement off it"
    else:
        at = f"but connection {connection.name!r}, on {place}, is the active one"
        fix = (
            f"loop over `connections.for_characteristic({characteristic!r})`, or keep "
            "the limits of other characteristics off this step"
        )
    raise ConfigError(
        field=name,
        problem=f"characteristic {characteristic!r} is on {where}, {at}",
        fix=fix,
    )


def instrument_cal_fields(rec: InstrumentRecord) -> dict[str, Any]:
    """Return the calibration fields and the two source words from a record.

    ``cal_due`` is the driver's date when it reported one, else the asset's. Dates are
    ISO-formatted. None-safe over missing ``calibration``.
    """
    cal = rec.calibration
    return {
        "cal_due": rec.cal_due_iso(),
        "cal_last": cal.last.isoformat() if cal and cal.last else None,
        "cal_certificate": cal.certificate if cal else None,
        "cal_lab": cal.lab if cal else None,
        "identity_source": rec.identity_source(),
        "cal_source": rec.cal_source(),
    }


def _sources_over(
    given: Mapping[str, str], configured: Mapping[str, Any], sources: Mapping[str, str]
) -> dict[str, str]:
    """The *given* sources of inputs, with ``configure()`` over them: a value it replaced is
    the source ``configure()`` had, so one the code set has none."""
    kept = {name: source for name, source in given.items() if name not in configured}
    return {**kept, **sources}


class DuplicateMeasurementError(Exception):
    """Raised when a measurement name is recorded twice in one step.

    Not an ``AssertionError``: it is a mistake in the test, so the step is
    errored, not failed. The dedup rule is enforced in
    :meth:`RunScope.measure`; bypass explicitly via
    ``allow_repeat=True``.
    """


def _parse_uuid(value: str) -> UUID:
    """Parse a string as UUID, falling back to deterministic md5 hash."""
    try:
        return UUID(value)
    except ValueError:
        h = hashlib.md5(value.encode()).hexdigest()
        return UUID(h)


def launched_run_id() -> UUID | None:
    """The run id a launcher (``testerkit serve``) assigned to this process's run, if any.

    Known before the run starts, so a prompt asked at session start can already be
    tagged with the run the operator is watching.
    """
    env_id = os.environ.get("_TESTERKIT_RUN_ID")
    return _parse_uuid(env_id) if env_id else None


def _get_run_id() -> UUID:
    """Get run ID from environment or generate new one."""
    return launched_run_id() or uuid4()


def _offset_minutes(moment: datetime, zone: tzinfo | None) -> int | None:
    offset = moment.astimezone(zone).utcoffset()
    return None if offset is None else round(offset.total_seconds() / 60)


def station_time_at(
    started_at: datetime, timezone: str | None = None
) -> tuple[int | None, str | None]:
    """The station's local-time offset (minutes east of UTC) and IANA zone name at
    ``started_at``.

    With ``timezone`` (the station YAML override) both come from that zone. Otherwise the
    offset is the machine's own at ``started_at`` and the name comes from ``tzlocal``; the
    name is dropped (None) on any failure, an unknown name, or an offset at ``started_at``
    that disagrees with the machine's. The offset is kept in every case.
    """
    if timezone is not None:
        return _offset_minutes(started_at, ZoneInfo(timezone)), timezone
    offset = _offset_minutes(started_at, None)
    try:
        name = get_localzone_name()
        if _offset_minutes(started_at, ZoneInfo(name)) != offset:
            name = None
    except Exception:  # tzlocal raises when no zone is configured; the name is a label only
        name = None
    return offset, name


class RunScope:
    """Accumulates measurements during test run, produces TestRun.

    Optionally streams typed events to an event log (JSONL) for live
    observability and crash recovery. When an ``EventLog`` is wired,
    events are emitted as they happen and dispatched to subscribers
    (the runs service's materializer is the canonical consumer).
    """

    __test__ = False  # Prevent pytest collection

    def __init__(
        self,
        uut_serial: str,
        station_definition: str | None,
        station_name: str | None = None,
        station_location: str | None = None,
        station_hostname: str | None = None,
        station_serial_number: str | None = None,
        station_manufacturer: str | None = None,
        station_model: str | None = None,
        station_timezone: str | None = None,
        machine_id: str | None = None,
        operator_id: str | None = None,
        operator_name: str | None = None,
        test_phase: str | None = None,
        run_rehearsal: bool | None = None,
        sequence_id: str | None = None,
        profile: str | None = None,
        session_inputs: dict[str, str] | None = None,
        session_id: UUID | None = None,
        run_id: UUID | str | None = None,
        # Part traceability
        part_definition: str | None = None,
        part_name: str | None = None,
        part_revision: str | None = None,
        # Fixture traceability
        fixture_definition: str | None = None,
        fixture_serial_number: str | None = None,
        fixture_manufacturer: str | None = None,
        fixture_model: str | None = None,
        # UUT details
        uut_part_number: str | None = None,
        uut_revision: str | None = None,
        uut_lot_number: str | None = None,
        uut_identity_source: str | None = None,
        # Code traceability
        git_commit: str | None = None,
        git_branch: str | None = None,
        git_remote: str | None = None,
        project_name: str | None = None,
        # SHA-256 of the run's config manifest (the config sections it used)
        config_hash: str | None = None,
        # Project directory — used for auto-detection (git, etc.)
        project_dir: str | Path | None = None,
        # Results storage
        data_dir: str | Path | None = None,
        # Instrument records for identity + calibration traceability
        instruments: dict[str, InstrumentRecord] | None = None,
        # Environment snapshot for software traceability
        environment: EnvironmentSnapshot | None = None,
        # Execution lane — explicit kwargs so a non-pytest caller can pass
        # site identity directly without touching execution._state. Both
        # fall back to the resolved site ContextVars when not passed (the
        # pytest plugin's callers). site_index is always an int, so a bare
        # ``None`` unambiguously means "not passed"; site_name's real value
        # can itself be None, so it uses the ``_UNSET`` sentinel instead.
        site_index: int | None = None,
        site_name: str | None = _UNSET,
    ):
        # Use provided run_id, environment variable, or generate new
        if isinstance(run_id, str):
            run_id = _parse_uuid(run_id)
        elif run_id is None:
            run_id = _get_run_id()

        _session_id = session_id if session_id is not None else uuid4()

        # Auto-detect git info and project name when not provided
        if git_commit is None or git_branch is None or git_remote is None or project_name is None:
            from testerkit.execution._git import get_git_info, get_project_name

            if git_commit is None or git_branch is None or git_remote is None:
                info = get_git_info(project_dir)
                if git_commit is None:
                    git_commit = info.commit
                if git_branch is None:
                    git_branch = info.branch
                if git_remote is None:
                    git_remote = info.remote

            if project_name is None:
                project_name = get_project_name(project_dir)

        self.test_run = TestRun(
            run_id=run_id,
            session_id=_session_id,
            uut=UUT(
                uut_serial_number=uut_serial,
                uut_part_number=uut_part_number,
                uut_revision=uut_revision,
                uut_lot_number=uut_lot_number,
            ),
            uut_identity_source=uut_identity_source,
            station_definition=station_definition,
            station_name=station_name,
            station_location=station_location,
            station_hostname=station_hostname or socket.gethostname(),
            station_serial_number=station_serial_number,
            station_manufacturer=station_manufacturer,
            station_model=station_model,
            # Inherited from the session (the source-of-truth capture point —
            # a session can exist with no run) when the caller passes it;
            # falls back to the same chokepoint accessor for a bare RunScope
            # constructed outside any open session (e.g. direct tests).
            machine_id=machine_id or get_or_create_machine_id(),
            operator_id=operator_id,
            operator_name=operator_name,
            test_phase=test_phase,
            run_rehearsal=run_rehearsal,
            sequence_id=sequence_id,
            profile_id=profile,
            session_inputs=session_inputs or {},
            part_definition=part_definition,
            part_name=part_name,
            part_revision=part_revision,
            fixture_definition=fixture_definition,
            fixture_serial_number=fixture_serial_number,
            fixture_manufacturer=fixture_manufacturer,
            fixture_model=fixture_model,
            git_commit=git_commit,
            git_branch=git_branch,
            git_remote=git_remote,
            project_name=project_name,
            config_hash=config_hash,
        )
        # The station's local time at THIS run's start (its own ``started_at``, not a second
        # clock read, so the offset and the instant it buckets cannot straddle a DST switch).
        # ``station_timezone`` here is the station YAML override, when set.
        (
            self.test_run.station_utc_offset_minutes,
            self.test_run.station_timezone,
        ) = station_time_at(self.test_run.started_at, station_timezone)
        # Stamp the execution lane — explicit kwargs win; otherwise fall back
        # to the resolved site ContextVars (0/None when nothing installed
        # one, e.g. non-pytest callers, or whatever a runner adapter resolved
        # — pytest's plugin does this in hooks._resolve_and_install_site at
        # sessionstart). Every other identity-field reader sources
        # site_index/site_name off TestRun uniformly rather than reaching
        # into the ContextVar.
        self.test_run.site_index = get_current_site_index() if site_index is None else site_index
        self.test_run.site_name = get_current_site_name() if site_name is _UNSET else site_name
        # Serialize environment eagerly so every event has it
        if environment is not None:
            self.test_run.environment_json = environment.model_dump_json()
        self._current_step_index: int = -1  # the innermost open step's
        self._last_step_index: int = -1  # the one given out last
        # For each open step, the index to go back to when it ends.
        self._outer_step_index: dict[UUID, int] = {}
        self._step_stack: list[str] = []  # Path components for nested steps
        # Per-step set of measurement names that have been written. Reset in
        # start_step() so each step starts with a clean slate; used by
        # ``measure()`` to raise DuplicateMeasurementError on accidental
        # double-logs within a step.
        self._step_seen_names: set[tuple[str, str | None, int | None, int | None]] = set()
        # Measurement names a ``verify`` recorded unjudged (and warned about) in this run.
        self.unlimited_names: set[str] = set()
        # The phase decision made at launch (a pytest run sets it); not persisted.
        self.phase_rules: PhaseRules | None = None
        self._step_seen_repeatable: set[tuple[str, str | None, int | None, int | None]] = set()
        # Stacks of contextvar tokens — one entry per nested step / vector.
        # Single-token tracking would collapse parent state once a child
        # ended (resetting via the child's token leaves the parent's
        # contextvar pointing at the wrong step), so we keep a full stack.
        self._step_tokens: list[Token[TestStep | None]] = []
        self._ended_steps: dict[UUID, StepEnded] = {}
        self._vector_tokens: list[Token[TestVector | None]] = []
        self._outer_vector_tokens: list[Token[TestVector | None]] = []
        self._owning_contexts: list[Any] = []
        self._step_enclosing: list[TestVector | None] = []
        # Per-step snapshot of the configured params that were AMBIENT — set
        # before the step's own vector began. ``None`` means the step never
        # opened an own vector (plain/ambient step), so its full configured
        # params are step-scope. A non-None snapshot (set by begin_outer_vector)
        # is the pre-vector layer: the step keeps exactly this, and everything
        # configured after the vector opened rides the vector. This is the
        # ``configure()`` layering — base layer on the step, per-vector layer on
        # the vector — that makes a swept-body configure() land on the vector,
        # not the fused rollup step.
        self._step_ambient_config: list[dict[str, Any] | None] = []
        # Units twin of ``_step_ambient_config`` — same ambient (pre-vector)
        # snapshot, just for ``configured_units`` instead of ``configured_params``.
        # Kept as a parallel stack (rather than folding units into the same
        # dict) so a step that opened no vector still resolves ``None`` for
        # both and falls back to the live context uniformly.
        self._step_ambient_config_units: list[dict[str, str] | None] = []
        # The inputs a step declares for itself when it opens (a call's ``params:``).
        self._step_declared_inputs: list[dict[str, Any]] = []
        # Clear contextvars — each logger owns its execution context
        push_current_step(None)
        push_current_vector(None)
        self._instruments: dict[str, InstrumentRecord] = instruments or {}

        # Event log for typed event streaming
        self._event_log: EventLog | None = None
        self._session_id: UUID = self.test_run.session_id
        self._data_dir = Path(data_dir) if data_dir is not None else None
        # Accumulates run-level outcome contributions that don't belong
        # to any step (setup-phase failures before a step opened,
        # keyboard interrupts). ``finalize()`` folds this into the
        # retry-aware step rollup to produce the final run outcome.
        # Mutate only via :meth:`record_external_outcome` — that's the
        # public surface for hook code; the underscore guards against
        # ad-hoc reads.
        self._external_run_outcome: Outcome | None = None
        # Why the run ended abnormally (the first stated reason), carried on RunEnded.
        self._run_message: str | None = None
        self._cleanup_note: str | None = None
        # The run's own recorded values, held while the run is open and emitted on RunEnded.
        self._run_inputs: dict[str, Any] = {}
        self._run_outputs: dict[str, Any] = {}
        # What ``observe`` was given for the run, and by fixtures outside a test, by place.
        self.observed: dict[str, dict[str, tuple[Any, str | None]]] = {}
        self._run_input_units: dict[str, str] = {}
        self._run_output_units: dict[str, str] = {}
        self._run_output_pins: dict[str, str] = {}
        self._run_input_source_methods: dict[str, str] = {}
        self._run_output_source_methods: dict[str, str] = {}
        # finalize() is idempotent — set once it has emitted RunEnded so a
        # second call (e.g. pytest_sessionfinish finalizing on KeyboardInterrupt
        # before the run fixture's teardown) does not double-emit.
        self._finalized: bool = False
        # Per-(step_path, step_target, vector_outer_index, vector_index) execution count.
        # Survives pytest reruns (RunScope is session-scoped, set once per run),
        # so it counts every occurrence of a vector point across the whole run —
        # in-body retries AND outer item reruns alike. Sourced as the event-time
        # ``vector_retry`` (the occurrence ordinal) at VectorStarted emit.
        self._vector_occurrences: dict[tuple[str, str | None, int | None, int], int] = {}
        # A step whose items loop over their vectors gives out its vector indexes as they are
        # taken: per-(step_path, step_target, vector_outer_index), where each (item, part) starts,
        # and the index after the last one given out.
        self._index_starts: dict[
            tuple[str, str | None, int | None], dict[tuple[str | None, str], int]
        ] = {}
        self._index_ends: dict[tuple[str, str | None, int | None], int] = {}
        # The vector of such an item itself, not yet announced: it becomes one of the step's
        # vectors only if something is recorded in it, outside the loop.
        self._unannounced_vector: TestVector | None = None

    def next_vector_occurrence(
        self,
        step_path: str,
        step_target: str | None,
        vector_outer_index: int | None,
        vector_index: int,
    ) -> int:
        """Return the 0-based ordinal of this run of one point of a step.

        Returns the current count then increments. The outer index keeps
        distinct outer-sweep executions of the same inner point from being
        counted as retries of each other, and the step's target does the same for
        tests of the same name in different files.
        """
        key = (step_path, step_target, vector_outer_index, vector_index)
        n = self._vector_occurrences.get(key, 0)
        self._vector_occurrences[key] = n + 1
        return n

    def first_vector_index(self, part: str, count: int) -> int:
        """The first of the *count* vector indexes of a *part* (``item`` or ``loop``) of the item
        that loops over its vectors in the current step.

        Items of one step, such as the variants of a fixture's ``params``, each get indexes of
        their own: they are other vectors, not retries. A retry of an item gets its indexes again.
        """
        step = get_current_step()
        if step is None:
            return 0
        enc = self._step_enclosing[-1] if self._step_enclosing else None
        key = (step.step_path, step.step_target, enc.index if enc is not None else None)
        starts = self._index_starts.setdefault(key, {})
        taker = (step._item_id, part)
        if taker not in starts:
            starts[taker] = self._index_ends.get(key, 0)
            self._index_ends[key] = starts[taker] + count
        return starts[taker]

    def record_external_outcome(self, outcome: Outcome | None) -> None:
        """Fold a run-level outcome contribution that has no owning step.

        Setup-phase failures and keyboard interrupts produce an
        outcome that can't attach to a step (none was opened, or the
        signal is run-scoped). Hook code calls this instead of
        mutating ``_external_run_outcome`` directly. ``finalize()``
        merges the accumulator with the retry-aware step rollup.
        """
        if outcome is None:
            return
        self._external_run_outcome = escalate_outcome(self._external_run_outcome, outcome)

    def record_run_message(self, message: str | None) -> None:
        """Keep why the run ended abnormally (operator Stop, Ctrl-C, a crash outside any
        step). The first stated reason wins; ``finalize()`` carries it on ``RunEnded``."""
        if message and self._run_message is None:
            self._run_message = message

    def set_cleanup_note(self, note: str | None) -> None:
        """What broke in the run's cleanup steps. It is kept apart from the reason the run
        ended abnormally and joined after it when the run closes, so a stop that comes after a
        broken step still has its place first."""
        self._cleanup_note = note

    @property
    def run_message(self) -> str | None:
        """The run's message: why it ended abnormally, then what broke in its cleanup."""
        parts = [part for part in (self._run_message, self._cleanup_note) if part]
        return "; ".join(parts) or None

    def record_run_input(
        self,
        name: str,
        value: Any,
        *,
        unit: str | None = None,
        source_method: str | None = None,
    ) -> None:
        """Record an input of the run itself; it rides ``RunEnded`` into the run row."""
        self._run_inputs[name] = value
        if unit:
            self._run_input_units[name] = unit
        if source_method:
            self._run_input_source_methods[name] = source_method
        else:
            self._run_input_source_methods.pop(name, None)

    def record_run_output(
        self,
        name: str,
        value: Any,
        *,
        unit: str | None = None,
        pin: str | None = None,
        source_method: str | None = None,
    ) -> None:
        """Record an output of the run itself; it rides ``RunEnded`` into the run row."""
        self._run_outputs[name] = value
        if unit:
            self._run_output_units[name] = unit
        if pin:
            self._run_output_pins[name] = pin
        if source_method:
            self._run_output_source_methods[name] = source_method

    @property
    def event_log(self) -> EventLog | None:
        """Get the event log, if enabled."""
        return self._event_log

    @event_log.setter
    def event_log(self, log: EventLog | None) -> None:
        self._event_log = log

    @property
    def event_log_path(self) -> Path | None:
        """Get the event log file path, if enabled."""
        if self._event_log is not None:
            return self._event_log.path
        return None

    def _make_ref_saver(self) -> Callable[[str, str, Any], str]:
        """Return a ref-saver bound to this logger's session.

        Item 1d: ``build_output_columns`` calls back into the ref
        saver for blob outputs that haven't already been URI'd by
        the verb layer. Pre-1d this routed to ``EventLog.save_ref``
        (writing into ``events/{sid}_ref/``); post-1d every artifact
        goes to FileStore so the run + its blobs share one
        session-keyed dir under ``files/``.
        """
        # Lazy: data.files transitively imports PIL / serializer
        # chain that's only needed at ref-save time. Keeps logger
        # module-load fast for the common no-blob measurement path.
        from testerkit.data.files import get_filestore  # noqa: PLC0415

        filestore = get_filestore()
        session_id_str = str(self._session_id)

        def _save(vector_id: str, key: str, value: Any) -> str:
            return filestore.write(
                key,
                value,
                session_id=session_id_str,
                vector_id=vector_id,
            )

        return _save

    def start_step(
        self,
        name: str,
        description: str | None = None,
        *,
        step_index: int | None = None,
        step_retry: int = 0,
        step_type: str | None = None,
        step_section: str | None = None,
        step_target: str | None = None,
        class_name: str | None = None,
        markers: str | None = None,
        step_path: str | None = None,
        inputs: dict[str, Any] | None = None,
    ):
        """Begin a new test step. Supports nesting via step_path.

        ``inputs`` are the values the step declares for itself (a call's ``params:``): they
        are recorded as the step's ``inputs``.

        ``step_path`` overrides the recorded path (the step stack's names joined by ``/``)
        for a step that nests under a container but is recorded at the top level.

        ``step_index`` is pre-assigned by the pytest plugin during collection so
        sweep variants of the same logical step share one (sequence-relative)
        position. The step's own sweep condition is carried by a vector
        (``begin_outer_vector``), not the step record; the step's ``vector_index``
        is the enclosing iteration, resolved from the active vector at entry.

        When ``step_index`` is omitted (manual nested ``with harness.step(...)``
        usage, legacy paths), it falls back to the auto-incrementing counter.
        """
        # Auto-close any prior step that wasn't explicitly ended.
        # Exception: when the new step is a class method nesting under its
        # class container (top of step_stack matches ``class_name``), the
        # container step stays open while methods execute. Pytest's plugin emits explicit
        # ``end_step`` for the method on test teardown, so the container is
        # the only step that legitimately stays open across multiple
        # ``start_step`` calls.
        current = get_current_step()
        if current is not None:
            nests_under_container = (
                class_name is not None
                and bool(self._step_stack)
                and self._step_stack[-1] == class_name
            )
            if not nests_under_container:
                self.end_step()
        # Reset per-step dedup sets — each step starts with a clean slate.
        self._step_seen_names = set()
        self._step_seen_repeatable = set()

        # Build hierarchy path
        self._step_stack.append(name)
        step_path = step_path or "/".join(self._step_stack)

        step = TestStep(
            name=name,
            description=description,
            step_path=step_path,
            step_type=step_type,
            step_section=step_section,
            step_target=step_target,
            markers=markers,
            retry=step_retry,
        )
        self._outer_step_index[step.id] = self._current_step_index
        self._next_step_index(step_index)
        self.test_run.steps.append(step)
        enclosing = get_current_vector()
        self._step_enclosing.append(enclosing)
        if enclosing is not None:
            step.inputs = dict(coerce_dict(enclosing.inputs))
        self._step_tokens.append(push_current_step(step))
        self._owning_contexts.append(get_current_context())
        # None until (and unless) this step opens its own vector; begin_outer_vector
        # fills it with the ambient (pre-vector) configured-param snapshot.
        self._step_ambient_config.append(None)
        self._step_ambient_config_units.append(None)
        self._step_declared_inputs.append(coerce_dict(inputs))

        self._emit_step_event(
            step, is_start=True, enclosing=enclosing, declared=self._step_declared_inputs[-1]
        )

    def register_step(self, step: TestStep, step_index: int | None = None) -> int:
        """Register an externally-created step. Returns step index.

        Used by TestHarness to register steps it creates, so that
        log_measurement() can find the correct step via contextvars.
        ``step_index`` mirrors :meth:`start_step` — explicit value sets the
        counter; ``None`` auto-increments. Symmetry matters for sweep variants
        that share a sequence-relative index assigned at collection time.
        """
        self.test_run.steps.append(step)
        self._outer_step_index[step.id] = self._current_step_index
        return self._next_step_index(step_index)

    def _next_step_index(self, provided: int | None) -> int:
        """Set or auto-increment ``_current_step_index`` and return the result.

        Single source of truth for the counter so :meth:`start_step` and
        :meth:`register_step` can't drift out of sync. Sequence-relative
        values pre-assigned by the pytest plugin override; ``None`` falls
        back to the running counter for legacy / manual paths.
        """
        self._last_step_index = provided if provided is not None else self._last_step_index + 1
        self._current_step_index = self._last_step_index
        return self._current_step_index

    def _leave_step_index(self, step: TestStep) -> None:
        """Go back to the index of the step around *step*, which has ended."""
        self._current_step_index = self._outer_step_index.pop(step.id, self._current_step_index)

    @property
    def current_step_index(self) -> int:
        """Index of the innermost open step (``-1`` when none is open)."""
        return self._current_step_index

    @property
    def session_id(self) -> UUID:
        """Session ID for event correlation."""
        return self._session_id

    def emit_step_started(self, step: TestStep, step_index: int) -> None:
        """Emit a StepStarted event for an externally-managed step.

        Used by ``TestHarness.step(...)`` when it owns step lifecycle and
        only delegates event emission to the logger.  ``step_index`` is the
        caller's authoritative position; we sync the logger's counter to it
        so subsequent measurements stamp the right index.
        """
        self._current_step_index = step_index
        self._emit_step_event(step, is_start=True)

    def emit_step_ended(self, step: TestStep, step_index: int) -> None:
        """Emit a StepEnded event for an externally-managed step.

        Counterpart to :meth:`emit_step_started`.  Same caller-owns-lifecycle
        contract — ``step_index`` is authoritative.
        """
        self._current_step_index = step_index
        self._emit_step_event(step, is_start=False)
        self._leave_step_index(step)

    def _emit_step_event(
        self,
        step: TestStep,
        *,
        is_start: bool,
        owning_context: Any = None,
        enclosing: TestVector | None = None,
        own_configured: dict[str, Any] | None = None,
        own_configured_units: dict[str, str] | None = None,
        declared: dict[str, Any] | None = None,
    ) -> None:
        """Emit a StepStarted or StepEnded event for ``step``.

        ``declared`` are the inputs the step declares for itself (a call's ``params:``);
        they ride the step's inputs.

        Single helper used by :meth:`start_step` and :meth:`end_step` so the
        payload shape stays in sync.

        ``enclosing`` is the parent loop's active vector this step ran under
        (``None`` when not nested in a loop). Its ``index`` is the step's
        ``vector_index`` — the enclosing iteration, NOT this step's own sweep
        variant — and its params are the inherited condition pre-merged onto
        the step's own inputs (so a step-scope measurement carries the
        enclosing sweep without a chain-walk).

        ``own_configured_units`` is the units twin of ``own_configured`` —
        same ambient-snapshot-or-live-context resolution, just for
        ``configured_units``. This is the class-swept-only-method grain (a
        step with no own vector: it never runs through ``end_outer_vector`` /
        ``_emit_vector_ended``, so without this merge a ``configure(...,
        unit=)`` call made directly in the step body never reached
        ``StepEnded.input_units`` — only the enclosing outer vector's
        (usually empty) units did.
        """
        if self._event_log is None:
            return
        # A step has no own vector_index (canonically NULL, mirroring the
        # at-rest step row). The enclosing sweep condition rides
        # ``vector_outer_index`` ALONE — it is not duplicated onto
        # ``vector_index`` (that overload is what vector_outer_index replaced).
        enc_voi: int | None = enclosing.index if enclosing is not None else None
        enc_inputs = coerce_dict(enclosing.inputs) if enclosing is not None else {}
        enc_units = dict(enclosing.param_units) if enclosing is not None else {}
        enc_sources = dict(enclosing.param_source_methods) if enclosing is not None else {}
        # What a step declares for itself is a call's ``params:``, from the sequence file.
        given_sources = {**enc_sources, **dict.fromkeys(declared or {}, "config")}
        if is_start:
            event: StepStarted | StepEnded = StepStarted(
                session_id=self._session_id,
                run_id=self.test_run.run_id,
                step_name=step.name,
                step_index=self._current_step_index,
                step_path=step.step_path,
                description=step.description,
                vector_index=None,
                vector_outer_index=enc_voi,
                retry=step.retry,
                inputs={**enc_inputs, **(declared or {})},
                input_units=enc_units,
                step_type=step.step_type,
                step_section=step.step_section,
                step_target=step.step_target,
            )
        else:
            ctx = owning_context if owning_context is not None else get_current_context()
            # ``own_configured`` (the ambient pre-vector snapshot) wins when the
            # step opened its own vector, so per-vector configure() does not leak
            # onto the fused step; otherwise fall back to the context's full set.
            own_inputs = (
                own_configured
                if own_configured is not None
                else (coerce_dict(ctx.configured_params) if ctx is not None else {})
            )
            own_units = (
                own_configured_units
                if own_configured_units is not None
                else (coerce_dict(ctx.configured_units) if ctx is not None else {})
            )
            event = StepEnded(
                session_id=self._session_id,
                run_id=self.test_run.run_id,
                step_name=step.name,
                step_index=self._current_step_index,
                step_path=step.step_path,
                outcome=step.outcome.value if step.outcome else None,
                message=step.message,
                vector_index=None,
                vector_outer_index=enc_voi,
                retry=step.retry,
                inputs={**enc_inputs, **(declared or {}), **own_inputs},
                outputs=coerce_dict(ctx._outputs()) if ctx is not None else {},
                input_units={**enc_units, **own_units},
                output_units=coerce_dict(ctx.observed_units) if ctx is not None else {},
                output_pins={},
                input_source_methods=_sources_over(
                    given_sources,
                    own_inputs,
                    coerce_dict(ctx.configured_source_methods) if ctx is not None else {},
                ),
                output_source_methods=(
                    coerce_dict(ctx.observed_source_methods) if ctx is not None else {}
                ),
                step_type=step.step_type,
                step_section=step.step_section,
                step_target=step.step_target,
            )
            self._ended_steps[step.id] = event
        self._event_log.emit(event)

    def log_measurement(self, measurement: Measurement):
        """Add measurement to current step.

        Resolves step/vector from contextvars. If no step exists, one is
        auto-created from the measurement name.
        """
        # Resolve step: contextvar only → auto-create
        step = get_current_step()
        if step is None:
            self.start_step(measurement.name)
            step = get_current_step()
        assert step is not None

        # Enclosing class-outer vectors live in the parent step's vectors list, not this step's.
        active_vector = get_current_vector()
        self.announce_vector(active_vector)
        is_own_vector = active_vector is not None and active_vector in step.vectors

        if not measurement.step_path:
            measurement.step_path = step.step_path

        if is_own_vector:
            assert active_vector is not None
            vector = active_vector
            if measurement not in vector.measurements:
                vector.measurements.append(measurement)
        else:
            vector = None
            if measurement not in step.measurements:
                step.measurements.append(measurement)

        # Outcome is set by every caller before reaching here:
        # ``logger.measure`` stamps via the ``outcome=`` kwarg (default
        # DONE; verify passes PASSED / FAILED / ERRORED). ``harness.measure``
        # stamps via ``check_limit()``. Direct ``log_measurement`` callers
        # (assertion path) set it explicitly. RuntimeError instead of
        # ``assert`` so the contract holds under ``python -O``.
        if measurement.outcome is None:
            raise RuntimeError(
                f"log_measurement requires measurement.outcome to be set "
                f"before this call (got None for {measurement.name!r}). "
                "Stamp via logger.measure(outcome=...), check_limit(), or "
                "set measurement.outcome explicitly before calling."
            )
        # Run outcome is NOT stamped here — finalize() computes it via retry_aware_rollup.
        if vector is not None:
            vector.outcome = escalate_outcome(vector.outcome, measurement.outcome)
        step.outcome = escalate_outcome(step.outcome, measurement.outcome)

        # Emit event if event log is wired. Inputs are resolved from the LIVE
        # context the test code holds at this point — the flattened param chain
        # (outer sweep → inner iteration → in-body configure()) — so the logged
        # record is exactly what the test saw, never a reconstruction from
        # private step/vector snapshots (which silently drop in-loop configure).
        if self._event_log is not None:
            ctx = get_current_context()
            if ctx is not None:
                inputs = {
                    k: v
                    for k, v in coerce_dict(ctx._inputs()).items()
                    if not str(k).startswith("_")
                }
            elif vector is not None:
                inputs = {**step.inputs, **build_input_columns(vector)}
            else:
                inputs = dict(step.inputs)
            # An own-vector measurement takes that vector's index; an ambient /
            # step-scope measurement (no owning vector) is NULL — the invariant
            # that ``vector_index IS NULL`` marks the step/ambient carrier. The
            # enclosing outer condition (if any) rides ``vector_outer_index``
            # below, NOT here — so a pre-loop measure() stamps NULL and never
            # collides with the in-body loop's real vector 0 (which would fold
            # the ambient measurement onto that condition point at rest).
            event_vi = vector.index if vector is not None else None
            event_retry = vector.retry if vector is not None else 0
            # The outer (class-level) vector this step runs inside; from the step's saved enclosing.
            enc = self._step_enclosing[-1] if self._step_enclosing else None
            event_voi: int | None = enc.index if enc is not None else None
            event = MeasurementRecorded(
                session_id=self._session_id,
                run_id=self.test_run.run_id,
                # Step/vector context
                step_name=step.name,
                step_index=self._current_step_index,
                step_path=step.step_path,
                vector_index=event_vi,
                vector_outer_index=event_voi,
                step_retry=step.retry,
                retry=event_retry,
                # Measurement fields
                measurement_name=measurement.name,
                measured_at=measurement.measured_at,
                value=measurement.value,
                unit=measurement.unit,
                outcome=measurement.outcome.value if measurement.outcome else None,
                limit_low=measurement.limit_low,
                limit_high=measurement.limit_high,
                limit_nominal=measurement.limit_nominal,
                limit_comparator=measurement.limit_comparator,
                characteristic=measurement.characteristic,
                spec_ref=measurement.spec_ref,
                uut_pin=measurement.uut_pin,
                fixture_connection=measurement.fixture_connection,
                instrument_role=measurement.instrument_role,
                instrument_channel=measurement.instrument_channel,
                inputs=inputs,
                outputs=build_output_columns(
                    vector,
                    ref_saver=self._make_ref_saver(),
                )
                if vector is not None
                else {},
            )
            self._event_log.emit(event)

    def amend_ended_step(self, step: TestStep, *, clean_only: bool = True) -> None:
        """Record *step*'s end again when a teardown has since changed it.

        A fixture that fails in teardown does so after its test's step has ended. A passed
        or done step is recorded with the outcome the teardown gave it. A step recorded as
        anything else, a failed one among them, keeps that outcome, but a reason the
        teardown added to its message is recorded too, so both reasons are shown (#370).
        With *clean_only* off, its outcome is recorded too: a time limit that ends a
        retry's delay errors the failed step.
        """
        ended = self._ended_steps.get(step.id)
        clean = (Outcome.PASSED.value, Outcome.DONE.value)
        if ended is None or self._event_log is None:
            return
        if ended.outcome in clean or not clean_only:
            if step.outcome is None or (
                step.outcome.value == ended.outcome and step.message == ended.message
            ):
                return
            changes = {"outcome": step.outcome.value, "message": step.message}
        else:
            if step.message == ended.message:
                return
            changes = {"message": step.message}
        amended = ended.model_copy(update={**changes, "id": uuid4(), "received_at": None})
        self._ended_steps[step.id] = amended
        self._event_log.emit(amended)

    def end_step(self):
        """Finalize current step."""
        step = get_current_step()
        if step is not None:
            step.ended_at = _utcnow()
        vector = get_current_vector()
        if vector is not None:
            vector.ended_at = _utcnow()

        owning = self._owning_contexts[-1] if self._owning_contexts else None
        enc = self._step_enclosing[-1] if self._step_enclosing else None
        # If the step opened its own vector, keep only the AMBIENT (pre-vector)
        # configured params on the step — anything configured inside the
        # vector's scope belongs to the vector (see begin/end_outer_vector). A
        # ``None`` snapshot means no own vector was opened → the step's full
        # configured params are step-scope (plain/ambient step).
        ambient = self._step_ambient_config[-1] if self._step_ambient_config else None
        ambient_units = (
            self._step_ambient_config_units[-1] if self._step_ambient_config_units else None
        )
        if step is not None:
            ctx = owning if owning is not None else get_current_context()
            if ctx is not None:
                own_inputs = ambient if ambient is not None else coerce_dict(ctx.configured_params)
                step.inputs = {**step.inputs, **own_inputs}
                step.outputs = coerce_dict(ctx._outputs())
        if step is not None:
            self._emit_step_event(
                step,
                is_start=False,
                owning_context=owning,
                enclosing=enc,
                own_configured=ambient,
                own_configured_units=ambient_units,
                declared=self._step_declared_inputs[-1] if self._step_declared_inputs else None,
            )
            self._leave_step_index(step)

        # Pop step from hierarchy stack
        if self._step_stack:
            self._step_stack.pop()

        # Pop the latest token off each stack so the parent step / vector
        # snaps back into ``get_current_step()`` / ``get_current_vector()``.
        # Both lists may be empty under recovery paths (auto-close called
        # multiple times) — guard accordingly.
        if self._step_tokens:
            reset_current_step(self._step_tokens.pop())
        if self._vector_tokens:
            reset_current_vector(self._vector_tokens.pop())
        if self._owning_contexts:
            self._owning_contexts.pop()
        if self._step_enclosing:
            self._step_enclosing.pop()
        if self._step_ambient_config:
            self._step_ambient_config.pop()
        if self._step_ambient_config_units:
            self._step_ambient_config_units.pop()
        if self._step_declared_inputs:
            self._step_declared_inputs.pop()

    def record_skipped_vector(
        self,
        index: int,
        params: dict[str, Any],
        reason: str,
        *,
        count: int,
        sources: Mapping[str, str] | None = None,
    ) -> None:
        """Record a vector of a ``vectors`` loop that a mark left out: ended, never started.

        *index* is its place in the whole sweep of *count* vectors.
        """
        step = get_current_step()
        if self._event_log is None or step is None:
            return
        enc = self._step_enclosing[-1] if self._step_enclosing else None
        self._event_log.emit(
            VectorEnded(
                session_id=self._session_id,
                run_id=self.test_run.run_id,
                step_name=step.name,
                step_index=self._current_step_index,
                step_path=step.step_path,
                vector_index=self.first_vector_index("loop", count) + index,
                vector_outer_index=enc.index if enc is not None else None,
                step_retry=step.retry,
                outcome=Outcome.SKIPPED.value,
                message=reason,
                inputs=coerce_dict({**step.inputs, **params}),
                input_source_methods=dict(sources or {}),
                step_target=step.step_target,
            )
        )

    def begin_outer_vector(self, vector: TestVector) -> None:
        """Push a sweep-source vector (Mode-1 parametrize or class-outer) and emit VectorStarted.

        Uses a separate token stack so end_step() for a nested method step does not
        accidentally pop a class-outer vector that must span multiple method runs.
        """
        step = get_current_step()
        if step is not None and vector not in step.vectors:
            step.vectors.append(vector)
        # Snapshot the ambient (pre-vector) configured params for this step:
        # end_step keeps only what was configured BEFORE this vector opened;
        # everything configured inside the vector's scope rides the vector. In
        # Mode-1 (@parametrize) the vector wraps the whole body, so this is {}
        # and the fused step row carries no per-variant configure().
        if self._step_ambient_config or self._step_ambient_config_units:
            open_ctx = get_current_context()
            if self._step_ambient_config:
                self._step_ambient_config[-1] = (
                    coerce_dict(open_ctx.configured_params) if open_ctx is not None else {}
                )
            if self._step_ambient_config_units:
                self._step_ambient_config_units[-1] = (
                    coerce_dict(open_ctx.configured_units) if open_ctx is not None else {}
                )
        self._outer_vector_tokens.append(push_current_vector(vector))
        if step is not None and step._loop_item is not None:
            self._unannounced_vector = vector
            return
        self._emit_outer_vector_started(vector)

    def announce_vector(self, vector: TestVector | None) -> None:
        """Make *vector* one of the step's vectors, if it is a looping item's own and not one
        yet. Called before anything is recorded in it."""
        if vector is None or vector is not self._unannounced_vector:
            return
        self._unannounced_vector = None
        vector.index = self.first_vector_index("item", 1)
        self._emit_outer_vector_started(vector)

    def _emit_outer_vector_started(self, vector: TestVector) -> None:
        if self._event_log is None:
            return
        step = get_current_step()
        step_path = getattr(step, "step_path", "") if step else ""
        # This vector's enclosing outer is the step's enclosing vector — the
        # SAME source ``log_measurement`` reads for a measurement's
        # ``vector_outer_index`` (``_step_enclosing[-1]``). A top-level sweep
        # (class-outer, leaf @parametrize) has no enclosing → None; a method's
        # own inner sweep running under a swept class inherits the class-outer's
        # index. Reading the one source guarantees the vector row and the
        # measurements taken inside it agree on (step_path, outer, index), so a
        # measurement never falls off its own vector onto the step row.
        enc = self._step_enclosing[-1] if self._step_enclosing else None
        enc_outer = enc.index if enc is not None else None
        step_target = getattr(step, "step_target", None) if step else None
        occurrence = self.next_vector_occurrence(step_path, step_target, enc_outer, vector.index)
        vector.retry = occurrence
        self._event_log.emit(
            VectorStarted(
                session_id=self._session_id,
                run_id=self.test_run.run_id,
                step_name=getattr(step, "name", "") if step else "",
                step_index=self._current_step_index,
                step_path=step_path,
                vector_index=vector.index,
                vector_outer_index=enc_outer,
                retry=occurrence,
                step_retry=getattr(step, "retry", 0) if step else 0,
                inputs=coerce_dict(vector.inputs),
                input_units=dict(vector.param_units),
                step_target=getattr(step, "step_target", None) if step else None,
            )
        )

    def announce_configured_over(self, names: Iterable[str]) -> None:
        """Before a loop: save the item's own vector when the test has configured over one
        of its names, such as a fixture's param.

        The loop's vectors then hold the configured value, and only the item's vector holds
        the value from before the test ran, which the STDF test number counts.
        """
        vector = self._unannounced_vector
        if vector is not None and not vector.inputs.keys().isdisjoint(names):
            self.announce_vector(vector)

    def end_outer_vector(self, vector: TestVector) -> None:
        """Emit VectorEnded for ``vector`` and pop its token from the active context."""
        step = get_current_step()
        if vector is self._unannounced_vector:
            if step is not None and len(step.vectors) > 1:
                # The loop's vectors are the step's: nothing was recorded outside them.
                self._unannounced_vector = None
                step.vectors.remove(vector)
                if self._outer_vector_tokens:
                    reset_current_vector(self._outer_vector_tokens.pop())
                return
            # No loop ran (a skip, a failed setup): the item's conditions are its vector.
            self.announce_vector(vector)
        # Sync only when None: Mode-1 vectors already have outcome from log_measurement.
        if step is not None and vector in step.vectors and vector.outcome is None:
            vector.outcome = step.outcome
        if step is not None and vector in step.vectors and vector.message is None:
            vector.message = step.message
        if self._event_log is not None:
            # Mirror begin_outer_vector's enclosing-outer source so Started and
            # Ended carry the same (step_path, outer, index) key.
            enc = self._step_enclosing[-1] if self._step_enclosing else None
            enc_outer = enc.index if enc is not None else None
            # Grab the vector's final input state: the seeded sweep params plus
            # anything configure()'d inside the vector's scope (the live context
            # configured params). This is the "grab the last context state for
            # the vector at VectorEnded" layering — so a swept-body configure()
            # lands on the vector, not the fused step. Mirrors Mode-2's
            # Context._emit_vector_ended, which already reads the live context.
            end_ctx = get_current_context()
            end_configured = coerce_dict(end_ctx.configured_params) if end_ctx is not None else {}
            # Units mirror the values merge directly above: the vector's own
            # units (seeded units, if any) plus whatever the live context
            # picked up via ``configure(..., unit=)`` / ``observe(..., unit=)``
            # inside the vector's scope — same "grab the last context state
            # at VectorEnded" layering, just for units instead of values.
            end_configured_units = (
                coerce_dict(end_ctx.configured_units) if end_ctx is not None else {}
            )
            end_observed_units = coerce_dict(end_ctx.observed_units) if end_ctx is not None else {}
            end_configured_sources = (
                coerce_dict(end_ctx.configured_source_methods) if end_ctx is not None else {}
            )
            end_observed_sources = (
                coerce_dict(end_ctx.observed_source_methods) if end_ctx is not None else {}
            )
            self._event_log.emit(
                VectorEnded(
                    session_id=self._session_id,
                    run_id=self.test_run.run_id,
                    step_name=getattr(step, "name", "") if step else "",
                    step_index=self._current_step_index,
                    step_path=getattr(step, "step_path", "") if step else "",
                    vector_index=vector.index,
                    vector_outer_index=enc_outer,
                    retry=vector.retry,
                    step_retry=getattr(step, "retry", 0) if step else 0,
                    outcome=vector.outcome.value if vector.outcome is not None else None,
                    message=vector.message,
                    inputs={**coerce_dict(vector.inputs), **end_configured},
                    outputs=coerce_dict(vector.outputs),
                    input_units={**dict(vector.param_units), **end_configured_units},
                    output_units={**dict(vector.observation_units), **end_observed_units},
                    output_pins=dict(vector.observation_pins),
                    input_source_methods=_sources_over(
                        vector.param_source_methods, end_configured, end_configured_sources
                    ),
                    output_source_methods={
                        **dict(vector.observation_source_methods),
                        **end_observed_sources,
                    },
                    step_target=getattr(step, "step_target", None) if step else None,
                )
            )
        if self._outer_vector_tokens:
            reset_current_vector(self._outer_vector_tokens.pop())

    def measure(
        self,
        name: str,
        value: float | int | None,
        *,
        limit: Limit | dict[str, Any] | None = None,
        outcome: Outcome = Outcome.DONE,
        allow_repeat: bool = False,
        unit: str | None = None,
        refused: ConfigError | None = None,
    ) -> Measurement:
        """Record one measurement row.

        The row saves one characteristic: the limit's, else the one the call names, else the
        one the measurement is named after, else the one the loop or the test's marker names.

        Default ``outcome=Outcome.DONE`` — recorder semantic ("ran, no
        judgment"). :func:`testerkit.execution.verify.verify` resolves
        the limit upfront, computes the post-judgment outcome, and
        passes it via ``outcome=`` so the cascade and event fire ONCE
        with the final value (PASSED / FAILED / ERRORED).

        **Limit resolution chain** — fields copied onto the row so
        analysis sees what limit was active, even when nobody evaluated:

        1. ``limit=Limit(...)`` passed by the caller.
        2. :func:`get_active_limits` — sequence + marker + profile merge.
        3. :func:`get_active_part_context` — part characteristic by name.
        4. None — row records no limit fields.

        **Auto-traceability** — ``uut_pin`` / ``instrument_*`` /
        ``fixture_connection`` / ``characteristic`` / ``spec_ref`` are pulled
        from the active :class:`PartContext` by measurement name when
        available. Callers never pass these.

        **Duplicate-name dedup**: two writes with the same name in one
        step raise :class:`DuplicateMeasurementError` unless both opt in
        via ``allow_repeat=True``.

        **A limit that cannot be resolved** (a condition with no value, no band that
        holds) does not lose the reading: the row is recorded ``ERRORED``, then the
        error is raised. A caller that already has that error passes it as ``refused``.

        Returns:
            The persisted :class:`Measurement` with the requested
            ``outcome`` (default DONE).

        Raises:
            ConfigError: the limit cannot be resolved; the row is recorded first.
        """
        __tracebackhide__ = True
        refuse_in_fixture(name)
        # Accept dict literals at the call site (shared with ``verify``).
        limit_obj = coerce_limit(limit)
        if unit is None and limit_obj is not None:
            unit = limit_obj.unit or None
        resolved_limit = None
        if refused is None:
            try:
                resolved_limit = _resolve_measurement_limit(
                    name,
                    inline_any=False,
                    low=None,
                    high=None,
                    nominal=None,
                    comparator=None,
                    limit=limit_obj,
                    unit=None,
                )
                if resolved_limit is not None:
                    check_one_unit(name, unit, value, resolved_limit)
                    resolved_limit = limit_in_unit(resolved_limit, unit)
            except ConfigError as exc:
                resolved_limit, refused = None, exc
        characteristic, refused = _characteristic_to_save(
            name,
            None if resolved_limit is None else resolved_limit.characteristic,
            get_active_part_context(),
            refused,
        )
        if refused is not None:
            resolved_limit, outcome = None, Outcome.ERRORED

        # Ensure a step exists *before* the dedup check — otherwise the
        # check runs against stale state and ``start_step`` (auto-called
        # from ``log_measurement``) would then reset ``_step_seen_names``,
        # silently swallowing a real duplicate. Pytest always opens a step
        # around the test body; this guard is for non-pytest callers.
        if get_current_step() is None:
            self.start_step(name)

        # Dedup check against per-step seen_names
        self._guard_duplicate(name, allow_repeat)
        note_measured(name)

        # Extract limit fields for the Measurement row
        limit_low: float | None = None
        limit_high: float | None = None
        nom: float | None = None
        cmp_str: str | None = None
        meas_unit: str | None = None
        meas_spec_ref: str | None = None

        if resolved_limit is not None:
            limit_low = resolved_limit.low
            limit_high = resolved_limit.high
            nom = numeric_nominal(resolved_limit)
            meas_unit = resolved_limit.unit
            if limit is None:  # an explicit limit's characteristic only labels the row
                _refuse_another_pin(name, resolved_limit.characteristic)
            meas_spec_ref = resolved_limit.spec_ref
            cmp_str = _stringify_comparator(resolved_limit.comparator)

        # Inline unit= wins over the resolved limit's unit (symmetric with
        # configure/observe: inline primary, config supplies the default).
        if unit is not None:
            meas_unit = unit

        # Auto-fill traceability from the active PartContext. A caller
        # (PartContext.check / legacy harness) may have pre-populated a
        # Measurement; here we only set fields from the spec when they
        # would otherwise be blank.
        trace = _auto_traceability(name)

        measurement = Measurement(
            name=name,
            value=float(value) if value is not None else None,
            unit=meas_unit,
            limit_low=limit_low,
            limit_high=limit_high,
            limit_nominal=nom,
            limit_comparator=cmp_str,
            characteristic=characteristic,
            spec_ref=meas_spec_ref or trace.get("spec_ref"),
            uut_pin=trace.get("uut_pin"),
            instrument_role=trace.get("instrument_role"),
            instrument_channel=trace.get("instrument_channel"),
            outcome=outcome,
            fixture_connection=trace.get("fixture_connection"),
        )

        # Cascade + emit fire ONCE with the final outcome the caller
        # passed. ``verify`` resolves limit + computes outcome upfront
        # and passes PASSED / FAILED here; ``logger.measure`` callers
        # use the DONE default.
        self.log_measurement(measurement)
        if refused is not None:
            raise refused
        return measurement

    def _guard_duplicate(self, name: str, allow_repeat: bool) -> None:
        """Raise :class:`DuplicateMeasurementError` on same-name double-write.

        Each step tracks
        ``(name, active_connection, vector_index, vector_retry)``
        tuples that have been written. A second write with the same
        tuple is an error unless both calls opt in via
        ``allow_repeat=True``.

        The four components scope the dedup so the common patterns
        all work without ``allow_repeat``:

        * **Connection.** Multi-pin characteristics iterate
          ``ctx.connections`` and emit the same measurement name once
          per pin — each iteration has a different ``connection``, so
          the keys are distinct.
        * **Vector index.** In-test iteration via the ``vectors``
          fixture (``for v in vectors: verify(...)``) pushes a new
          ``TestVector`` per row with a distinct ``index``. The same
          name on different vector rows is not a duplicate. Native
          ``@pytest.mark.parametrize`` doesn't need this — each item
          opens its own step — but the ``vectors`` fixture runs
          inside one step and would otherwise trip on the second
          iteration.
        * **Vector retry.** :class:`~testerkit.execution.harness.TestHarness`
          retries (``testerkit_retry`` markers running through the
          harness path) re-run the same vector with the same index
          but an incremented ``retry``. The retry re-emits the same
          measurement name; including ``retry`` in the key keeps
          each retry distinct. (Pytest-side retries via
          pytest-rerunfailures open a fresh step per attempt and
          don't need this dimension.)

        Typical causes when this fires:

        - Two independent ``logger.measure`` calls accidentally
          sharing a name within the same vector; rename one.
        - An inner-loop streaming pattern that forgot
          ``allow_repeat=True``.
        - ``logger.measure(name)`` followed by ``verify(name)`` for
          the same measurement — verify already records, so the
          first call is redundant.
        """
        conn = get_active_connection()
        vector = get_current_vector()
        key = (
            name,
            conn.name if conn is not None else None,
            vector.index if vector is not None else None,
            vector.retry if vector is not None else None,
        )
        if key in self._step_seen_names:
            first_was_repeatable = key in self._step_seen_repeatable
            if not (allow_repeat and first_was_repeatable):
                step = get_current_step()
                step_label = step.name if step else "<no-step>"
                raise DuplicateMeasurementError(
                    f"Measurement {name!r} already recorded in step {step_label!r}. "
                    "A name is recorded once per vector: loop over the `vectors` fixture to "
                    "record it at each condition, give each reading its own name, or use "
                    "`stream` for many samples of one signal."
                )
        else:
            self._step_seen_names.add(key)
            if allow_repeat:
                self._step_seen_repeatable.add(key)

    def _end_as_aborted(self) -> None:
        """Record the run as ``ABORTED`` after :meth:`finalize` itself failed."""
        self.test_run.outcome = Outcome.ABORTED
        if self._event_log is not None:
            with contextlib.suppress(Exception):
                self._event_log.emit(
                    RunEnded(
                        session_id=self._session_id,
                        run_id=self.test_run.run_id,
                        outcome=Outcome.ABORTED.value,
                        message="the run could not be finalized",
                    )
                )

    def finalize(self) -> TestRun:
        """Complete test run and return result.

        Computes the final run outcome with retry awareness via
        :func:`retry_aware_rollup`: steps that share a ``step_target``
        (``testerkit_retry`` / ``pytest-rerunfailures`` reruns) collapse
        to their final attempt before the severity ladder fires. The
        :attr:`_external_run_outcome` accumulator (setup-phase
        failures, keyboard interrupts — outcomes with no step to
        attach to) is folded in last.

        Emits RunEnded event. Does NOT close the event log — caller is
        responsible for emitting SessionEnded and closing the log.

        Idempotent: a second call returns the already-finalized run without
        re-emitting RunEnded.
        """
        if self._finalized:
            return self.test_run
        self._finalized = True

        try:
            # Close any unclosed step before finalizing
            if get_current_step() is not None:
                self.end_step()

            self.test_run.ended_at = _utcnow()

            from testerkit.data.models import retry_aware_rollup

            step_outcome = retry_aware_rollup(self.test_run.steps)
            self.test_run.outcome = escalate_outcome(step_outcome, self._external_run_outcome)
            self.test_run.message = self.run_message
            self.test_run.inputs = coerce_dict(self._run_inputs)
            self.test_run.outputs = coerce_dict(self._run_outputs)

            if self._event_log is not None:
                self._event_log.emit(
                    RunEnded(
                        session_id=self._session_id,
                        run_id=self.test_run.run_id,
                        outcome=self.test_run.outcome.value if self.test_run.outcome else None,
                        message=self.run_message,
                        inputs=coerce_dict(self._run_inputs),
                        outputs=coerce_dict(self._run_outputs),
                        input_units=dict(self._run_input_units),
                        output_units=dict(self._run_output_units),
                        output_pins=dict(self._run_output_pins),
                        input_source_methods=dict(self._run_input_source_methods),
                        output_source_methods=dict(self._run_output_source_methods),
                    )
                )
        except BaseException:
            # Finalizing failed or was interrupted: the run ends, and never as better than aborted.
            self._end_as_aborted()
            raise

        return self.test_run
