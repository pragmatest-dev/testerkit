"""Incremental projection of an executing run to live docs (docs/41 §3.1, M6).

Re-projecting the whole run on every push costs O(run) (~1.4 s for a 5,000-vector
sweep). This module projects only what changed since the last push:

* the live pusher's :class:`PartitionedAccumulator` reports which *partitions* are
  dirty — a step path's step-scope part (step rows, step-scope measurements) or one
  bucket of its sweep (``vector_bucket_width`` sweep points, default 16);
* each dirty partition is projected by the SAME row builders the at-rest projection
  uses (``_build_unified_rows_from_acc`` over ``PartitionedAccumulator.partition``), and
  the SAME ``read_models.run_detail`` SQL — one call for all dirty partitions;
* the result is cached per partition as P3 rows, split to live docs with their content
  hashes, so the diff against what was sent is O(docs) dict lookups.

Three values are run-wide and cannot come out of a per-partition SQL run; they are
fixed up here and pinned to the whole-run projection by the parity tests
(``tests/test_data/test_live_projection.py``):

* ``index`` on measurement / IO rows — the run-wide per-name dense rank of
  ``(step_index, step_path, vector_index)`` (``measurement_projection.
  _occurrence_index_expr``);
* a step's ``measurement_count`` — its own plus its vectors' (across all buckets);
* the run's ``num_steps`` / ``num_measurements``.
"""

from __future__ import annotations

from bisect import bisect_left
from typing import Any

import duckdb
from pydantic import BaseModel, ConfigDict, Field

