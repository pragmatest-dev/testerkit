"""Pure in-memory event projection — no I/O, no parquet dependencies.

:class:`EventAccumulator` is the single canonical state machine that
projects the testerkit event stream into row-shaped state. Both the test
runner's :class:`~testerkit.data.backends.parquet.ParquetSubscriber` (I/O
destination: disk) and the runs daemon's live overlay (I/O destination:
in-memory UNION view) use this class so their projections never drift.

Lives in its own module so the daemon can import it without pulling in
the full parquet/subscribers/exporters stack.
"""

from __future__ import annotations

import copy
from collections.abc import Iterable
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, JsonValue

from testerkit.data.backends._row_helpers import (
    INSTRUMENT_STRUCT_FIELDS,
    RunParquetRow,
    _append_not_started,
    _to_datetime,
    planned_vector_placeholders,
    run_context_from_run_started,
    step_entry_dict,
    vector_entry_dict,
)
from testerkit.data.events import (
    InstrumentConnected,
    InstrumentReserved,
    MeasurementRecorded,
    OutputRecorded,
    RunEnded,
    RunStarted,
    StepEnded,
    StepsDiscovered,
    StepStarted,
    VectorEnded,
    VectorStarted,
)
from testerkit.data.models import Outcome, escalate_outcome
from testerkit.data.step_names import target_file


def _safe_str(value: Any) -> str | None:
    """Return ``str(value)`` or ``None`` if *value* is falsy."""
    return str(value) if value else None


