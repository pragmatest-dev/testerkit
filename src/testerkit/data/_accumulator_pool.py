"""Per-run event projection pool for the runs daemon's materializer.

Owns the in-memory, in-flight projection of run events that the
runs daemon serves alongside its parquet-finalized rows AND uses to
write parquets at ``RunEnded`` time.

One :class:`~testerkit.data.backends._event_accumulator.EventAccumulator`
per active ``run_id`` accumulates events until either:

* The daemon's dispatch handler sees ``RunEnded`` (real, or
  synthesized by the orphan sweep). It writes the canonical
  parquet via :func:`~testerkit.data.backends.parquet.materialize_run_to_parquet`,
  ingests into ``runs_materialized`` / ``steps_materialized`` /
  ``measurements_materialized``, then emits ``RunMaterialized``
  to the events bus. Receipt of ``RunMaterialized`` evicts the
  pool entry.
* The orphan sweep detects a dead producer (pid no longer
  exists) or wall-clock timeout, synthesizes a
  ``RunEnded(outcome="aborted")`` event into the events bus.
  The synthetic event flows through the same dispatch path
  above — same materialize → emit → evict sequence.

The pool is the runs daemon's "head block" in the
Prometheus / LSM-tree / materialized-view pattern: in-memory
projection of recent events, regenerable from the events
daemon's IPC log via replay on daemon respawn.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, NamedTuple

import pyarrow as pa

from testerkit.data.backends._event_accumulator import EventAccumulator
from testerkit.data.events import (
    InstrumentConnected,
    InstrumentReserved,
    MeasurementRecorded,
    OutputRecorded,
    RunEnded,
    RunMaterialized,
    RunStarted,
    SessionEnded,
    SessionStarted,
    StepEnded,
    StepsDiscovered,
    StepStarted,
    VectorEnded,
    VectorStarted,
)

logger = logging.getLogger(__name__)


class OpenRun(NamedTuple):
    """One open run as seen by the orphan sweep: its accumulator plus the
    producer identity (pid + host + uuid) and the source-time inactivity clock.

    ``session_open`` is whether this daemon saw the session start and not end. When it did
    not, the pid may belong to another process by now: a dead one still settles that the
    producer is gone, a live one settles nothing."""

    run_id: str
    acc: EventAccumulator
    pid: int | None
    station_hostname: str | None
    process_uuid: str | None
    last_event_at: datetime | None
    session_open: bool = True


class OverlayDelta(NamedTuple):
    """What changed in the pool since the last drain, for the live tables.

    Clear every run in ``touched``, then insert the rows. A run in ``paths`` had only those
    step paths change: clear its run row and those paths' step and measurement rows, and
    leave its other rows. A run that is gone has no rows here, so clearing removes it."""

    touched: set[str]
    paths: dict[str, set[str]]
    run_rows: list[dict[str, Any]]
    step_rows: list[dict[str, Any]]
    meas_rows: list[dict[str, Any]]


# Map ``event_type`` strings to Pydantic event classes for dict→typed
# conversion. The runs daemon receives events as dicts from the
# events daemon over Flight; the accumulator works with typed events.
_EVENT_CLASSES: dict[str, type] = {
    "session.started": SessionStarted,
    "session.ended": SessionEnded,
    "run.started": RunStarted,
    "run.ended": RunEnded,
    "run.materialized": RunMaterialized,
    "steps.discovered": StepsDiscovered,
    "step.started": StepStarted,
    "step.ended": StepEnded,
    "measurement.recorded": MeasurementRecorded,
    "output.recorded": OutputRecorded,
    "vector.started": VectorStarted,
    "vector.ended": VectorEnded,
    "instrument.connected": InstrumentConnected,
    "instrument.reserved": InstrumentReserved,
}


def typed_from_dict(evt_dict: dict[str, Any]) -> Any | None:
    """Convert one raw event dict (from the events subscription or an
    ``EventStore.events`` query) into its typed Pydantic event, or ``None`` if the
    type is unknown or the payload doesn't validate. Shared by the live dispatch
    path and the orphan sweep's re-hydrate replay so both parse identically."""
    et = evt_dict.get("event_type")
    cls = _EVENT_CLASSES.get(str(et) if et else "")
    if cls is None:
        return None
    try:
        return cls.model_validate(evt_dict)
    except Exception as exc:  # noqa: BLE001 — a bad event must not kill the caller
        logger.debug("Skipping unparseable event %s: %s", et, exc)
        return None