from testerkit.data.backends._event_accumulator import (
    EventAccumulator,
    Node,
    _vector_key,
)
from testerkit.data.backends.parquet import (
    _build_run_row_from_acc,
    _build_step_row_from_acc,
    _build_unified_rows_from_acc,
)
from testerkit.data.events import (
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
from testerkit.data.live_rows import (
    DEFAULT_VECTOR_BUCKET_WIDTH,
    HARD_DOC_BYTES,
    LiveDoc,
    LiveHeader,
    content_hash,
    doc_replaces,
    estimate_doc_size,
    header_for,
    step_doc,
    step_sort_key,
    to_live_docs,
)
from testerkit.data.models import Outcome
from testerkit.data.read_models import (
    InputRow,
    MeasurementRow,
    OutputRow,
    RunDetail,
    RunDetailParts,
    RunRow,
    StepRow,
    VectorRow,
    detail_from_parts,
    run_detail_parts,
)
from testerkit.data.schemas import _build_write_schema, table_from_rows

PartKey = tuple[str, int | None]
GHOST: PartKey = ("", -2)
"""The never-ran (planned but not executed) step rows — not tied to one step path."""

_Rank = tuple[int, str, int]
_StepKey = tuple[str, str, int, int | None]
_EntryKey = tuple[tuple[str, Any], ...]


class PartitionedAccumulator(EventAccumulator):
    """An :class:`EventAccumulator` that also indexes its events by partition, for the
    live pusher only (docs/41 §3.1): the events of each step path, split by sweep-point
    bucket of ``vector_bucket_width`` points, so one push re-projects only the partitions
    that changed (see :meth:`partition`). The bucket width is the live chunk-doc layout,
    a live setting (``--live-vector-bucket-width``); the local accumulator knows nothing
    of it. Every event is folded exactly as the base class folds it; the index is extra
    bookkeeping that nothing in the base class reads."""

    def __init__(self, vector_bucket_width: int = DEFAULT_VECTOR_BUCKET_WIDTH) -> None:
        super().__init__()
        if vector_bucket_width < 1:
            raise ValueError(f"vector_bucket_width must be >= 1, got {vector_bucket_width}")
        self.vector_bucket_width = vector_bucket_width
        self._known_paths: set[str] = set()
        self._path_step_events: dict[str, list[Any]] = {}
        self._vec_events_by_part: dict[tuple[str, int], list[Any]] = {}
        self._meas_by_pos: dict[tuple[str, int | None, int | None], list[tuple[int, Any]]] = {}
        self._pos_by_bucket: dict[tuple[str, int], set[tuple[int | None, int]]] = {}
        self._looped_pos: dict[str, set[tuple[int | None, int]]] = {}
        self._executed: set[tuple[Node, int | None, int]] = set()
        self._unlooped_pos: dict[str, set[tuple[int | None, int | None]]] = {}
        self._obs_by_pos: dict[tuple[str, int | None], list[Any]] = {}
        self._event_seq = 0
        self._dirty_parts: set[tuple[str, int | None]] = set()
        self._dirty_ghosts = False
        self._dirty_run = False
        self._placeholders: dict[tuple[str, int | None], list[dict[str, Any]]] = {}

    def on_event(self, event: Any) -> None:
        """Fold ``event`` into the base state, then into the partition index."""
        super().on_event(event)
        if isinstance(event, (RunStarted, RunEnded)):
            self._dirty_run = True
            if isinstance(event, RunEnded):
                # A never-ran record says why once the run has ended.
                self._dirty_ghosts = True
                if event.outcome == Outcome.ABORTED:
                    # What was still running now reads aborted.
                    self._dirty_parts.update((p, None) for p in self._known_paths)
                    self._dirty_parts.update(self._vec_events_by_part)
        elif isinstance(event, StepsDiscovered):
            self._dirty_ghosts = True
            self._dirty_parts.update((p, None) for p in self._known_paths)
        elif isinstance(event, (StepStarted, StepEnded)):
            self._index_step_event(event.step_path or event.step_name or "", event)
        elif isinstance(event, (VectorStarted, VectorEnded)):
            self._index_vector_event(event)
        elif isinstance(event, MeasurementRecorded):
            self._index_measurement(event)
        elif isinstance(event, OutputRecorded):
            if event.level == "run":  # the run record's, not its emitting step's
                self._dirty_run = True
                return
            path = event.step_path or event.step_name or ""
            self._known_paths.add(path)
            self._obs_by_pos.setdefault((path, event.vector_index), []).append(event)
            self._dirty_parts.add((path, None))

    def _bucket_of(self, vector_index: int) -> int:
        return vector_index // self.vector_bucket_width

    def _index_step_event(self, path: str, event: Any) -> None:
        self._known_paths.add(path)
        self._path_step_events.setdefault(path, []).append(event)
        self._dirty_parts.add((path, None))
        self._dirty_ghosts = True

    def _index_vector_event(self, event: Any) -> None:
        node, voi, vi, _ = _vector_key(self.node_of(event), event)
        path = node[0]
        self._executed.add((node, voi, vi))
        bucket = self._bucket_of(vi)
        self._known_paths.add(path)
        self._vec_events_by_part.setdefault((path, bucket), []).append(event)
        self._looped_pos.setdefault(path, set()).add((voi, vi))
        self._dirty_parts.add((path, bucket))
        unlooped = self._unlooped_pos.get(path, set())
        if (voi, vi) in unlooped:
            # the point's measurements were step-scope until now: they move buckets
            unlooped.discard((voi, vi))
            self._dirty_parts.add((path, None))
        self._dirty_ghosts = True

    def _index_measurement(self, event: Any) -> None:
        path = event.step_path or event.step_name or ""
        voi = getattr(event, "vector_outer_index", None)
        vi = event.vector_index
        self._known_paths.add(path)
        self._event_seq += 1
        self._meas_by_pos.setdefault((path, voi, vi), []).append((self._event_seq, event))
        if vi is not None:
            self._pos_by_bucket.setdefault((path, self._bucket_of(vi)), set()).add((voi, vi))
            self._dirty_parts.add((path, self._bucket_of(vi)))
        if vi is None or (voi, vi) not in self._looped_pos.get(path, ()):
            self._unlooped_pos.setdefault(path, set()).add((voi, vi))
            self._dirty_parts.add((path, None))  # a step-scope measurement

    def take_dirty_parts(self) -> tuple[set[tuple[str, int | None]], bool, bool]:
        """Drain ``(partitions, ghosts_dirty, run_dirty)`` changed since the last call.

        A partition is ``(step_path, None)`` for the step-scope part of a step path
        (its step rows and step-scope measurements) or ``(step_path, bucket)`` for the
        vector rows and measurements of sweep points ``bucket * width`` through
        ``bucket * width + width - 1``. ``ghosts_dirty``: never-ran rows may have
        changed; ``run_dirty``: the run row may have. Single consumer, like the pool's
        ``take_dirty``."""
        if self._run_started is None:  # nothing to project yet: keep the marks
            return set(), False, False
        parts, ghosts, run = self._dirty_parts, self._dirty_ghosts, self._dirty_run
        self._dirty_parts, self._dirty_ghosts, self._dirty_run = set(), False, False
        if ghosts:
            # A never-ran sweep point sits in the bucket of its vector index: a bucket whose
            # placeholders changed (a point started, the run ended) is re-projected.
            placeholders = self.placeholder_vectors()
            for part in placeholders.keys() | self._placeholders.keys():
                if placeholders.get(part) != self._placeholders.get(part):
                    parts.add(part)
            self._placeholders = placeholders
        return parts, ghosts, run

    def _blank_like(self) -> EventAccumulator:
        sub = EventAccumulator()
        sub._run_started = self._run_started
        # Every row of a run carries the run's message (a run-level column), so a partition's
        # rows must agree with the run row on it.
        sub._run_ended = self._run_ended
        sub._markers_by_step = self._markers_by_step
        sub._shared_paths = self._shared_paths
        sub._target_at = self._target_at
        return sub

    def partition(self, path: str, bucket: int | None) -> EventAccumulator:
        """A sub-accumulator holding exactly one partition's events, so the SAME row
        builders that project a whole run project just this part (docs/41 §3.1).

        ``bucket=None``: the path's step events, its step-scope measurements (those
        with no in-body vector) and its step-level observations. ``bucket=b``: the
        path's step events (context) plus the vectors of the bucket's sweep points and
        the measurements recorded in them."""
        sub = self._blank_like()
        for event in self._path_step_events.get(path, ()):
            sub.on_event(event)
        if bucket is None:
            positions = self._unlooped_pos.get(path, set())
            step_vois = {k[2] for k in self._step_starts if k[0][0] == path}
            for vi in {None} | step_vois:
                for event in self._obs_by_pos.get((path, vi), ()):
                    sub.on_event(event)
        else:
            for event in self._vec_events_by_part.get((path, bucket), ()):
                sub.on_event(event)
            sub._injected_vector_entries = self._placeholders.get((path, bucket), [])
            looped = self._looped_pos.get(path, set())
            positions = {p for p in self._pos_by_bucket.get((path, bucket), ()) if p in looped}
        events = [e for voi, vi in positions for e in self._meas_by_pos.get((path, voi, vi), ())]
        for _, event in sorted(events, key=lambda pair: pair[0]):
            sub.on_event(event)
        return sub

    def ghost_entries(self) -> list[dict[str, Any]]:
        """The never-ran step entries (collected items that did not execute), built by
        the same step-manifest builder so their ``index`` (the manifest position)
        matches a whole-run build. ``[]`` when no items were discovered."""
        if not self._collected_items:
            return []
        sub = self._blank_like()
        for events in self._path_step_events.values():
            for event in events:
                sub.on_event(event)
        unlooped = [
            e
            for path, positions in self._unlooped_pos.items()
            for voi, vi in positions
            for e in self._meas_by_pos.get((path, voi, vi), ())
        ]
        for _, event in sorted(unlooped, key=lambda pair: pair[0]):
            sub.on_event(event)
        executed = len(sub._build_step_results_from_events())
        sub._collected_items = self._collected_items
        sub._run_ended = self._run_ended
        return sub._build_step_results_from_events()[executed:]

    def placeholder_vectors(self) -> dict[PartKey, list[dict[str, Any]]]:
        """The never-ran sweep points (planned, not executed) by partition, built by the
        SAME function as the whole-run projection (``vector_placeholders``), from the plan
        and the vectors executed anywhere in the run. ``{}`` when no items were discovered."""
        if not self._collected_items:
            return {}
        sub = self._blank_like()
        for events in self._path_step_events.values():
            for event in events:
                sub.on_event(event)
        sub._collected_items = self._collected_items
        sub._run_ended = self._run_ended
        executed = self._executed
        out: dict[PartKey, list[dict[str, Any]]] = {}
        for entry in sub.vector_placeholders(executed):
            part = (entry["step_path"], self._bucket_of(entry["vector_index"]))
            out.setdefault(part, []).append(entry)
        return out


def _ended_params(acc: EventAccumulator) -> tuple[Any, str | None]:
    """``(run_ended_at, run_outcome)`` for the builders: both ``None`` while the run is
    open; once ended, its ``RunEnded`` time and outcome (``aborted`` when the event
    carries none, as the materializer does)."""
    ended_at = acc.run_ended_at
    return ended_at, ((acc.run_outcome or "aborted") if ended_at is not None else None)


def _table(rows: list[dict[str, Any]]) -> Any:
    return table_from_rows(rows, _build_write_schema(rows))


def project_run(
    acc: EventAccumulator, *, con: duckdb.DuckDBPyConnection | None = None
) -> RunDetail | None:
    """Project the WHOLE run to the P3 ``run_detail`` shapes — the same calls that
    produce the run Parquet and the server's ``/detail``, with the in-flight builder
    mode (docs/41 §3.1). ``None`` before ``RunStarted``. O(run): the reference the
    incremental :class:`LiveRunProjection` is tested against. ``con``: as in
    :meth:`LiveRunProjection.refresh`."""
    ended_at, outcome = _ended_params(acc)
    rows = _build_unified_rows_from_acc(acc, ended_at, outcome)
    return detail_from_parts(run_detail_parts(_table(rows), con=con)) if rows else None


class _PartRows(BaseModel):
    """One partition's cached P3 rows."""

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    steps: list[StepRow] = Field(default_factory=list)
    vectors: list[VectorRow] = Field(default_factory=list)
    measurements: list[MeasurementRow] = Field(default_factory=list)
    inputs: list[InputRow] = Field(default_factory=list)
    outputs: list[OutputRow] = Field(default_factory=list)


def _step_key(row: StepRow | VectorRow) -> _StepKey:
    return (
        row.step_path or "",
        row.step_target or "",
        row.step_retry or 0,
        row.vector_outer_index,
    )


def _freeze(value: Any) -> Any:
    if isinstance(value, dict):
        return tuple(sorted((k, _freeze(v)) for k, v in value.items()))
    if isinstance(value, list):
        return tuple(_freeze(v) for v in value)
    return value


def _entry_key(entry: dict[str, Any]) -> _EntryKey:
    """A never-ran entry's cache key: the WHOLE entry except ``index`` (the one value that
    moves as items start), so entries with an empty or duplicate ``step_target`` cannot collide."""
    return tuple((k, _freeze(v)) for k, v in entry.items() if k != "index")


class _GhostTemplate(BaseModel):
    """One never-ran entry's projected :class:`StepRow` (at the ``step_index`` it was
    built with) and the step attempt (= doc id) it belongs to."""

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    row: StepRow
    group: _StepKey


def _part_of(path: str | None, vector_index: int | None, width: int) -> PartKey:
    return (path or "", None if vector_index is None else vector_index // width)


class LiveRunProjection:
    """Per-run incremental projection: :meth:`refresh` folds the accumulator's changes
    in, then :attr:`header`, :attr:`docs` and :attr:`hashes` describe the run now."""

    def __init__(self, vector_bucket_width: int = DEFAULT_VECTOR_BUCKET_WIDTH) -> None:
        self._width = vector_bucket_width
        self._rows: dict[PartKey, _PartRows] = {}
        self._docs: dict[PartKey, dict[str, LiveDoc]] = {}
        self._hashes: dict[PartKey, dict[str, str]] = {}
        self._truncated: set[PartKey] = set()
        self._vec_counts: dict[_StepKey, dict[int, int]] = {}
        self._ranks: dict[tuple[str, str | None], list[_Rank]] = {}
        self._pos_count: dict[tuple[tuple[str, str | None], _Rank], int] = {}
        self._ghost: list[dict[str, Any]] = []
        self._ghost_cache: dict[_EntryKey, _GhostTemplate] = {}
        self._ghost_count = 0
        self._ghost_survivors: list[StepRow] = []
        self._run: RunRow | None = None
        self._shared_paths: set[str] = set()
        self.header: LiveHeader | None = None
        self.docs: dict[str, LiveDoc] = {}
        self.hashes: dict[str, str] = {}

    # -- projection --------------------------------------------------------

    def refresh(
        self, acc: EventAccumulator, *, con: duckdb.DuckDBPyConnection | None = None
    ) -> bool:
        """Re-project what changed in ``acc`` since the last refresh. ``acc`` must be a
        :class:`PartitionedAccumulator` with this projection's ``vector_bucket_width``
        (the pool hands out the base type). ``con``: a caller-owned DuckDB connection for
        the projection SQL (the caller closes it); omitted, each call opens its own.
        ``True`` when anything changed (the header / docs may differ)."""
        if not isinstance(acc, PartitionedAccumulator):
            raise TypeError(
                f"live projection needs a PartitionedAccumulator, got {type(acc).__name__}"
            )
        assert acc.vector_bucket_width == self._width, "accumulator / projection width differ"
        self._shared_paths = acc._shared_paths
        parts, ghosts_dirty, run_dirty = acc.take_dirty_parts()
        ghost = acc.ghost_entries() if ghosts_dirty else self._ghost
        ghost_changed = ghost != self._ghost
        if not (parts or ghost_changed or run_dirty):
            return False
        ended_at, outcome = _ended_params(acc)
        run_row = _build_run_row_from_acc(acc, run_ended_at=ended_at, run_outcome=outcome)
        redo: set[PartKey] = set(parts)
        reorder = False

        need_run = run_dirty or self._run is None
        if parts or need_run:
            # Each query has a fixed planning cost: run only those that can have rows.
            want = {"vectors", "measurements", "inputs", "outputs"} if parts else set()
            if any(bucket is None for _, bucket in parts):
                want.add("steps")
            if need_run:
                want.add("runs")
            rows: list[dict[str, Any]] = [run_row] if run_row and need_run else []
            for path, bucket in sorted(parts, key=lambda p: (p[0], -1 if p[1] is None else p[1])):
                kind = "step" if bucket is None else "vector"
                sub = acc.partition(path, bucket)
                rows += [
                    r
                    for r in _build_unified_rows_from_acc(sub, ended_at, outcome)
                    if r["record_type"] == kind
                ]
            replaced, reorder = self._absorb(
                run_detail_parts(_table(rows), only=frozenset(want), con=con), parts
            )
            redo |= replaced
            # a bucket's vectors change its step's measurement_count: rebuild that step doc
            redo |= {(path, None) for path, bucket in parts if bucket is not None}
            if any(bucket is not None for _, bucket in parts):
                redo.add(GHOST)  # the SQL joins a never-ran row of the same key to those counts
        if ghost_changed:
            self._project_ghosts(acc, ghost, ended_at, outcome, con)
            self._ghost = ghost
            redo.add(GHOST)
        self._assign_index(set(self._rows) if reorder else redo)
        self._rebuild(set(self._rows) | redo if reorder else redo)
        return True

    def _project_ghosts(
        self,
        acc: EventAccumulator,
        ghost: list[dict[str, Any]],
        ended_at: Any,
        outcome: str | None,
        con: duckdb.DuckDBPyConnection | None,
    ) -> None:
        """Bring the never-ran rows up to ``ghost``. A collected item's row depends on its
        ``index`` only through ``step_index`` (a pass-through column; pinned by
        ``test_a_never_ran_row_differs_between_indexes_only_in_step_index``), so each
        distinct entry is projected once, by the same builders and SQL as any step row, and
        later pushes reuse it. Only the row that survives per doc id is materialised at its
        current ``index`` (of several never-ran rows sharing an id, the last one wins), in
        first-appearance order, which is the order the whole-run build gives the docs. The
        cache is replaced only after the SQL for the new entries succeeded."""
        keys = [_entry_key(entry) for entry in ghost]
        misses: dict[_EntryKey, dict[str, Any]] = {}
        for key, entry in zip(keys, ghost, strict=True):
            if key not in self._ghost_cache and key not in misses:
                misses[key] = entry
        built = self._build_ghost_templates(acc, misses, ended_at, outcome, con)
        cache = {k: self._ghost_cache[k] if k in self._ghost_cache else built[k] for k in set(keys)}
        last: dict[_StepKey, tuple[_GhostTemplate, int]] = {}
        # The whole-run build's order (``sort_detail``), so the survivor of a shared doc id is
        # the same row there and here.
        for key, entry in sorted(
            zip(keys, ghost, strict=True),
            key=lambda pair: step_sort_key(
                cache[pair[0]].row.model_copy(update={"step_index": pair[1]["index"]})
            ),
        ):
            template = cache[key]
            last[template.group] = (template, entry["index"])
        self._ghost_survivors = [
            t.row.model_copy(update={"step_index": index}) for t, index in last.values()
        ]
        self._ghost_cache = cache
        self._ghost_count = len(ghost)

    @staticmethod
    def _build_ghost_templates(
        acc: EventAccumulator,
        entries: dict[_EntryKey, dict[str, Any]],
        ended_at: Any,
        outcome: str | None,
        con: duckdb.DuckDBPyConnection | None,
    ) -> dict[_EntryKey, _GhostTemplate]:
        if not entries:
            return {}
        rows = [
            r
            for entry in entries.values()
            if (
                r := _build_step_row_from_acc(
                    acc, entry, run_ended_at=ended_at, run_outcome=outcome
                )
            )
        ]
        # Plan positions are shared by the variants and passes of one logical step, so a
        # never-ran row is found by its position, pass, path and name together.
        by_key = {
            (s.step_index, s.vector_outer_index, s.step_path, s.step_name): s
            for s in run_detail_parts(_table(rows), only=frozenset({"steps"}), con=con).steps
        }
        out: dict[_EntryKey, _GhostTemplate] = {}
        for key, entry in entries.items():
            step = by_key.get(
                (
                    entry["index"],
                    entry.get("vector_outer_index"),
                    entry.get("step_path") or "",
                    entry.get("name") or "",
                )
            )
            if step is None:
                raise RuntimeError(f"no projected step row for never-ran entry {entry['index']}")
            out[key] = _GhostTemplate(row=step, group=_step_key(step))
        return out

    def _absorb(self, detail: RunDetailParts, parts: set[PartKey]) -> tuple[set[PartKey], bool]:
        """Replace the dirty partitions' cached rows with ``detail``'s. Returns the
        replaced partitions and whether a run-wide rank shifted (see ``_rank``)."""
        if detail.runs:
            self._run = detail.runs[0]
        new = {part: _PartRows() for part in parts}
        for part in parts:
            if part[1] is not None:  # a re-projected bucket replaces its vector counts
                for key, by_bucket in self._vec_counts.items():
                    if key[0] == part[0]:
                        by_bucket.pop(part[1], None)
        call_sum: dict[_StepKey, int] = {}
        for vec in detail.vectors:
            part = _part_of(vec.step_path, vec.vector_index, self._width)
            new.setdefault(part, _PartRows()).vectors.append(vec)
            bucket = part[1]
            assert bucket is not None
            count = vec.measurement_count or 0
            by_bucket = self._vec_counts.setdefault(_step_key(vec), {})
            by_bucket[bucket] = by_bucket.get(bucket, 0) + count
            call_sum[_step_key(vec)] = call_sum.get(_step_key(vec), 0) + count
        for step in detail.steps:  # keep only the step's OWN count; doc build adds vectors'
            own = (step.measurement_count or 0) - call_sum.get(_step_key(step), 0)
            new.setdefault(_part_of(step.step_path, None, self._width), _PartRows()).steps.append(
                step.model_copy(update={"measurement_count": own})
            )
        for meas in detail.measurements:
            new.setdefault(
                _part_of(meas.step_path, meas.vector_index, self._width), _PartRows()
            ).measurements.append(meas)
        for inp in detail.inputs:
            new.setdefault(
                _part_of(inp.step_path, inp.vector_index, self._width), _PartRows()
            ).inputs.append(inp)
        for out in detail.outputs:
            new.setdefault(
                _part_of(out.step_path, out.vector_index, self._width), _PartRows()
            ).outputs.append(out)
        reorder = False
        for part, rows in new.items():
            reorder |= self._rank(rows, add=True)  # add first: unchanged positions stay put
            if part in self._rows:
                reorder |= self._rank(self._rows[part], add=False)
        self._rows.update(new)
        return set(new), reorder

    # -- run-wide `index` --------------------------------------------------

    @staticmethod
    def _rank_items(rows: _PartRows) -> list[tuple[tuple[str, str | None], _Rank, Any]]:
        def pos(r: MeasurementRow | InputRow | OutputRow) -> _Rank:
            vi = r.vector_index
            step_index = -1 if r.step_index is None else r.step_index
            return (step_index, r.step_path or "", -1 if vi is None else vi)

        return (
            [(("m", r.measurement_name), pos(r), r) for r in rows.measurements]
            + [(("i", r.name), pos(r), r) for r in rows.inputs]
            + [(("o", r.name), pos(r), r) for r in rows.outputs]
        )

    def _rank(self, rows: _PartRows, *, add: bool) -> bool:
        """Add (or remove) ``rows``' positions to the per-name sorted position lists.
        ``True`` when that shifted the rank of a position already present (an
        out-of-order arrival or a vanished position), so cached ranks are stale."""
        shifted = False
        for key, pos, _ in self._rank_items(rows):
            ranks = self._ranks.setdefault(key, [])
            count = self._pos_count.get((key, pos), 0) + (1 if add else -1)
            i = bisect_left(ranks, pos)
            if add and count == 1:
                shifted |= i != len(ranks)
                ranks.insert(i, pos)
            elif not add and count == 0:
                shifted |= i != len(ranks) - 1
                del ranks[i]
            if count:
                self._pos_count[(key, pos)] = count
            else:
                self._pos_count.pop((key, pos), None)
        return shifted

    def _assign_index(self, parts: set[PartKey]) -> None:
        """Set the run-wide per-name occurrence ``index`` (the dense rank of the row's
        position among that name's positions) on the given partitions' rows."""
        for part in parts:
            if part in self._rows:
                for key, pos, row in self._rank_items(self._rows[part]):
                    row.index = bisect_left(self._ranks[key], pos)

    # -- docs ---------------------------------------------------------------

    def _rebuild(self, parts: set[PartKey]) -> None:
        assert self._run is not None
        for part in parts:
            if part == GHOST:
                if self._ghost or GHOST in self._docs:
                    self._rebuild_ghost_docs()
                continue
            rows = self._rows.get(part)
            if rows is None:
                continue
            steps = [
                s.model_copy(
                    update={
                        "measurement_count": (s.measurement_count or 0)
                        + sum(self._vec_counts.get(_step_key(s), {}).values())
                    }
                )
                for s in rows.steps
            ]
            docset = to_live_docs(
                RunDetail(
                    run=self._run,
                    steps=steps,
                    vectors=rows.vectors,
                    measurements=rows.measurements,
                    inputs=rows.inputs,
                    outputs=rows.outputs,
                ),
                vector_bucket_width=self._width,
                shared_paths=self._shared_paths,
            )
            self._docs[part] = docset.docs
            self._hashes[part] = {r: content_hash(d) for r, d in docset.docs.items()}
            (self._truncated.add if docset.truncated else self._truncated.discard)(part)
        order = sorted(
            (p for p in self._docs if p != GHOST),
            key=lambda p: (p[0], -1 if p[1] is None else p[1]),
        )
        if GHOST in self._docs:
            order.append(GHOST)  # last, like a never-ran row sorting after the ran ones
        docs: dict[str, LiveDoc] = {}
        hashes: dict[str, str] = {}
        for p in order:  # the never-ran part is last: an executed step's doc outranks it
            for row_id, doc in self._docs[p].items():
                if doc_replaces(docs.get(row_id), doc):
                    docs[row_id] = doc
                    hashes[row_id] = self._hashes[p][row_id]
        self.docs, self.hashes = docs, hashes
        rows_all = list(self._rows.values())
        run = self._run.model_copy(
            update={
                "num_steps": sum(len(r.steps) for r in rows_all) + self._ghost_count,
                "num_measurements": sum(len(r.measurements) for r in rows_all),
            }
        )
        self.header = header_for(
            run, (s for r in rows_all for s in r.steps), truncated=bool(self._truncated)
        )

    def _rebuild_ghost_docs(self) -> None:
        """The never-ran part's docs: one per doc id, from the surviving rows, with the run-wide
        measurement count added as for any step (see :meth:`_rebuild`)."""
        assert self._run is not None
        docs: dict[str, LiveDoc] = {}
        truncated = False
        for row in self._ghost_survivors:
            extra = sum(self._vec_counts.get(_step_key(row), {}).values())
            if extra:
                row = row.model_copy(
                    update={"measurement_count": (row.measurement_count or 0) + extra}
                )
            doc = step_doc(row, shared_paths=self._shared_paths)
            if estimate_doc_size(self._run.run_id, doc) > HARD_DOC_BYTES:
                truncated = True
            else:
                docs[doc.row_id] = doc
        self._docs[GHOST] = docs
        self._hashes[GHOST] = {r: content_hash(d) for r, d in docs.items()}
        (self._truncated.add if truncated else self._truncated.discard)(GHOST)