def _pack_io_maps(
    inputs: dict[str, Any], outputs: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """The live rows' two maps of name to value, copied from the accumulator's own.

    The dict is the role, so no prefix is needed to tell them apart. The values are typed
    when the rows are written (``_runs_duckdb_daemon.insert_live_rows``).
    """
    return dict(inputs), dict(outputs)


def worst_outcome(raws: Iterable[str], fallback: str | None) -> str | None:
    """The worst of the recorded outcomes *raws* on the severity ladder; *fallback* if none."""
    worst: Outcome | None = None
    unknown: str | None = None
    for raw in raws:
        try:
            worst = escalate_outcome(worst, Outcome(raw))
        except ValueError:
            # Not an Outcome value (e.g. a runner's ``xfail``): passed through as
            # written, ranked just below FAILED.
            unknown = raw
    if worst is not None and (unknown is None or worst.severity >= Outcome.FAILED.severity):
        return worst.value
    return unknown if unknown is not None else fallback


# A step within one run: its ``step_path``, and its ``step_target`` where the plan has tests of
# several files under that path ("" everywhere else, so one test keeps one key).
Node = tuple[str, str]


def _step_key(node: Node, event: Any) -> tuple[Node, int, int | None]:
    """Stable accumulator key for a StepStarted / StepEnded event.

    ``node`` is the step (:meth:`EventAccumulator.node_of`). ``step_retry`` (the outer item
    attempt) makes each rerun its own execution row instead of
    overwriting the prior attempt (the de-fuse). ``vector_outer_index`` is
    the ENCLOSING class-level iteration this step ran under — NULL at top
    level, 0..N for methods nested under a swept class.
    """
    return (node, event.step_retry or 0, event.vector_outer_index)


def _vector_key(node: Node, event: Any) -> tuple[Node, int | None, int, int]:
    """Stable accumulator key for a VectorStarted / VectorEnded event.

    Keyed on ``(node, vector_outer_index, vector_index, vector_retry)`` — the
    outer index distinguishes class-level sweep iterations; the inner index
    distinguishes in-body loop iterations; vector_retry counts re-executions of
    the same (outer, inner) point.
    """
    return (
        node,
        getattr(event, "vector_outer_index", None),
        event.vector_index,
        event.vector_retry or 0,
    )


def _end_overrides_start(start: Any, end: Any, attr: str) -> dict[str, Any]:
    """Resolve an inputs-side IO entry: End overrides Start, Start is the in-flight fallback.

    A finished block (End event present) carries the post-``configure()`` snapshot
    and wins; while in-flight (no End yet) the overlay reads Start.
    """
    if end is not None and getattr(end, attr, None):
        return dict(getattr(end, attr))
    if start is not None and getattr(start, attr, None):
        return dict(getattr(start, attr))
    return {}


def _measurement_event_struct(event: Any) -> dict[str, Any]:
    """Encode a MeasurementRecorded event into the nested measurement struct.

    Field order/names match ``_row_helpers.build_measurement_struct`` (and
    ``schemas._MEASUREMENT_STRUCT``) so the streaming write and the offline
    write produce identical nested structs.
    """
    return {
        "name": event.measurement_name,
        "value": event.value,
        "unit": event.unit,
        "outcome": event.outcome,
        "measured_at": event.measured_at,
        "limit_low": event.limit_low,
        "limit_high": event.limit_high,
        "limit_nominal": event.limit_nominal,
        "limit_comparator": event.limit_comparator,
        "characteristic": event.characteristic,
        "spec_ref": event.spec_ref,
        "uut_pin": event.uut_pin,
        "fixture_connection": event.fixture_connection,
        "instrument_role": event.instrument_role,
        "instrument_channel": event.instrument_channel,
    }


# InstrumentConnected fields folded "latest non-empty wins" into the run's
# ``instruments`` entry (``mocked`` / ``connected`` take the latest value).
# Derived from the entry's struct fields and the event's fields, so a field
# added to both is carried without editing a list.
_INSTRUMENT_EVENT_TEXT_FIELDS: tuple[str, ...] = tuple(
    f
    for f in INSTRUMENT_STRUCT_FIELDS
    if f in InstrumentConnected.model_fields and f not in {"instrument_role", "mocked", "connected"}
)


def _empty_instrument_entry(role: str) -> dict[str, Any]:
    """An ``instruments`` entry with only its role set."""
    entry: dict[str, Any] = dict.fromkeys(INSTRUMENT_STRUCT_FIELDS)
    entry["role"] = role
    entry["mocked"] = False
    entry["connected"] = False
    return entry


def fold_instrument_events(events: Iterable[InstrumentConnected]) -> list[dict[str, Any]]:
    """One ``instruments`` entry per role, folded from InstrumentConnected events.

    Each text field takes its latest non-empty value; ``connected`` takes the latest
    event's value, and so does ``mocked``, except that a role once connected as a mock stays
    one: readings of the run may have come from it.
    """
    by_role: dict[str, dict[str, Any]] = {}
    used_as_mock: set[str] = set()
    for inst in events:
        entry = by_role.setdefault(
            inst.instrument_role, _empty_instrument_entry(inst.instrument_role)
        )
        for field in _INSTRUMENT_EVENT_TEXT_FIELDS:
            value = getattr(inst, field)
            if value is not None and value != "":
                entry[field] = value
        if inst.mocked and inst.connected:
            used_as_mock.add(inst.instrument_role)
        entry["mocked"] = inst.mocked or inst.instrument_role in used_as_mock
        entry["connected"] = inst.connected
    return list(by_role.values())


class RunOutputs(BaseModel):
    """The run record's outputs with their per-name unit, pin and capture method."""

    values: dict[str, Any] = Field(default_factory=dict)
    units: dict[str, str] = Field(default_factory=dict)
    pins: dict[str, str] = Field(default_factory=dict)
    source_methods: dict[str, str] = Field(default_factory=dict)


class _Recorded(BaseModel):
    """What the events of a vector or step that has not ended carry so far."""

    inputs: dict[str, Any] = Field(default_factory=dict)
    outputs: dict[str, Any] = Field(default_factory=dict)
    output_units: dict[str, str] = Field(default_factory=dict)
    output_pins: dict[str, str] = Field(default_factory=dict)
    output_source_methods: dict[str, str] = Field(default_factory=dict)


class EventAccumulator:
    """Pure projection of run events into row state — no I/O.

    The single canonical projection function from the testerkit event
    stream into the parquet row shape. One per in-flight run.

    Accumulates ``RunStarted`` / ``InstrumentConnected`` /
    ``StepsDiscovered`` / ``StepStarted`` / ``MeasurementRecorded`` /
    ``StepEnded`` events into in-memory state. ``RunEnded`` is
    handled by subclasses (it's the trigger for the parquet
    write) — the base class doesn't act on it.

    Snapshot methods (``snapshot_run_row``, ``snapshot_step_rows``,
    ``snapshot_measurement_rows``) materialize the current state
    as the same dict shape ``ParquetSubscriber`` writes to disk,
    but without writing anything. Used by the runs daemon to
    surface in-flight runs in queries via an in-memory overlay.

    The "one applier, multiple destinations" pattern from
    event-sourcing / materialized-view design (Prometheus head
    block, Materialize, RisingWave, CQRS read models): both the
    test runner's parquet writer (``ParquetSubscriber``) and the
    runs daemon's live overlay use this same projection so the
    finalized parquet and the in-flight overlay can never drift.

    Snapshot return conventions:

    * ``snapshot_run_row()`` returns ``None`` when no ``RunStarted``
      has been seen (there is no run to project). This is intentionally
      ``Optional[dict]`` — a singular row either exists or it doesn't.
    * ``snapshot_step_rows()`` and ``snapshot_measurement_rows()``
      return ``[]`` for the same condition (plural methods follow
      the empty-sequence convention rather than returning ``None``).
    """

    def __init__(self) -> None:
        self._run_started: Any = None  # RunStarted event (run context)
        self._instruments: list[Any] = []  # InstrumentConnected events
        self._reservations: list[Any] = []  # InstrumentReserved events
        # Roles reserved per step key; the open step per (step_index, step_retry); roles
        # reserved before their step opened (a run reserves, then starts the step).
        self._reserved_by_step: dict[tuple[Node, int, int | None], set[str]] = {}
        self._open_steps: dict[tuple[int, int], tuple[Node, int, int | None]] = {}
        # Step paths that tests of several files share (from the plan), and the target of the
        # step at each (step_path, step_index) of those, for events that carry none.
        self._shared_paths: set[str] = set()
        self._target_at: dict[tuple[str, int], str] = {}
        self._pending_reservations: dict[tuple[int, int], set[str]] = {}
        self._measurement_events: list[Any] = []  # MeasurementRecorded events
        # ``observe()`` events accumulate here so a vector's outputs
        # can ride on its step/vector record's outputs IO list.
        self._observation_events: list[Any] = []
        self._run_observations: list[Any] = []  # ``level="run"`` outputs
        # Step events keyed by (node, step_retry, vector_outer_index) so
        # each sweep variant — each class-container iteration — AND each rerun
        # (step_retry) gets its own entry. ``step_index`` is unique per
        # logical-step within its parent bucket but COLLIDES across parents
        # (a class container at root step_index=0 and its first method at
        # class-bucket step_index=0 would clobber each other under a
        # (step_index, vector_outer_index) key). step_path is unique end-to-end
        # per step; step_retry de-fuses reruns (no overwrite).
        self._step_starts: dict[tuple[Node, int, int | None], Any] = {}
        self._step_ends: dict[tuple[Node, int, int | None], Any] = {}
        # A swept leaf step (``@parametrize`` / marker sweep) is called once per
        # sweep point under the SAME key, so the caches above keep only the last
        # call's events. The step's span must cover every call: earliest start,
        # latest end, per key (testerkit#83).
        self._step_span_start: dict[tuple[Node, int, int | None], Any] = {}
        self._step_span_end: dict[tuple[Node, int, int | None], Any] = {}
        # Every call's verdict per key, so the fused step's outcome is the worst
        # across all calls (the severity ladder), not the last call's. Each with its message.
        self._step_call_outcomes: dict[
            tuple[Node, int, int | None], list[tuple[str, str | None]]
        ] = {}
        # In-body loop vectors (Mode 2) keyed by (node, vector_outer_index,
        # vector_index, retry). Present ONLY when VectorStarted/VectorEnded were
        # emitted; their presence is the Mode-2 signal that produces ``vector`` rows.
        self._vector_starts: dict[tuple[Node, int | None, int, int], Any] = {}
        self._vector_ends: dict[tuple[Node, int | None, int, int], Any] = {}
        self._run_ended: Any = None  # RunEnded event (None for in-flight)
        self._collected_items: list[dict[str, JsonValue]] = []
        # Placeholder vector entries a partition sub-accumulator is handed by its parent
        # (the live projection builds them once from the whole run's plan); a whole-run
        # accumulator derives its own from ``_collected_items`` instead.
        self._injected_vector_entries: list[dict[str, Any]] = []
        # (step_path, step_target) → markers, populated when StepsDiscovered
        # arrives so ``_build_row`` can stamp step_markers on every measurement
        # row without rebuilding the lookup per measurement. step_path is part of
        # the key because two steps can run the same test (one step_target).
        self._markers_by_step: dict[tuple[str, str], str | None] = {}

    def node_of(self, event: Any) -> Node:
        """The step ``event`` belongs to. See :data:`Node`."""
        path = event.step_path or event.step_name or ""
        if path not in self._shared_paths:
            return (path, "")
        target = getattr(event, "step_target", None)
        return (path, target or self._target_at.get((path, event.step_index), ""))

    def _learn_node(self, event: Any) -> Node:
        """:meth:`node_of` for an event that names its own target, remembered by position for
        the events that do not."""
        node = self.node_of(event)
        if node[1]:
            self._target_at[(node[0], event.step_index)] = node[1]
        return node

    def _plan_node(self, step_path: str, step_target: str) -> Node:
        return (step_path, step_target if step_path in self._shared_paths else "")

    @property
    def run_ended_at(self) -> datetime | None:
        """When the run ended (``RunEnded.occurred_at``), or ``None`` while open."""
        return self._run_ended.occurred_at if self._run_ended else None

    @property
    def run_outcome(self) -> str | None:
        """The ``RunEnded`` outcome, or ``None`` while open (or if it carried none)."""
        return self._run_ended.outcome if self._run_ended else None

    def run_outputs(self) -> RunOutputs:
        """The run record's outputs: its ``level="run"`` outputs, then ``RunEnded``'s own
        (which win on a name both state)."""
        out = RunOutputs()
        for ev in self._run_observations:
            if ev.name.startswith("_"):
                continue
            out.values.setdefault(ev.name, ev.value)
            if ev.unit:
                out.units.setdefault(ev.name, ev.unit)
            if ev.uut_pin is not None:
                out.pins.setdefault(ev.name, ev.uut_pin)
            if ev.source_method is not None:
                out.source_methods.setdefault(ev.name, ev.source_method)
        ended = self._run_ended
        if ended is not None:
            out.values.update(ended.outputs)
            out.units.update(ended.output_units)
            out.pins.update(ended.output_pins)
            out.source_methods.update(ended.output_source_methods)
        return out

    @property
    def run_message(self) -> str | None:
        """The ``RunEnded`` message (why the run ended abnormally), or ``None``."""
        return self._run_ended.message if self._run_ended else None

    def on_event(self, event: Any) -> None:
        """Accumulate one event into in-memory state. No I/O."""
        if isinstance(event, RunStarted):
            self._run_started = event
        elif isinstance(event, InstrumentConnected):
            self._instruments.append(event)
        elif isinstance(event, InstrumentReserved):
            self._reservations.append(event)
            if event.step_index is not None:
                # A reservation belongs to the step open under that (step_index, step_retry),
                # else to the one that opens next: two steps can share both numbers.
                slot = (event.step_index, event.step_retry or 0)
                open_key = self._open_steps.get(slot)
                if open_key is not None:
                    self._reserved_by_step.setdefault(open_key, set()).add(event.instrument_role)
                else:
                    self._pending_reservations.setdefault(slot, set()).add(event.instrument_role)
        elif isinstance(event, StepsDiscovered):
            self._collected_items = event.items
            markers: dict[tuple[str, str], str | None] = {}
            for ci in event.items:
                target = ci.get("step_target")
                if isinstance(target, str) and target:
                    m = ci.get("markers")
                    path = str(ci.get("step_path") or "")
                    markers[(path, target)] = m if isinstance(m, str) or m is None else str(m)
            self._markers_by_step = markers
            # Tests of one name in different files. (The vectors of one test share a file.)
            files = {(path, target_file(target)) for path, target in markers}
            paths = [path for path, _ in files]
            self._shared_paths = {path for path in paths if paths.count(path) > 1}
        elif isinstance(event, StepStarted):
            key = _step_key(self._learn_node(event), event)
            self._step_starts[key] = event
            slot = (event.step_index, key[1])
            self._open_steps[slot] = key
            pending = self._pending_reservations.pop(slot, None)
            if pending:
                self._reserved_by_step.setdefault(key, set()).update(pending)
            prev = self._step_span_start.get(key)
            if prev is None or event.occurred_at < prev:
                self._step_span_start[key] = event.occurred_at
        elif isinstance(event, VectorStarted):
            self._vector_starts[_vector_key(self._learn_node(event), event)] = event
        elif isinstance(event, VectorEnded):
            self._vector_ends[_vector_key(self._learn_node(event), event)] = event
        elif isinstance(event, MeasurementRecorded):
            self._measurement_events.append(event)
        elif isinstance(event, OutputRecorded):
            # A ``level="run"`` output belongs to the run record, not the step it was
            # emitted from.
            (self._run_observations if event.level == "run" else self._observation_events).append(
                event
            )
        elif isinstance(event, StepEnded):
            key = _step_key(self.node_of(event), event)
            self._step_ends[key] = event
            slot = (event.step_index, key[1])
            if self._open_steps.get(slot) == key:
                del self._open_steps[slot]
            if event.outcome is not None:
                self._step_call_outcomes.setdefault(key, []).append((event.outcome, event.message))
            prev = self._step_span_end.get(key)
            if prev is None or event.occurred_at > prev:
                self._step_span_end[key] = event.occurred_at
        elif isinstance(event, RunEnded):
            # The runs service writes a ``derived`` end (ABORTED) for a process that is gone,
            # and can do so before that process's own end has reached it. A run's own end is
            # the truth, whichever of the two arrives first.
            own = self._run_ended is not None and not self._run_ended.derived
            if not (own and event.derived):
                self._run_ended = event

    # ------------------------------------------------------------------
    # Snapshot — materialize current state as row dicts (no I/O)
    # ------------------------------------------------------------------

    def snapshot_run_row(self) -> dict[str, Any] | None:
        """Return a single dict matching the runs daemon's ``runs`` row shape.

        ``None`` if no ``RunStarted`` has been seen yet (nothing to
        project). For in-flight runs ``ended_at`` and ``outcome`` are
        ``None``; those fields populate when ``RunEnded`` arrives.
        """
        s = self._run_started
        if not s:
            return None
        ended_at = self._run_ended.occurred_at if self._run_ended else None
        outcome = self._run_ended.outcome if self._run_ended else None
        return {
            "run_id": _safe_str(s.run_id),
            "session_id": _safe_str(s.session_id),
            "site_index": s.site_index,
            "site_name": s.site_name,
            "uut_serial_number": s.uut_serial_number,
            "uut_part_number": s.uut_part_number,
            "uut_revision": s.uut_revision,
            "uut_lot_number": s.uut_lot_number,
            "uut_identity_source": s.uut_identity_source,
            "station_definition": s.station_definition,
            "station_name": s.station_name,
            "station_hostname": s.station_hostname,
            "station_serial_number": s.station_serial_number,
            "station_manufacturer": s.station_manufacturer,
            "station_model": s.station_model,
            "machine_id": s.machine_id,
            "config_hash": s.config_hash,
            "run_config_uri": s.run_config_uri,
            "station_utc_offset_minutes": s.station_utc_offset_minutes,
            "station_timezone": s.station_timezone,
            "station_location": s.station_location,
            "fixture_definition": s.fixture_definition,
            "fixture_serial_number": s.fixture_serial_number or self._reported_fixture_serial(s),
            "fixture_manufacturer": s.fixture_manufacturer,
            "fixture_model": s.fixture_model,
            "outcome": outcome,
            "message": self.run_message,
            "started_at": s.occurred_at,
            "ended_at": ended_at,
            "num_measurements": sum(
                1 for e in self._measurement_events if e.measurement_name is not None
            ),
            "num_steps": len(set(self._step_starts) | set(self._step_ends)),
            "test_phase": s.test_phase,
            "run_rehearsal": s.run_rehearsal,
            "sequence_id": s.sequence_id,
            "profile_id": s.profile_id,
            "part_definition": s.part_definition,
            "part_name": s.part_name,
            "part_revision": s.part_revision,
            "operator_id": s.operator_id,
            "operator_name": s.operator_name,
            "project_name": s.project_name,
            "git_commit": s.git_commit,
            "git_branch": s.git_branch,
            "git_remote": s.git_remote,
            "file_path": None,
        }

    def snapshot_step_rows(self) -> list[dict[str, Any]]:
        """Return BOTH grains as overlay rows for the daemon's steps tables.

        Emits the logical-step rows (``vector_index`` NULL) followed by the
        vector rows (``vector_index`` 0..N) — mirroring the at-rest
        ``steps_materialized`` table, which the daemon exposes via the grain-
        split ``steps`` (NULL) and ``vectors`` (0..N) views. Callers that
        want one grain filter on ``vector_index`` (as ``StepsQuery`` does).
        """
        s = self._run_started
        if not s:
            return []
        ended_at = self._run_ended.occurred_at if self._run_ended else None
        outcome = self._run_ended.outcome if self._run_ended else None
        rows: list[dict[str, Any]] = []
        for entry in self._build_step_results_from_events():
            started_at = _to_datetime(entry.get("started_at"))
            entry_ended_at = _to_datetime(entry.get("ended_at"))
            # Round to microseconds — matches the materialized ROUND(..., 6),
            # so the inflight↔materialized equivalence guard doesn't trip on
            # float64 tails (timestamps are us-resolution anyway).
            duration_seconds = (
                round((entry_ended_at - started_at).total_seconds(), 6)
                if started_at and entry_ended_at
                else None
            )
            inputs_map, outputs_map = _pack_io_maps(
                entry.get("inputs") or {},
                entry.get("outputs") or {},
            )
            rows.append(
                {
                    "run_id": _safe_str(s.run_id),
                    "step_index": entry.get("index"),
                    "session_id": _safe_str(s.session_id),
                    "site_index": s.site_index,
                    "site_name": s.site_name,
                    "step_name": entry.get("name"),
                    "step_path": entry.get("step_path"),
                    "vector_index": entry.get("vector_index"),
                    "vector_outer_index": entry.get("vector_outer_index"),
                    # Logical step: no own vector retry (NULL). Matches
                    # steps_materialized, which has no vector_retry column.
                    "vector_retry": None,
                    "outcome": entry.get("outcome"),
                    "message": entry.get("message"),
                    "started_at": started_at,
                    "ended_at": entry_ended_at,
                    "duration_seconds": duration_seconds,
                    "step_retry": entry.get("step_retry", 0),
                    "measurement_count": entry.get("measurement_count", 0),
                    "markers": entry.get("markers"),
                    "step_type": entry.get("step_type"),
                    "step_section": entry.get("step_section"),
                    "step_target": entry.get("step_target"),
                    "uut_serial_number": s.uut_serial_number,
                    "station_definition": s.station_definition,
                    "file_path": None,
                    "run_outcome": outcome,
                    "run_ended_at": ended_at,
                    "inputs_map": inputs_map,
                    "outputs_map": outputs_map,
                }
            )
        for entry in self._build_vector_results_from_events():
            v_started = _to_datetime(entry.get("started_at"))
            v_ended = _to_datetime(entry.get("ended_at"))
            v_duration = (
                round((v_ended - v_started).total_seconds(), 6) if v_started and v_ended else None
            )
            inputs_map, outputs_map = _pack_io_maps(
                entry.get("inputs") or {},
                entry.get("outputs") or {},
            )
            rows.append(
                {
                    "run_id": _safe_str(s.run_id),
                    "step_index": entry.get("index"),
                    "session_id": _safe_str(s.session_id),
                    "site_index": s.site_index,
                    "site_name": s.site_name,
                    "step_name": entry.get("name"),
                    "step_path": entry.get("step_path"),
                    "vector_index": entry.get("vector_index"),
                    "vector_outer_index": entry.get("vector_outer_index"),
                    # A vector row carries its OWN timing/outcome/retry — the
                    # ``vectors_materialized`` grain keys on ``vector_retry``
                    # (full snowflake, 0.3.1), so the overlay must carry the
                    # vector's own ``retry`` or the inflight/materialized
                    # consistency check can't match it 1:1.
                    "vector_retry": entry.get("retry", 0),
                    "outcome": entry.get("outcome"),
                    "message": entry.get("message"),
                    "started_at": v_started,
                    "ended_at": v_ended,
                    "duration_seconds": v_duration,
                    "step_retry": entry.get("step_retry", 0),
                    "measurement_count": len(entry.get("measurements") or []),
                    "markers": None,
                    "step_type": None,
                    "step_section": entry.get("step_section"),
                    "step_target": entry.get("step_target"),
                    "uut_serial_number": s.uut_serial_number,
                    "station_definition": s.station_definition,
                    "file_path": None,
                    "run_outcome": outcome,
                    "run_ended_at": ended_at,
                    "inputs_map": inputs_map,
                    "outputs_map": outputs_map,
                }
            )
        return rows

    def snapshot_measurement_rows(self) -> list[dict[str, Any]]:
        """Return flat measurement-fact rows matching the daemon's UNNEST."""
        if not self._run_started:
            return []
        ended_at = self._run_ended.occurred_at if self._run_ended else None
        outcome = self._run_ended.outcome if self._run_ended else None
        vectors_by_key: dict[tuple[Node, int | None, int, int], dict[str, Any]] = {}
        for entry in self._build_vector_results_from_events():
            key = (
                self._plan_node(entry.get("step_path") or "", entry.get("step_target") or ""),
                entry.get("vector_outer_index"),
                entry.get("vector_index", 0),
                entry.get("retry", 0),
            )
            vectors_by_key[key] = entry
        # AT-REST vector_outer_index (may be None) must match the step entry's key.
        steps_by_key: dict[tuple[Node, int, int | None], dict[str, Any]] = {}
        for entry in self._build_step_results_from_events():
            key = (
                self._plan_node(entry.get("step_path") or "", entry.get("step_target") or ""),
                entry.get("step_retry", 0) or 0,
                entry.get("vector_outer_index"),
            )
            steps_by_key[key] = entry
        looped = self._looped_keys()
        rows: list[dict[str, Any]] = []
        for event in self._measurement_events:
            row = self._build_row(event)
            row["run_ended_at"] = ended_at
            row["run_outcome"] = outcome
            # The measurement's enclosing-step retry — a coordinate on
            # measurements_materialized (full snowflake, 0.3.1), so the overlay
            # carries it too for 1:1 matching.
            row["step_retry"] = getattr(event, "step_retry", 0) or 0
            node = self.node_of(event)
            ev_voi = getattr(event, "vector_outer_index", None)
            if (node, ev_voi, event.vector_index) in looped:
                entry = vectors_by_key.get(
                    (node, ev_voi, event.vector_index, event.vector_retry or 0)
                ) or vectors_by_key.get((node, ev_voi, event.vector_index, 0))
                in_io = (entry.get("inputs") if entry else None) or {}
                out_io = (entry.get("outputs") if entry else None) or {}
                row["inputs_map"], row["outputs_map"] = _pack_io_maps(in_io, out_io)
                row["vector_retry"] = entry.get("retry", 0) if entry else 0
                row["vector_outcome"] = entry.get("outcome") if entry else None
                row["step_outcome"] = None
                if entry is not None:
                    row["step_started_at"] = _to_datetime(entry.get("step_started_at"))
                    row["step_ended_at"] = _to_datetime(entry.get("step_ended_at"))
            else:
                step_entry = steps_by_key.get((node, getattr(event, "step_retry", 0) or 0, ev_voi))
                in_io = (step_entry.get("inputs") if step_entry else None) or {}
                out_io = (step_entry.get("outputs") if step_entry else None) or {}
                row["inputs_map"], row["outputs_map"] = _pack_io_maps(in_io, out_io)
                row["vector_index"] = None
                row["vector_retry"] = None
                row["vector_outcome"] = None
                row["step_outcome"] = step_entry.get("outcome") if step_entry else None
                if step_entry is not None:
                    row["step_started_at"] = _to_datetime(step_entry.get("started_at"))
                    row["step_ended_at"] = _to_datetime(step_entry.get("ended_at"))
            rows.append(row)
        return rows

    def paths_changed_by(self, event: Any) -> set[str] | None:
        """The step paths whose rows ``event`` (already folded in) can change; ``None`` when it
        can change any row of the run. A run-level output or a reservation changes no
        step's live rows."""
        if isinstance(event, InstrumentReserved) or (
            isinstance(event, OutputRecorded) and event.level == "run"
        ):
            return set()
        of_one_step = isinstance(
            event,
            (
                StepStarted,
                StepEnded,
                VectorStarted,
                VectorEnded,
                MeasurementRecorded,
                OutputRecorded,
            ),
        )
        if not of_one_step or not event.step_path:
            return None
        path = str(event.step_path)
        paths = {path}
        if isinstance(event, (StepStarted, StepEnded)):
            start = self._step_starts.get(_step_key(self.node_of(event), event))
            if start is not None and start.step_type == "sequence":
                # The steps of a call that never ran carry the call's own message.
                inside = path + "/"
                planned = (str(ci.get("step_path") or "") for ci in self._collected_items)
                paths.update(p for p in planned if p.startswith(inside))
        return paths

    def snapshot_rows_of(
        self, paths: set[str]
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """The ``(step, measurement)`` rows :meth:`snapshot_step_rows` and
        :meth:`snapshot_measurement_rows` give for ``paths``, built by them from those steps'
        events alone, so the cost follows the steps asked for and not the size of the run."""
        # A step inside a call takes its not-started reason from the calls around it.
        context = {
            "/".join(parts[:depth])
            for parts in (path.split("/") for path in paths)
            for depth in range(1, len(parts) + 1)
        }

        def keyed(cache: dict[Any, Any]) -> dict[Any, Any]:
            return {key: value for key, value in cache.items() if key[0][0] in context}

        def of_paths(events: list[Any]) -> list[Any]:
            return [e for e in events if (e.step_path or e.step_name or "") in paths]

        part = copy.copy(self)
        part._step_starts = keyed(self._step_starts)
        part._step_ends = keyed(self._step_ends)
        part._vector_starts = keyed(self._vector_starts)
        part._vector_ends = keyed(self._vector_ends)
        part._measurement_events = of_paths(self._measurement_events)
        part._observation_events = of_paths(self._observation_events)
        part._collected_items = [
            # An entry with no index of its own is numbered by its place in the whole plan.
            ci if isinstance(ci.get("step_index"), int) else {**ci, "step_index": position}
            for position, ci in enumerate(self._collected_items)
            if str(ci.get("step_path") or "") in context
        ]
        return (
            [row for row in part.snapshot_step_rows() if row["step_path"] in paths],
            [row for row in part.snapshot_measurement_rows() if row["step_path"] in paths],
        )

    # ------------------------------------------------------------------
    # Pure projection helpers — used by both snapshot and parquet write
    # ------------------------------------------------------------------

    def run_context(self, event: Any) -> dict[str, Any]:
        """The run-level columns every row carries, from ``RunStarted`` and what followed.

        An active fixture's own driver is the role named by the fixture id; when the run
        named no fixture serial, the serial that driver reported is the run's (Y61, Y67).
        """
        context = run_context_from_run_started(self._run_started, event, include_env=True)
        started = self._run_started
        if started is not None and not context["fixture_serial_number"]:
            context["fixture_serial_number"] = self._reported_fixture_serial(started)
        return context

    def _reported_fixture_serial(self, started: RunStarted) -> str | None:
        """The serial the fixture's own driver reported, if it connected and reported one.

        Only with a model: a ``serial`` on its own can be the port it is connected to.
        """
        if not started.fixture_definition:
            return None
        for entry in self._build_instrument_records():
            if entry["role"] == started.fixture_definition:
                return entry["serial_number"] if entry["model"] else None
        return None

    def _build_instrument_records(self) -> list[dict[str, Any]]:
        """One entry per role, folded from the cached InstrumentConnected events."""
        return fold_instrument_events(self._instruments)

    def _reserved_instrument_lookups(
        self,
    ) -> tuple[dict[tuple[Node, int, int | None], set[str]], dict[str, dict[str, Any]]]:
        """Roles reserved per step key, and one ``instruments`` entry per role."""
        structs_by_role: dict[str, dict[str, Any]] = {}
        for ev in self._reservations:
            structs_by_role.setdefault(
                ev.instrument_role,
                {**_empty_instrument_entry(ev.instrument_role), "resource_name": ev.resource_name},
            )
        for rec in self._build_instrument_records():
            structs_by_role[rec["role"]] = rec
        return self._reserved_by_step, structs_by_role

    @staticmethod
    def _min_retry_match(
        cache: dict[tuple[Node, int, int | None], Any],
        node: Node,
        vector_outer_index: int | None,
    ) -> Any:
        """Lowest-retry cached step event for a (node, vector_outer_index).

        Retry-invariant identity lookup: the de-fuse keys steps by
        ``(node, step_retry, vector_outer_index)``, but a measurement
        event's ``retry`` is the inner vector retry, not ``step_retry``. The
        identity fields a measurement fact reads off the step (step_target, parent,
        step_type) are the same across reruns, so any matching
        attempt serves; prefer the lowest retry.
        """
        retries = [r for (n, r, v) in cache if n == node and v == vector_outer_index]
        return cache.get((node, min(retries), vector_outer_index)) if retries else None

    @staticmethod
    def _step_event_at(
        cache: dict[tuple[Node, int, int | None], Any],
        node: Node,
        step_retry: int,
        vector_outer_index: int | None,
    ) -> Any:
        """Cached step event for a vector's OWN ``(node, step_retry)``.

        An in-body iteration vector reads its enclosing step's identity and
        timing; the de-fuse keys steps by ``(node, step_retry,
        vector_outer_index)``, so a rerun has a distinct StepStarted/StepEnded
        per attempt. Resolving by the vector's own ``step_retry`` makes attempt
        1's iteration vectors read attempt 1's step span — not attempt 0's,
        which the retry-invariant :meth:`_min_retry_match` would return. The
        enclosing leaf step's ``vector_outer_index`` is None for the common
        top-level step, so the ``step_retry``-exact lookup falls through; the
        final retry-invariant match preserves behaviour for parametrized Mode-2
        steps whose StepStarted sits at a nonzero outer index.
        """
        return (
            cache.get((node, step_retry, vector_outer_index))
            or cache.get((node, step_retry, None))
            or EventAccumulator._min_retry_match(cache, node, vector_outer_index)
            or EventAccumulator._min_retry_match(cache, node, None)
        )

    def _span_started_at(self, start: Any) -> Any:
        """The step's start across every call fused under ``start``'s key."""
        if start is None:
            return None
        return self._step_span_start.get(_step_key(self.node_of(start), start), start.occurred_at)

    def _span_ended_at(self, end: Any) -> Any:
        """The step's end across every call fused under ``end``'s key — or None while a
        later call is running (a marker sweep emits StepStarted/StepEnded per point, so
        between a point's StepStarted and its StepEnded the fused step is in flight)."""
        if end is None:
            return None
        key = _step_key(self.node_of(end), end)
        span_end = self._step_span_end.get(key, end.occurred_at)
        latest_start = self._step_starts.get(key)
        if latest_start is not None and latest_start.occurred_at > span_end:
            return None
        return span_end

    def _cut_off_outcome(self, start: Any | None) -> str | None:
        """What a step or vector that started and never ended reads once its run ended aborted:
        it was running then. ``None`` otherwise (never ran, or still running)."""
        if start is None or self.run_outcome != Outcome.ABORTED:
            return None
        return Outcome.ABORTED.value

    def _step_outcome_of(self, end: Any) -> str | None:
        """The step's verdict across every call fused under ``end``'s key: the worst
        call outcome on the severity ladder (the rule the container rollup applies)."""
        if end is None:
            return None
        key = _step_key(self.node_of(end), end)
        raws = [raw for raw, _ in self._step_call_outcomes.get(key, ())]
        return worst_outcome(raws, end.outcome)

    def _step_message_of(self, end: Any) -> str | None:
        """Why the step ended as it did: the reason of the call that gave
        :meth:`_step_outcome_of`, so another call's skip reason never stands for it (Y147)."""
        if end is None:
            return None
        outcome = self._step_outcome_of(end)
        calls = self._step_call_outcomes.get(
            _step_key(self.node_of(end), end), [(end.outcome, end.message)]
        )
        return next((said for raw, said in reversed(calls) if raw == outcome and said), None)

    def _markers_for(self, step_path: str, step_target: str | None) -> str | None:
        """Markers recorded at collection for the step ``(step_path, step_target)``."""
        return self._markers_by_step.get((step_path, step_target)) if step_target else None

    def _step_start_for(self, node: Node, vector_outer_index: int | None) -> Any:
        return self._min_retry_match(self._step_starts, node, vector_outer_index)

    def _step_end_for(self, node: Node, vector_outer_index: int | None) -> Any:
        return self._min_retry_match(self._step_ends, node, vector_outer_index)

    def _looped_keys(self) -> set[tuple[Node, int | None, int]]:
        """``(node, vector_outer_index, vector_index)`` triples that ran an in-body loop."""
        return {(k[0], k[1], k[2]) for k in (set(self._vector_starts) | set(self._vector_ends))}

    def _step_start_field(self, node: Node, vector_outer_index: int | None, attr: str) -> Any:
        """Get a field from the cached StepStarted event, or None."""
        start = self._step_start_for(node, vector_outer_index)
        return getattr(start, attr, None) if start else None

    def _partition_measurements(
        self,
    ) -> dict[tuple[Node, int | None, int, int], list[dict[str, Any]]]:
        """Group measurement structs by enclosing vector, full-identity keyed.

        Returns ``by_vector`` keyed ``(node, vector_outer_index,
        vector_index, vector_retry)`` for measurements that landed inside an
        active vector (Mode-2 in-body or Mode-1/class-outer outer vector).
        Measurements recorded with no own active vector (step-scope) carry the
        outer index on the event but are NOT in ``_vector_starts`` for their
        step — the accumulator assigns them to the step row instead (see
        ``_build_step_results_from_events``).
        """
        by_vector: dict[tuple[Node, int | None, int, int], list[dict[str, Any]]] = {}
        looped = self._looped_keys()
        for e in self._measurement_events:
            node = self.node_of(e)
            struct = _measurement_event_struct(e)
            if (node, getattr(e, "vector_outer_index", None), e.vector_index) in looped:
                by_vector.setdefault(
                    (node, e.vector_outer_index, e.vector_index, e.vector_retry or 0), []
                ).append(struct)
        return by_vector

    def _build_vector_results_from_events(self) -> list[dict[str, Any]]:
        """Build vector manifest entries from VectorStarted/VectorEnded.

        One entry per emitted vector — every sweep point emits these events:
        function ``@parametrize``, class-outer ``testerkit_sweeps``, and in-body
        ``vectors`` / ``run_vector`` alike. A non-swept step emits none, so it
        contributes no vector rows (its data rides the ``step`` record).

        One entry per ``(node, vector_index, retry)`` execution. The
        enclosing leaf step's identity (step_target / step_type /
        timing) is sourced from its StepStarted when present.
        """
        by_iteration = self._partition_measurements()
        reserved_by_step, structs_by_role = self._reserved_instrument_lookups()
        entries: list[dict[str, Any]] = []
        keys = sorted(
            set(self._vector_starts) | set(self._vector_ends),
            key=lambda k: (k[2], k[3], k[0]),
        )
        # vector_retry = the 0-based occurrence ordinal of (node,
        # vector_outer_index, vector_index) across the whole run — a step rerun
        # AND an in-body retry both re-execute the point and both count (cause is
        # irrelevant). It is sourced at emit (RunScope.next_vector_occurrence
        # stamps it onto VectorStarted.vector_retry) and rides the event as ``key[3]``
        # here, so a step rerun's vectors are DISTINCT keys (not fused) and the
        # inflight overlay and materialized parquet — both reading this one
        # builder — agree.
        for key in keys:
            node, vec_outer, vec, retry = key
            path = node[0]
            start = self._vector_starts.get(key)
            end = self._vector_ends.get(key)
            ref = start or end
            step_retry_v = getattr(ref, "step_retry", 0) or 0 if ref else 0
            step_start = self._step_event_at(self._step_starts, node, step_retry_v, vec_outer)
            step_end = self._step_event_at(self._step_ends, node, step_retry_v, vec_outer)
            step_target = getattr(ref, "step_target", None) or (
                step_start.step_target if step_start else None
            )
            inputs = _end_overrides_start(start, end, "inputs")
            outputs = dict(end.outputs) if end and getattr(end, "outputs", None) else {}
            input_units = _end_overrides_start(start, end, "input_units")
            output_units = (
                dict(end.output_units) if end and getattr(end, "output_units", None) else {}
            )
            output_pins = dict(end.output_pins) if end and getattr(end, "output_pins", None) else {}
            input_source_methods = dict(end.input_source_methods) if end else {}
            output_source_methods = dict(end.output_source_methods) if end else {}
            if start is not None and end is None:
                # Still running (or cut off): what its readings and outputs have
                # recorded so far. ``VectorEnded`` carries the whole lists later.
                recorded = self._recorded_so_far(start, node, vec, retry)
                inputs = {**inputs, **recorded.inputs}
                outputs = recorded.outputs
                output_units = recorded.output_units
                output_pins = recorded.output_pins
                output_source_methods = recorded.output_source_methods
            step_idx_v = ref.step_index if ref else 0
            v_roles = reserved_by_step.get((node, step_retry_v, vec_outer), set())
            v_instruments = [structs_by_role[r] for r in v_roles if r in structs_by_role]
            entries.append(
                vector_entry_dict(
                    index=step_idx_v,
                    name=ref.step_name if ref else "",
                    step_target=step_target,
                    step_type=step_start.step_type if step_start else None,
                    step_section=step_start.step_section if step_start else None,
                    step_path=ref.step_path if ref else path,
                    markers=self._markers_for(ref.step_path if ref else path, step_target),
                    step_started_at=self._span_started_at(step_start),
                    step_ended_at=self._span_ended_at(step_end),
                    vector_index=vec,
                    vector_outer_index=vec_outer,
                    retry=retry,
                    step_retry=step_retry_v,
                    outcome=end.outcome if end else self._cut_off_outcome(start),
                    message=end.message if end else None,
                    started_at=start.occurred_at if start else None,
                    # A vector that was skipped ends without having started.
                    ended_at=end.occurred_at if end and start else None,
                    inputs=inputs,
                    outputs=outputs,
                    input_units=input_units,
                    output_units=output_units,
                    output_pins=output_pins,
                    input_source_methods=input_source_methods,
                    output_source_methods=output_source_methods,
                    measurements=by_iteration.get(key, []),
                    instrument_records=v_instruments,
                )
            )
        entries.extend(self.vector_placeholders({(k[0], k[1], k[2]) for k in keys}))
        entries.extend(self._injected_vector_entries)
        return entries

    def vector_placeholders(
        self, executed_vectors: set[tuple[Node, int | None, int]]
    ) -> list[dict[str, Any]]:
        """Placeholder vector entries for every planned sweep point not in
        ``executed_vectors`` (``(node, outer, vector_index)`` of vectors that started or
        ended). The one builder for both the whole-run projection and the live partitioned one."""
        if not self._collected_items:
            return []
        step_index_of: dict[tuple[Node, int | None], int] = {}
        for step in self._build_step_results_from_events():
            node = self._plan_node(step["step_path"], step.get("step_target") or "")
            step_index_of.setdefault((node, step.get("vector_outer_index")), step["index"])
        return planned_vector_placeholders(
            self._collected_items,
            executed_vectors,
            step_index_of,
            self._not_started_message(),
            self._shared_paths,
        )

    def _build_row(self, event: Any) -> dict[str, Any]:
        """Denormalize a MeasurementRecorded event into a flat row dict."""
        idx = event.step_index
        vec = event.vector_index
        outer = event.vector_outer_index
        node = self.node_of(event)
        path = node[0]
        start = self._step_start_for(node, outer)
        end = self._step_end_for(node, outer)
        step_target = start.step_target if start else None
        # A measurement fact mirrors its carrier's vector_index (NULL for an
        # ambient/step-scope measurement, 0..N for a vector-scope one), so it's
        # built as record_type='measurement' (unconstrained by the grain guard)
        # rather than as a 'vector' row — which would fail the guard when the
        # measurement is ambient (vector_index=NULL).
        row = RunParquetRow(
            record_type="measurement",
            **self.run_context(event),
            step_name=event.step_name,
            step_index=idx,
            step_path=event.step_path or event.step_name,
            step_started_at=self._span_started_at(start),
            step_ended_at=self._span_ended_at(end),
            step_target=step_target,
            step_type=self._step_start_field(node, outer, "step_type"),
            step_section=self._step_start_field(node, outer, "step_section"),
            step_markers=self._markers_for(path, step_target),
            step_outcome=self._step_outcome_of(end),
            vector_index=vec,
            vector_outer_index=getattr(event, "vector_outer_index", None),
            vector_retry=event.vector_retry,
            step_retry=getattr(event, "step_retry", 0) or 0,
            measurement_name=event.measurement_name,
            measured_at=event.measured_at,
            measurement_value=event.value,
            measurement_unit=event.unit,
            measurement_outcome=event.outcome,
            limit_low=event.limit_low,
            limit_high=event.limit_high,
            limit_nominal=event.limit_nominal,
            limit_comparator=event.limit_comparator,
            characteristic=event.characteristic,
            spec_ref=event.spec_ref,
            uut_pin=event.uut_pin,
            fixture_connection=event.fixture_connection,
            instrument_role=event.instrument_role,
            instrument_channel=event.instrument_channel,
            run_outcome=None,
            # v2: a measurement references (does not copy) its vector — the
            # in/out conditions live on the (scope or in-body) vector record;
            # the EAV join resolves them by the shared vector key.
            inputs={},
            outputs={},
            instruments=self._build_instrument_records(),
        )
        flat = row.to_flat_dict()
        # The nested measurements list has no place on the flat fact row. And
        # record_type — set above only to satisfy the at-rest model and bypass
        # the grain guard — is a projection vestige (the measurement fact is
        # all-measurement by construction), so it's dropped from the inflight
        # projection row too.
        flat.pop("measurements", None)
        flat.pop("record_type", None)
        return flat

    def _build_step_results_from_events(self) -> list[dict[str, Any]]:
        """Build step manifest from cached StepStarted/StepEnded events.

        Each entry corresponds to one ``(node, step_retry, vector_outer_index)``
        execution; a rerun adds a fresh entry at ``step_retry`` N+1 (the de-fuse —
        reruns are distinct rows, never fused).

        A planned step (and each of its planned passes) that never started also
        produces a manifest entry with ``outcome=None`` — surfaced via
        ``_append_not_started`` from the plan.
        """
        manifest: list[dict[str, Any]] = []
        executed_passes: set[tuple[Node, int | None]] = set()

        looped = self._looped_keys()
        # Step-scope measurements only; swept steps' vector measurements count on vector rows.
        step_scope_meas: dict[tuple[Node, int, int | None], list[dict[str, Any]]] = {}
        for e in self._measurement_events:
            node = self.node_of(e)
            key = (node, getattr(e, "step_retry", 0) or 0, getattr(e, "vector_outer_index", None))
            if (node, getattr(e, "vector_outer_index", None), e.vector_index) not in looped:
                step_scope_meas.setdefault(key, []).append(_measurement_event_struct(e))

        # Outputs per vector key — merged into the step entry's outputs
        # so the step record carries the vector's outputs on its IO list.
        obs_by_key: dict[tuple[Node, int | None], dict[str, Any]] = {}
        obs_units_by_key: dict[tuple[Node, int | None], dict[str, str]] = {}
        obs_pins_by_key: dict[tuple[Node, int | None], dict[str, str]] = {}
        obs_sources_by_key: dict[tuple[Node, int | None], dict[str, str]] = {}
        for ev in self._observation_events:
            if ev.name.startswith("_"):
                continue
            okey = (self.node_of(ev), ev.vector_index)
            obs_by_key.setdefault(okey, {}).setdefault(ev.name, ev.value)
            if getattr(ev, "unit", None):
                obs_units_by_key.setdefault(okey, {}).setdefault(ev.name, ev.unit)
            if getattr(ev, "uut_pin", None) is not None:
                obs_pins_by_key.setdefault(okey, {}).setdefault(ev.name, ev.uut_pin)
            if getattr(ev, "source_method", None) is not None:
                obs_sources_by_key.setdefault(okey, {}).setdefault(ev.name, ev.source_method)

        # Sort keys by the producer-assigned (step_index, vector_outer_index, retry)
        # so the resulting manifest preserves execution order regardless of the
        # alphabetical position of step_path. Falls back to the key itself
        # for events that didn't set step_index (zero-default).
        def _sort_key(k: tuple[Node, int, int | None]) -> tuple[int, int, int, Node]:
            ev = self._step_starts.get(k) or self._step_ends.get(k)
            step_index = getattr(ev, "step_index", 0) if ev else 0
            # k = (node, step_retry, vector_outer_index)
            return (step_index, k[2] if k[2] is not None else -1, k[1], k[0])

        reserved_by_step, structs_by_role = self._reserved_instrument_lookups()
        all_keys = sorted(set(self._step_starts) | set(self._step_ends), key=_sort_key)
        emitted_step_keys: set[tuple[Node, int, int | None]] = set()
        for key in all_keys:
            node, step_retry, vec = key
            start = self._step_starts.get(key)
            end = self._step_ends.get(key)
            executed_passes.add((node, vec))
            emitted_step_keys.add(key)
            step_meas = step_scope_meas.get((node, step_retry, vec), [])
            entry = self._build_step_entry(
                key,
                start,
                end,
                len(step_meas),
                # Outputs are keyed by their own vector_index (NULL for an
                # ambient/step-scope output). A top-level step's ``vec``
                # (its enclosing vector_outer_index) is NULL too, so match on
                # ``vec`` directly — coercing to 0 would miss the NULL-keyed
                # ambient outputs (now that observe() stamps NULL ambient).
                obs_by_key.get((node, vec), {}),
                obs_units_by_key.get((node, vec), {}),
                obs_pins_by_key.get((node, vec), {}),
                obs_sources_by_key.get((node, vec), {}),
                step_measurements=step_meas,
            )
            s_roles = reserved_by_step.get(key, set())
            entry["instrument_records"] = [
                structs_by_role[r] for r in s_roles if r in structs_by_role
            ]
            manifest.append(entry)

        # Orphan: no StepStarted/StepEnded; synthesize minimal so measurements are never dropped.
        for mkey, structs in step_scope_meas.items():
            if mkey in emitted_step_keys:
                continue
            node, step_retry, vec = mkey
            path = node[0]
            m_event = next(
                (
                    e
                    for e in self._measurement_events
                    if self.node_of(e) == node
                    and getattr(e, "vector_outer_index", None) == vec
                    and (getattr(e, "step_retry", 0) or 0) == step_retry
                ),
                None,
            )
            executed_passes.add((node, vec))
            manifest.append(
                step_entry_dict(
                    index=m_event.step_index if m_event else 0,
                    name=(m_event.step_name if m_event else "") or "",
                    step_target=None,
                    step_type=None,
                    step_section=None,
                    step_path=path,
                    description=None,
                    markers=None,
                    outcome=None,
                    started_at=None,
                    ended_at=None,
                    vector_index=None,
                    vector_outer_index=vec,
                    measurements=structs,
                    measurement_count=len(structs),
                    step_retry=step_retry,
                )
            )

        # A vector that ran inside a pass means the step ran in that pass.
        for vkey in set(self._vector_starts) | set(self._vector_ends):
            # vkey = (node, vector_outer_index, vector_index, retry)
            executed_passes.add((vkey[0], vkey[1]))

        _append_not_started(
            manifest,
            self._collected_items,
            executed_passes,
            self._not_started_message(),
            self._shared_paths,
        )
        return manifest

    def _recorded_so_far(
        self, start: Any, node: Node, vector_index: int | None, retry: int | None
    ) -> _Recorded:
        """The inputs and outputs that the events since ``start`` carry for one vector
        (or, with ``vector_index`` ``None``, for the step outside its vectors). A later
        value of a name replaces an earlier one, as the end event's lists do."""

        def mine(ev: Any) -> bool:
            return (
                self.node_of(ev) == node
                and ev.vector_index == vector_index
                and (retry is None or (ev.vector_retry or 0) == retry)
                and ev.occurred_at >= start.occurred_at
            )

        found = _Recorded()
        for m in filter(mine, self._measurement_events):
            found.inputs.update(m.inputs)
            found.outputs.update(m.outputs)
        for ev in filter(mine, self._observation_events):
            if ev.name.startswith("_"):
                continue
            found.outputs[ev.name] = ev.value
            if ev.unit:
                found.output_units[ev.name] = ev.unit
            if ev.uut_pin is not None:
                found.output_pins[ev.name] = ev.uut_pin
            if ev.source_method is not None:
                found.output_source_methods[ev.name] = ev.source_method
        return found

    def _not_started_message(self) -> str | None:
        """Why a planned record never started: the run's own end message; ``None`` while open."""
        if self._run_ended is None:
            return None
        return f"not started: {self.run_message or 'the run ended before it started'}"

    def _build_step_entry(
        self,
        key: tuple[Node, int, int | None],
        start: Any | None,
        end: Any | None,
        meas_count: int,
        observations: dict[str, Any],
        observation_units: dict[str, str] | None = None,
        observation_pins: dict[str, str] | None = None,
        observation_source_methods: dict[str, str] | None = None,
        step_measurements: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Build one step manifest entry from cached StepStarted/StepEnded."""
        node, step_retry, vec = key
        path = node[0]
        # ``step_index`` for the manifest entry comes from the StepStarted
        # event itself — ``step_path`` is the dict key (unique per logical
        # step) and ``step_index`` is the per-bucket index the producer
        # assigned. The two are distinct concepts now that containers and
        # methods can share ``step_index`` across their respective buckets.
        ended_at = self._span_ended_at(end)
        idx = start.step_index if start else (end.step_index if end else 0)
        step_target = start.step_target if start else None
        inputs = _end_overrides_start(start, end, "inputs")
        outputs = dict(end.outputs) if end and getattr(end, "outputs", None) else {}
        input_units = _end_overrides_start(start, end, "input_units")
        output_units = dict(end.output_units) if end and getattr(end, "output_units", None) else {}
        output_pins = dict(end.output_pins) if end and getattr(end, "output_pins", None) else {}
        input_source_methods = dict(end.input_source_methods) if end else {}
        output_source_methods = dict(end.output_source_methods) if end else {}
        # Merge accumulated outputs for this vector so the in-flight
        # step row carries the same outputs the materialized step aggregates
        # (StepEnded.outputs already holds them once it arrives merged; this
        # covers the pre-merge / direct-event projection path).
        for obs_name, obs_value in observations.items():
            outputs.setdefault(obs_name, obs_value)
        for obs_name, obs_unit in (observation_units or {}).items():
            output_units.setdefault(obs_name, obs_unit)
        for obs_name, obs_pin in (observation_pins or {}).items():
            output_pins.setdefault(obs_name, obs_pin)
        for obs_name, obs_source in (observation_source_methods or {}).items():
            output_source_methods.setdefault(obs_name, obs_source)
        if start is not None and ended_at is None:
            recorded = self._recorded_so_far(start, node, None, None)
            inputs = {**inputs, **recorded.inputs}
            outputs = {**outputs, **recorded.outputs}
            output_units = {**output_units, **recorded.output_units}
            output_pins = {**output_pins, **recorded.output_pins}
            output_source_methods = {**output_source_methods, **recorded.output_source_methods}
        return step_entry_dict(
            index=idx,
            name=start.step_name if start else (end.step_name if end else ""),
            step_target=step_target,
            step_type=start.step_type if start else None,
            step_section=start.step_section if start else None,
            step_path=(
                (start.step_path if start else end.step_path if end else "")
                or (start.step_name if start else end.step_name if end else "")
            ),
            description=start.description if start else None,
            markers=self._markers_for(path, step_target),
            # With no end, the step, or its latest call, is running or was cut off.
            outcome=(
                self._step_outcome_of(end)
                if ended_at is not None
                else self._cut_off_outcome(start) or self._step_outcome_of(end)
            ),
            message=self._step_message_of(end),
            started_at=self._span_started_at(start),
            ended_at=ended_at,
            vector_index=None,
            vector_outer_index=vec,
            inputs=inputs,
            outputs=outputs,
            input_units=input_units,
            output_units=output_units,
            output_pins=output_pins,
            input_source_methods=input_source_methods,
            output_source_methods=output_source_methods,
            measurements=step_measurements or [],
            measurement_count=meas_count,
            step_retry=step_retry,
            instrument_records=[],
        )