class AccumulatorPool:
    """Thread-safe pool of per-run :class:`EventAccumulator` instances.

    All public methods are safe to call from the events-subscription
    watcher thread (which feeds events) and from the Flight server
    threads (which read snapshots) concurrently.
    """

    def __init__(
        self, accumulator_factory: Callable[[], EventAccumulator] = EventAccumulator
    ) -> None:
        # ``accumulator_factory`` lets a consumer fold into an EventAccumulator subclass
        # (the live pusher's partition-indexing one); every other pool uses the base.
        self._accumulator_factory = accumulator_factory
        self._lock = threading.RLock()
        self._accs: dict[str, EventAccumulator] = {}  # run_id → accumulator
        # Producer pid per session_id, captured from SessionStarted and cleared
        # on SessionEnded. The RUN orphan sweep resolves a run back to its
        # producer pid through this (pid-death force-closes a run).
        self._session_pid: dict[str, int] = {}
        # Producer host + process uuid per session_id, captured from
        # SessionStarted alongside the pid. The orphan sweep applies pid
        # liveness ONLY when the producer host == this daemon's host (a
        # replicated session from another bench has a foreign, meaningless
        # pid here); the uuid pairs with the pid to disambiguate a recycled pid.
        self._session_host: dict[str, str] = {}
        self._session_uuid: dict[str, str] = {}
        # Most recent event's source timestamp (occurred_at) per run_id — the
        # inactivity clock for the orphan sweep. Uses occurred_at, not receive
        # time, so replay-on-attach doesn't re-stamp old runs to "now" and so a
        # forwarded run's inactivity is measured at its source.
        self._last_event_at: dict[str, datetime] = {}
        # session_id per run_id, so the orphan sweep can resolve a
        # run_id back to its producer pid.
        self._run_session: dict[str, str] = {}
        # Monotonic generation counter — bumped under ``_lock`` on every
        # state change (dispatch / evict). The overlay-sync thread uses it
        # only as a cheap "has anything changed?" wake/idle signal.
        self._generation = 0
        # Per-run delta since the last ``take_delta`` drain. The overlay is
        # maintained incrementally by ONE background sync thread off the
        # read path (no per-query refresh): ``dispatch`` dirties a run,
        # ``evict`` evicts it. The sync thread drains this and rewrites only
        # the rows of the steps that changed — not the pool, nor a whole run.
        # A run maps to its changed step paths, or ``None`` for all of it.
        self._dirty: dict[str, set[str] | None] = {}
        self._evicted: set[str] = set()
        # The ids of the events each run has: replay, live push and a re-read index can all
        # deliver one event, and it counts once.
        self._seen: dict[str, set[str]] = {}
        # Runs kept out of the live view: one that could not be saved is not shown while it
        # is tried again.
        self._hidden: set[str] = set()

    # ------------------------------------------------------------------
    # Write path — fed by the events-daemon subscription
    # ------------------------------------------------------------------

    def dispatch(self, evt_dict: dict[str, Any]) -> None:
        """Route one event (dict from the events daemon) into the pool.

        ``SessionStarted`` is captured for pid tracking but not
        routed to a per-run accumulator (it has no ``run_id``).
        Run-bearing events route into the accumulator keyed by
        ``run_id``, creating it on first sight.
        """
        typed = typed_from_dict(evt_dict)
        if typed is None:
            return

        if isinstance(typed, SessionStarted):
            session_id = str(typed.session_id) if typed.session_id else None
            if session_id and typed.pid:
                with self._lock:
                    self._session_pid[session_id] = typed.pid
                    if typed.station_hostname:
                        self._session_host[session_id] = typed.station_hostname
                    if typed.process_uuid:
                        self._session_uuid[session_id] = typed.process_uuid
            return

        if isinstance(typed, SessionEnded):
            # A cleanly-ended session is no longer open — drop it so the orphan
            # sweep can't self-heal (re-emit SessionEnded for) it.
            session_id = str(typed.session_id) if typed.session_id else None
            if session_id:
                self.mark_session_ended(session_id)
            return

        if isinstance(typed, RunMaterialized):
            # Materialization signal — handled by the daemon's _on_event
            # wrapper (it evicts the pool entry). Don't route into an
            # accumulator: there's nothing for the accumulator to absorb,
            # and creating one on first sight would leak state for a run
            # that just finished.
            return

        run_id = str(getattr(typed, "run_id", None) or "")
        if not run_id:
            return
        session_id = str(getattr(typed, "session_id", None) or "")
        with self._lock:
            acc = self._accs.get(run_id)
            if acc is None:
                acc = self._accs[run_id] = self._accumulator_factory()
            if event_id := evt_dict.get("id"):
                seen = self._seen.setdefault(run_id, set())
                if str(event_id) in seen:
                    return
                seen.add(str(event_id))
            acc.on_event(typed)
            # Source timestamp, not receive time: a replayed backlog on attach
            # must not re-stamp old runs as freshly active, and a forwarded run's
            # inactivity belongs to its source clock, not this daemon's.
            self._last_event_at[run_id] = typed.occurred_at or datetime.now(UTC)
            if session_id:
                self._run_session[run_id] = session_id
            # Mark this run dirty + bump generation under the same lock as
            # the state change, so the sync thread's next drain snapshots
            # this event. Atomic with the dispatch.
            changed = acc.paths_changed_by(typed)
            known = self._dirty.get(run_id, set())
            self._dirty[run_id] = None if changed is None or known is None else known | changed
            self._generation += 1

    # ------------------------------------------------------------------
    # Read path — snapshot for the runs daemon's UNION views
    # ------------------------------------------------------------------

    def snapshot_run_rows(self) -> list[dict[str, Any]]:
        """Return one run row per active accumulator (None entries dropped)."""
        with self._lock:
            return [r for a in self._accs.values() if (r := a.snapshot_run_row())]

    def snapshot_step_rows(self) -> list[dict[str, Any]]:
        """Flatten step rows from every active accumulator."""
        with self._lock:
            return [r for a in self._accs.values() for r in a.snapshot_step_rows()]

    def snapshot_measurement_rows(self) -> list[dict[str, Any]]:
        """Flatten measurement rows from every active accumulator."""
        with self._lock:
            return [r for a in self._accs.values() for r in a.snapshot_measurement_rows()]

    # ------------------------------------------------------------------
    # Orphan sweep + lifecycle
    # ------------------------------------------------------------------

    def open_runs(self) -> list[OpenRun]:
        """Return an :class:`OpenRun` per open run (``RunStarted`` seen,
        ``RunEnded`` not). The orphan sweep iterates this and decides per-entry
        whether to finalize. Carries the producer host + uuid so the sweep can
        gate pid liveness on locality."""
        out: list[OpenRun] = []
        with self._lock:
            for run_id, acc in self._accs.items():
                if not acc._run_started or acc._run_ended is not None:
                    continue
                session_id = self._run_session.get(run_id)
                # The run's own process: a site's run is not the session owner's.
                started, sid = acc._run_started, session_id or ""
                pid = started.pid or self._session_pid.get(sid)
                host = started.station_hostname or self._session_host.get(sid)
                uuid = self._session_uuid.get(sid)
                last = self._last_event_at.get(run_id)
                out.append(OpenRun(run_id, acc, pid, host, uuid, last, sid in self._session_pid))
        return out

    def mark_session_ended(self, session_id: str) -> None:
        """Forget a session's producer identity (on SessionEnded). Keeps the run
        sweep's pid/host/uuid maps from carrying a closed session's producer."""
        with self._lock:
            self._session_pid.pop(session_id, None)
            self._session_host.pop(session_id, None)
            self._session_uuid.pop(session_id, None)

    def evict(self, run_id: str) -> EventAccumulator | None:
        """Drop the accumulator for ``run_id`` and return it (or ``None``)."""
        with self._lock:
            self._last_event_at.pop(run_id, None)
            self._run_session.pop(run_id, None)
            self._seen.pop(run_id, None)
            acc = self._accs.pop(run_id, None)
            if acc is not None:
                # Evicted runs must have their overlay rows removed; drop
                # any pending dirty mark (the run is gone, not changed).
                self._dirty.pop(run_id, None)
                self._evicted.add(run_id)
                self._generation += 1
            return acc

    def hide(self, run_id: str) -> None:
        """Keep ``run_id`` out of the live view until :meth:`unhide`."""
        with self._lock:
            self._hidden.add(run_id)
            if run_id in self._accs:
                self._dirty[run_id] = None
                self._generation += 1

    def unhide(self, run_id: str) -> None:
        """Let ``run_id`` be shown again from its next change."""
        if run_id not in self._hidden:
            return  # without waiting for the lock: a drain of a large run holds it for long
        with self._lock:
            self._hidden.discard(run_id)

    def mark_changed(self, run_ids: set[str]) -> None:
        """Have the next drain rebuild ``run_ids`` whole (a drained delta was not applied)."""
        with self._lock:
            self._dirty.update(dict.fromkeys(run_ids))
            self._generation += 1

    def take_delta(self) -> OverlayDelta | None:
        """Drain the delta since the last call; ``None`` if nothing changed.

        Snapshot + clear happen under the pool lock, so a run that changes
        after the drain is simply re-dirtied for the next drain — never lost.
        The overlay-sync thread is the sole caller; queries never refresh.
        """
        with self._lock:
            if not self._dirty and not self._evicted:
                return None
            dirty = self._dirty
            evicted = self._evicted
            self._dirty = {}
            self._evicted = set()
            paths: dict[str, set[str]] = {}
            run_rows: list[dict[str, Any]] = []
            step_rows: list[dict[str, Any]] = []
            meas_rows: list[dict[str, Any]] = []
            for rid, changed in dirty.items():
                acc = self._accs.get(rid)
                if acc is None or rid in self._hidden:
                    evicted.add(rid)  # vanished between dispatch and drain, or not shown
                    continue
                if rr := acc.snapshot_run_row():
                    run_rows.append(rr)
                if changed is None:
                    step_rows.extend(acc.snapshot_step_rows())
                    meas_rows.extend(acc.snapshot_measurement_rows())
                    continue
                paths[rid] = changed
                if changed:
                    steps, measurements = acc.snapshot_rows_of(changed)
                    step_rows.extend(steps)
                    meas_rows.extend(measurements)
            return OverlayDelta(dirty.keys() | evicted, paths, run_rows, step_rows, meas_rows)

    def take_dirty(self) -> tuple[set[str], set[str]]:
        """Drain the dirty / evicted run-id sets, WITHOUT building snapshot rows.

        Returns ``(dirty, evicted)``: ``dirty`` are still-present runs that
        changed since the last drain; ``evicted`` are runs removed from the pool
        (a run that vanished between dispatch and drain moves to ``evicted``).
        Both are empty when nothing changed.

        Same single-caller contract as :meth:`take_delta` — the drain empties the
        sets, so a pool has ONE draining consumer. The live pusher (docs/41 §3.1)
        owns its own pool and is the sole caller of ``take_dirty`` on it; it
        projects only the runs it needs, so the wide ``snapshot_*`` rows
        ``take_delta`` builds would just be thrown away.
        """
        with self._lock:
            dirty = set(self._dirty)
            evicted = self._evicted
            self._dirty = {}
            self._evicted = set()
            for rid in [r for r in dirty if r not in self._accs]:
                dirty.discard(rid)
                evicted.add(rid)
            return dirty, evicted

    def generation(self) -> int:
        """Current monotonic generation — bumps on every pool state change.

        A cheap read for the lock-free fast path of the inflight refresh:
        compare against the last-refreshed value and skip the snapshot
        build entirely when nothing has changed.
        """
        return self._generation

    def has(self, run_id: str) -> bool:
        """Whether the pool currently holds an accumulator for ``run_id``."""
        with self._lock:
            return run_id in self._accs

    def get(self, run_id: str) -> EventAccumulator | None:
        """Return the accumulator for ``run_id`` without removing it."""
        with self._lock:
            return self._accs.get(run_id)


# ---------------------------------------------------------------------------
# Inflight Arrow schemas — mirror ``runs_materialized`` / ``steps_materialized``
# ---------------------------------------------------------------------------
#
# Describe the shape of the per-query Arrow snapshots that back the
# ``inflight_runs`` / ``inflight_steps`` relations the UNION views
# reference. Registered on the DuckDB connection via ``conn.register()``
# (read-only metadata — no WAL write, no lock contention with the
# ingest thread). A pre-query hook that wrote DELETE+INSERT to TEMP
# tables previously serialized every read behind any concurrent
# ingest write, wedging the daemon at ~60 % CPU on lock-wait.
#
# Outcome here is plain VARCHAR — the materialized side carries the
# strict ``outcome_kind`` ENUM but DuckDB's ``UNION ALL`` permits
# string ↔ enum coercion at read time. Pool snapshots only emit
# strings already in the canonical Outcome enum (validated when
# the accumulator builds the row).
INFLIGHT_RUNS_SCHEMA = pa.schema(
    [
        ("run_id", pa.string()),
        ("file_path", pa.string()),
        ("session_id", pa.string()),
        ("site_index", pa.int64()),
        ("site_name", pa.string()),
        ("uut_serial_number", pa.string()),
        ("uut_part_number", pa.string()),
        ("uut_revision", pa.string()),
        ("uut_lot_number", pa.string()),
        ("uut_identity_source", pa.string()),
        ("station_definition", pa.string()),
        ("station_name", pa.string()),
        ("station_hostname", pa.string()),
        ("station_serial_number", pa.string()),
        ("station_manufacturer", pa.string()),
        ("station_model", pa.string()),
        ("station_utc_offset_minutes", pa.int32()),
        ("station_timezone", pa.string()),
        ("machine_id", pa.string()),
        ("config_hash", pa.string()),
        ("run_config_uri", pa.string()),
        ("station_location", pa.string()),
        ("fixture_definition", pa.string()),
        ("fixture_serial_number", pa.string()),
        ("fixture_manufacturer", pa.string()),
        ("fixture_model", pa.string()),
        ("outcome", pa.string()),
        ("message", pa.string()),
        ("started_at", pa.timestamp("us", tz="UTC")),
        ("ended_at", pa.timestamp("us", tz="UTC")),
        ("num_measurements", pa.int32()),
        ("num_steps", pa.int32()),
        ("test_phase", pa.string()),
        ("run_rehearsal", pa.bool_()),
        ("sequence_id", pa.string()),
        ("profile_id", pa.string()),
        ("part_definition", pa.string()),
        ("part_name", pa.string()),
        ("part_revision", pa.string()),
        ("operator_id", pa.string()),
        ("operator_name", pa.string()),
        ("project_name", pa.string()),
        ("git_commit", pa.string()),
        ("git_branch", pa.string()),
        ("git_remote", pa.string()),
    ]
)

INFLIGHT_STEPS_SCHEMA = pa.schema(
    [
        ("run_id", pa.string()),
        ("step_index", pa.int32()),
        ("file_path", pa.string()),
        ("session_id", pa.string()),
        ("site_index", pa.int64()),
        ("site_name", pa.string()),
        ("step_name", pa.string()),
        ("step_path", pa.string()),
        ("vector_index", pa.int64()),
        ("vector_outer_index", pa.int64()),
        # The vector's OWN 0-based retry (NULL on a logical-step row). Part of
        # the ``vectors_materialized`` grain key (full snowflake, 0.3.1
        # phase 6), so the overlay must carry it too or a live retried vector
        # can't be matched 1:1 against its finalized row.
        ("vector_retry", pa.int64()),
        ("outcome", pa.string()),
        ("message", pa.string()),
        ("started_at", pa.timestamp("us", tz="UTC")),
        ("ended_at", pa.timestamp("us", tz="UTC")),
        ("duration_seconds", pa.float64()),
        ("step_retry", pa.int64()),
        ("measurement_count", pa.int32()),
        ("markers", pa.string()),
        ("step_type", pa.string()),
        ("step_section", pa.string()),
        ("step_target", pa.string()),
        ("uut_serial_number", pa.string()),
        ("station_definition", pa.string()),
        # Two unprefixed maps — replaces the old merged, ``in_``/``out_``-
        # prefixed ``dynamic_attrs`` MAP (projection-normalization, 0.3.1).
        # The overlay has no long-EAV table to join against for live rows, so
        # it keeps building these directly from the accumulator's in-memory
        # dicts (cheap, no join) — see ``_event_accumulator._pack_io_maps``.
        ("inputs_map", pa.map_(pa.string(), pa.string())),
        ("outputs_map", pa.map_(pa.string(), pa.string())),
    ]
)

INFLIGHT_MEASUREMENTS_SCHEMA = pa.schema(
    [
        ("run_id", pa.string()),
        ("session_id", pa.string()),
        ("site_index", pa.int64()),
        ("site_name", pa.string()),
        ("run_started_at", pa.timestamp("us", tz="UTC")),
        ("run_ended_at", pa.timestamp("us", tz="UTC")),
        ("run_outcome", pa.string()),
        ("uut_serial_number", pa.string()),
        ("uut_part_number", pa.string()),
        ("uut_revision", pa.string()),
        ("uut_lot_number", pa.string()),
        ("uut_identity_source", pa.string()),
        ("part_definition", pa.string()),
        ("part_name", pa.string()),
        ("part_revision", pa.string()),
        ("station_definition", pa.string()),
        ("station_name", pa.string()),
        ("station_hostname", pa.string()),
        ("station_serial_number", pa.string()),
        ("station_manufacturer", pa.string()),
        ("station_model", pa.string()),
        ("station_utc_offset_minutes", pa.int32()),
        ("station_timezone", pa.string()),
        ("station_location", pa.string()),
        ("fixture_definition", pa.string()),
        ("fixture_serial_number", pa.string()),
        ("fixture_manufacturer", pa.string()),
        ("fixture_model", pa.string()),
        ("test_phase", pa.string()),
        ("run_rehearsal", pa.bool_()),
        ("sequence_id", pa.string()),
        ("profile_id", pa.string()),
        ("project_name", pa.string()),
        ("operator_id", pa.string()),
        ("operator_name", pa.string()),
        ("git_commit", pa.string()),
        ("git_branch", pa.string()),
        ("git_remote", pa.string()),
        ("python_version", pa.string()),
        ("testerkit_version", pa.string()),
        ("env_fingerprint", pa.string()),
        ("step_name", pa.string()),
        ("step_index", pa.int32()),
        ("step_path", pa.string()),
        ("step_target", pa.string()),
        # Enclosing-step retry — a coordinate on measurements_materialized
        # (full snowflake, 0.3.1); carried so a live measurement matches its
        # finalized row and the ``measurements`` view exposes it on both sides.
        ("step_retry", pa.int64()),
        ("step_section", pa.string()),
        ("step_outcome", pa.string()),
        ("step_started_at", pa.timestamp("us", tz="UTC")),
        ("step_ended_at", pa.timestamp("us", tz="UTC")),
        ("vector_index", pa.int64()),
        ("vector_outer_index", pa.int64()),
        ("vector_retry", pa.int64()),
        ("vector_outcome", pa.string()),
        ("measurement_name", pa.string()),
        ("measurement_value", pa.float64()),
        ("measurement_outcome", pa.string()),
        ("measurement_unit", pa.string()),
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
        # Two unprefixed maps — see INFLIGHT_STEPS_SCHEMA above.
        ("inputs_map", pa.map_(pa.string(), pa.string())),
        ("outputs_map", pa.map_(pa.string(), pa.string())),
    ]
)

# Allocated once at module load. ``conn.register()`` with these keeps
# the UNION views resolvable when the pool is empty (the common case
# at idle).
EMPTY_INFLIGHT_RUNS = pa.Table.from_pylist([], schema=INFLIGHT_RUNS_SCHEMA)
EMPTY_INFLIGHT_STEPS = pa.Table.from_pylist([], schema=INFLIGHT_STEPS_SCHEMA)
EMPTY_INFLIGHT_MEASUREMENTS = pa.Table.from_pylist([], schema=INFLIGHT_MEASUREMENTS_SCHEMA)
