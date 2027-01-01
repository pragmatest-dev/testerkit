"""Read-only query client over the runs DuckDB daemon's ``steps`` table.

Steps are populated by aggregating the unified per-run parquet on
ingest (see :mod:`testerkit.data._runs_duckdb_daemon`). Queries hit the
precomputed table for constant-cost lookups regardless of file count.

Pairs with :class:`MeasurementsQuery` (raw measurement view) and
:class:`RunsQuery` (run-level summaries) — same daemon, same Flight
client, different storage shape.
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

from pydantic import BaseModel, Field

from testerkit.analysis.measurement_facets import ColumnSchema, FixedColumnDescriptor
from testerkit.analysis.measurements_query import (
    FILTER_RENAMES,
    other_phase_runs_in_view,
    window_clauses,
)
from testerkit.data import runs_duckdb_manager
from testerkit.data._flight_query import FlightQueryClient
from testerkit.data._json_numbers import SPELLED, Number
from testerkit.data._sql_helpers import (
    io_map_select,
    multi_filter_clauses,
    phase_clauses,
    sequence_expr,
    sql_escape,
)
from testerkit.data.backends._row_helpers import _decode_io_maps
from testerkit.data.data_dir import resolve_data_dir, runs_folder
from testerkit.data.measurement_projection import identity_target_expr
from testerkit.data.read_models import station_day_expr
from testerkit.data.run_ids import in_run, resolve_run_id
from testerkit.data.step_names import target_file, with_file_buckets
from testerkit.utils.renamed_keywords import renamed_keywords

logger = logging.getLogger(__name__)


# Read-time inputs/outputs map, LEFT JOINed onto ``steps``/``vectors``
# (aliased ``s``) from the ``inputs``/``outputs`` views (projection-
# normalization, 0.3.1 — replaces the stored, prefixed ``dynamic_attrs`` MAP).
# Grouped by the step's own FK coordinates INCLUDING ``step_retry`` (unlike
# the measurements-side join in ``run_store.get_measurements`` — a step's own
# grain has ``step_retry`` as part of its PK, so the join must too or two
# reruns of the same step fan out into each other's values).
#
# This join serves FINALIZED rows (whose inputs/outputs are in the tables). A
# LIVE run's rows aren't in the tables yet — for those the ``steps`` /
# ``vectors`` VIEW carries the inflight ``inputs_map`` / ``outputs_map``
# inline. ``_STEP_IO_SELECT`` COALESCEs the join (finalized) over the view
# column (live), so exactly one is non-empty per row.
def _step_io_join(alias: str, table: str, where: str) -> str:
    """LEFT JOIN clause aggregating ``table`` (``inputs``/``outputs``) into
    ``{alias}.io_map`` per (run_id, step_path, step_retry, vector_index,
    vector_outer_index, vector_retry), joined onto the ``s`` alias. A vector's
    own ``vector_retry`` is part of its grain: an in-body retry re-records the
    same input names, so omitting it yields duplicate map keys. A name still
    repeated within one group (e.g. records with an empty ``step_path``) keeps
    its last value instead of failing the query. ``step_index`` is not part of
    the grain: a call-group vector's IO rows can carry a different ``step_index``
    than its vector row."""
    keys = (
        "run_id, step_path, step_target, step_retry, vector_index, vector_outer_index, vector_retry"
    )
    return f"""
        LEFT JOIN ({io_map_select(table, keys, "io_map", where)}) AS {alias}
            ON {alias}.run_id = s.run_id
            AND {alias}.step_path IS NOT DISTINCT FROM s.step_path
            AND {alias}.step_target IS NOT DISTINCT FROM s.step_target
            AND {alias}.step_retry = s.step_retry
            AND {alias}.vector_index IS NOT DISTINCT FROM s.vector_index
            AND {alias}.vector_outer_index IS NOT DISTINCT FROM s.vector_outer_index
            AND {alias}.vector_retry IS NOT DISTINCT FROM s.vector_retry
    """


def _step_io_joins(where: str) -> str:
    """The inputs and outputs joins, reading only the rows *where* selects (a condition on
    ``run_id``, the same runs the query asks for)."""
    return _step_io_join("inputs_agg", "inputs", where) + _step_io_join(
        "outputs_agg", "outputs", where
    )


# SELECT list for step reads: every ``s`` column except the two view-carried
# maps (live side), replaced by a COALESCE that prefers the finalized join
# aggregate. The LEFT JOIN's ``io_map`` is NULL when it misses (finalized rows
# absent → live run) and a non-empty MAP when it hits (a GROUP BY over ≥1 input
# row always yields ≥1 entry), so COALESCE picks finalized-when-present, else
# the view's inflight map.
# A finalized record has ended, or has a verdict and no end time: skipped from the plan, or
# running when its run was aborted.
_FINALIZED_CLAUSE = "AND (s.ended_at IS NOT NULL OR s.outcome IN ('skipped', 'aborted'))"


def _section_clause(step_section: str | list[str] | None) -> str:
    """``AND s.step_section IN (...)`` for one section or several; nothing for ``None``."""
    if step_section is None:
        return ""
    values = [step_section] if isinstance(step_section, str) else list(step_section)
    quoted = ", ".join(f"'{sql_escape(v)}'" for v in values) or "NULL"
    return f"AND s.step_section IN ({quoted})"


_STEP_IO_SELECT = (
    "s.* EXCLUDE (inputs_map, outputs_map), "
    "COALESCE(inputs_agg.io_map, s.inputs_map) AS inputs_map, "
    "COALESCE(outputs_agg.io_map, s.outputs_map) AS outputs_map"
)


class StepRow(BaseModel):
    """One row from the ``steps`` table — full denormalized run + step context.

    Mirrors the columns the service's ``steps`` table carries (see
    ``_rebuild_schema``). Field names match the service's column names
    so callers can construct via ``StepRow(**dict_row)`` from
    ``_query_dicts`` output.
    """

    file_path: str | None = Field(default=None, description="Path of the run's file.")
    run_id: str | None = Field(default=None, description="Id of the run.")
    session_id: str | None = Field(
        default=None, description="Id of the session that the run belongs to."
    )
    # Optional to tolerate the pre-RunStarted-correlation in-flight row
    # (see ``_row_helpers.py``'s placeholder branch); persisted/correlated
    # rows always carry 0+.
    site_index: int | None = Field(default=None, description="Number of the site, counted from 0.")
    site_name: str | None = Field(
        default=None, description="Name of the site, if the fixture gives one."
    )
    step_index: int | None = Field(
        default=None, description="Position of the step in the run, counted from 0."
    )
    step_name: str | None = Field(default=None, description="Name of the step.")
    step_path: str | None = Field(
        default=None,
        description=(
            "Path of the step: the names of the steps around it and its own, joined with `/`."
        ),
    )
    parent_path: str | None = Field(
        default=None, description="Path of the step that this one belongs to."
    )
    # vector_index: NULL for step rows; 0..N-1 for vector rows (own position
    # within the sweep). vector_outer_index: NULL at top level; the enclosing
    # outer (class) vector index for method steps nested inside a swept class.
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
    outcome: str | None = Field(default=None, description="Result of the step or vector.")
    message: str | None = Field(
        default=None,
        description=(
            "Reason for the result, such as the text of an error or why the step was "
            "skipped; empty when there is none."
        ),
    )
    started_at: datetime | None = Field(default=None, description="When it started, in UTC.")
    ended_at: datetime | None = Field(
        default=None, description="When it ended, in UTC; empty until then."
    )
    duration_seconds: Number | None = Field(default=None, description="Duration in seconds.")
    measurement_count: int | None = Field(
        default=None, description="Number of measurements in the step or vector."
    )
    # 0-based outer (item) retry — pytest-rerunfailures rerun count of this
    # step. ``0`` for the first attempt; ``N`` for the Nth rerun. Each
    # execution is its own row, so ``WHERE step_retry > 0`` finds reruns.
    step_retry: int | None = Field(
        default=None, description="Attempt of the step: 0 for the first one, 1 for the first retry."
    )
    markers: str | None = Field(
        default=None, description="Names of the `pytest` marks on the test."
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
    uut_serial_number: str | None = Field(default=None, description="Serial number of the unit.")
    station_definition: str | None = Field(
        default=None,
        description=(
            "Station definition that the run used: its file name in `stations/` without `.yaml`."
        ),
    )
    inputs: Annotated[dict[str, Any], SPELLED] = Field(
        default_factory=dict, description="Conditions and other inputs, by name."
    )
    outputs: Annotated[dict[str, Any], SPELLED] = Field(
        default_factory=dict,
        description="Values that the test recorded without judging them, by name.",
    )

    @property
    def is_final(self) -> bool:
        """Whether the record is final: the rows ``_FINALIZED_CLAUSE`` keeps."""
        return self.ended_at is not None or self.outcome in ("skipped", "aborted")


class StepNode(BaseModel):
    """One node in a hierarchical step tree, built from ``step_path``.

    ``step_path`` uses ``/`` as the separator (e.g.
    ``power/output/voltage``) so the tree is constructed client-side
    by splitting on it. Roots are the top-level steps; leaves are the
    actual test steps.

    A node's identity is its step-summary row (``vector_index IS NULL``);
    its ``vectors`` are that step's own vector rows (``vector_index``
    0..N — a swept step's condition points, or a single row for a plain
    step), never siblings/children in the tree.
    """

    step: StepRow = Field(description="The step itself.")
    vectors: list[StepRow] = Field(
        default_factory=list, description="Vectors of the step, in order."
    )
    children: list[StepNode] = Field(
        default_factory=list, description="Steps that belong to this one."
    )


class StepsQuery:
    """Read-only client over the runs service's ``steps`` table.

    Construct once and reuse — no explicit close needed::

        q = StepsQuery()
        rows = q.list_for_run("run-001-abc")
        tree = q.tree_for_run("run-001-abc")

    Or use as a context manager for deterministic cleanup::

        with StepsQuery() as q:
            rows = q.list_for_run("run-001-abc")
    """

    def __init__(self, *, _data_dir: Path | str | None = None) -> None:
        data_dir = resolve_data_dir(_data_dir)
        self._runs_dir = runs_folder(data_dir)
        self._runs_dir.mkdir(parents=True, exist_ok=True)

        location = runs_duckdb_manager.acquire(self._runs_dir)
        self._flight = FlightQueryClient(
            location,
            "runs",
            reacquire=lambda: runs_duckdb_manager.acquire(self._runs_dir),
            label="StepsQuery",
        )

    def _query_dicts(self, sql: str) -> list[dict[str, Any]]:
        return self._flight.query(sql)

    def close(self) -> None:
        """Release service ref and close Flight client."""
        self._flight.close()
        runs_duckdb_manager.release(self._runs_dir)

    def __enter__(self) -> StepsQuery:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _rows_from(self, sql: str) -> list[StepRow]:
        """Run ``sql`` and hydrate each dict row into a :class:`StepRow`.

        Shared by the logical-step (``steps``) and condition-point
        (``vectors``) reads — both surfaces share the row shape. ``sql``
        is expected to select from the table aliased ``s`` plus
        ``_step_io_joins`` (``inputs_map``/``outputs_map``).
        """
        step_rows: list[StepRow] = []
        for r in self._query_dicts(sql):
            sr = StepRow(**r)
            sr.inputs, sr.outputs = _decode_io_maps(r.get("inputs_map"), r.get("outputs_map"))
            step_rows.append(sr)
        return step_rows

    def list_for_run(
        self,
        run_id: str,
        *,
        include_incomplete: bool = False,
        step_section: str | list[str] | None = None,
    ) -> list[StepRow]:
        """Return the LOGICAL step rows for a run, ordered by ``step_index``.

        Logical steps only (``vector_index IS NULL``) — a swept step is
        ONE row here; its condition points live in ``vectors`` (see
        :meth:`list_vectors_for_run`) and are nested onto the step by
        :meth:`tree_for_run`. Each row carries the step's own
        ``inputs``/``outputs``.

        Args:
            run_id: The run's id, or a start of it that only one run has.
            include_incomplete: Default ``False`` — only finalized
                steps: ended, or skipped from the plan, or running when the run was
                aborted. UI live views pass ``True`` to surface in-flight steps.
            step_section: Only steps of this section (``setup``, ``main`` or
                ``cleanup``), or of any of a list of them.
        """
        this_run = in_run(run_id, self._query_dicts)
        ended_clause = "" if include_incomplete else _FINALIZED_CLAUSE
        return self._rows_from(f"""
            SELECT {_STEP_IO_SELECT}
            FROM steps AS s
            {_step_io_joins(this_run)}
            WHERE s.{this_run}
            {ended_clause}
            {_section_clause(step_section)}
            -- Logical-step grain: no vector dimension to order on (a step's own
            -- vector_index is NULL). Its condition points are ordered in
            -- list_vectors_for_run, which adds vector_outer_index, vector_index.
            ORDER BY s.step_index, s.step_retry, s.vector_outer_index
        """)

    def list_vectors_for_run(
        self,
        run_id: str,
        *,
        include_incomplete: bool = False,
        step_section: str | list[str] | None = None,
    ) -> list[StepRow]:
        """Return the condition-point (vector) rows for a run.

        The sub-grain companion to :meth:`list_for_run`: one row per
        sweep variant / in-body iteration (``vector_index`` 0..N), each
        with its own commanded ``inputs`` and recorded ``outputs``.
        Ordered so each step's vectors read in execution order. A vector row
        carries its step's ``step_section``; ``step_section`` keeps only those
        of steps in that section.
        """
        this_run = in_run(run_id, self._query_dicts)
        ended_clause = "" if include_incomplete else _FINALIZED_CLAUSE
        return self._rows_from(f"""
            SELECT {_STEP_IO_SELECT}
            FROM vectors AS s
            {_step_io_joins(this_run)}
            WHERE s.{this_run}
            {ended_clause}
            {_section_clause(step_section)}
            ORDER BY s.step_index, s.step_retry, s.vector_outer_index, s.vector_index
        """)

    @renamed_keywords(FILTER_RENAMES)
    def pareto(
        self,
        *,
        top_n: int = 10,
        test_phase: str | list[str] | None = None,
        uut_part_number: str | list[str] | None = None,
        station_hostname: str | list[str] | None = None,
        station_definition: str | list[str] | None = None,
        since: str | None = None,
        until: str | None = None,
        uut_lot_number: str | list[str] | None = None,
        profile_id: str | list[str] | None = None,
        sequence_id: str | list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Failure pareto of failing steps grouped by ``step_path``, and without a sequence
        by ``step_target`` too.

        Cross-run aggregate: which test step name has the most
        failures across the matching set of runs. Same semantic as
        :meth:`MeasurementsQuery.pareto` but at step-level instead
        of measurement-level — useful when the operator wants to
        spot a flaky test rather than a flaky measurement within a
        test.

        ``failed_count`` includes ``failed`` + ``errored`` outcomes.
        Optional filters scope to part, test phase, station and time
        window — same shape the rest of the metrics tabs use. With no
        ``test_phase``, ``development`` runs are hidden only when the other
        filters leave measurements from another phase (``"all"`` = no
        phase filter), like :meth:`MeasurementsQuery.pareto`. A date in
        ``since`` / ``until`` is a station day, itself included; a time is
        compared with when the run started.

        Note: filters apply to the runs context (joined via
        ``run_id``), not to the steps directly, so a "production
        phase / part PN-100" view shows only the failures from
        runs matching those facets.
        """
        clauses = self._pareto_clauses(
            test_phase=test_phase,
            uut_part_number=uut_part_number,
            station_hostname=station_hostname,
            station_definition=station_definition,
            since=since,
            until=until,
            uut_lot_number=uut_lot_number,
            profile_id=profile_id,
            sequence_id=sequence_id,
        )
        where = " AND ".join([*clauses, "COALESCE(steps.step_path, '') != ''"])
        target = identity_target_expr("steps.", "runs.")
        rows = self._query_dicts(f"""
            SELECT
                steps.step_path AS bucket,
                {target} AS step_target,
                COUNT(*) FILTER (WHERE steps.outcome IN ('failed', 'errored')) AS failed_count,
                COUNT(*) AS total,
                CAST(
                    100.0 * COUNT(*) FILTER (WHERE steps.outcome IN ('failed', 'errored'))
                    / COUNT(*)
                    AS DOUBLE
                ) AS fail_rate_pct
            FROM steps
            JOIN runs USING (run_id)
            WHERE {where}
            GROUP BY steps.step_path, {target}
            HAVING failed_count > 0
            ORDER BY failed_count DESC, total DESC, bucket, step_target
            LIMIT {int(top_n)}
        """)
        return with_file_buckets(rows)

    def _failures_lack_value(
        self,
        *,
        test_phase: str | list[str] | None = None,
        uut_part_number: str | list[str] | None = None,
        station_hostname: str | list[str] | None = None,
        station_definition: str | list[str] | None = None,
        since: str | None = None,
        until: str | None = None,
        uut_lot_number: str | list[str] | None = None,
        profile_id: str | list[str] | None = None,
        sequence_id: str | list[str] | None = None,
    ) -> bool:
        """Whether a failed step under these filters has no step path, so :meth:`pareto`
        could not rank it."""
        clauses = self._pareto_clauses(
            test_phase=test_phase,
            uut_part_number=uut_part_number,
            station_hostname=station_hostname,
            station_definition=station_definition,
            since=since,
            until=until,
            uut_lot_number=uut_lot_number,
            profile_id=profile_id,
            sequence_id=sequence_id,
        )
        where = " AND ".join(
            [
                *clauses,
                "COALESCE(steps.step_path, '') = ''",
                "steps.outcome IN ('failed', 'errored')",
            ]
        )
        return bool(
            self._query_dicts(f"SELECT 1 FROM steps JOIN runs USING (run_id) WHERE {where} LIMIT 1")
        )

    def _pareto_clauses(
        self,
        *,
        test_phase: str | list[str] | None,
        uut_part_number: str | list[str] | None,
        station_hostname: str | list[str] | None,
        station_definition: str | list[str] | None,
        since: str | None,
        until: str | None,
        uut_lot_number: str | list[str] | None,
        profile_id: str | list[str] | None,
        sequence_id: str | list[str] | None,
    ) -> list[str]:
        """The ``WHERE`` clauses that pick the steps of a Pareto."""
        run_filters = ["runs.ended_at IS NOT NULL"]
        # The station's computer and its station file, each by its own column.
        run_filters.extend(
            multi_filter_clauses(
                {
                    "runs.uut_part_number": uut_part_number,
                    "runs.station_hostname": station_hostname,
                    "runs.station_definition": station_definition,
                    "runs.uut_lot_number": uut_lot_number,
                    "runs.profile_id": profile_id,
                    sequence_expr("runs.sequence_id"): sequence_id,
                }
            )
        )
        # ``since`` / ``until`` select the same runs as on the measurement tabs.
        station_day = station_day_expr("runs.started_at", "runs.station_utc_offset_minutes")
        run_filters.extend(
            window_clauses(since, until, day_expr=station_day, started_expr="runs.started_at")
        )

        def other_phase_exists() -> bool:
            return other_phase_runs_in_view(
                self._query_dicts,
                uut_part_number=uut_part_number,
                station_hostname=station_hostname,
                station_definition=station_definition,
                since=since,
                until=until,
                uut_lot_number=uut_lot_number,
                profile_id=profile_id,
                sequence_id=sequence_id,
            )

        run_filters.extend(
            phase_clauses(
                "runs.test_phase",
                test_phase,
                other_phase_exists=other_phase_exists,
                run_rehearsal_column="runs.run_rehearsal",
            )
        )
        return run_filters

    def list_for_session(
        self,
        session_id: str,
        *,
        include_incomplete: bool = False,
        step_section: str | list[str] | None = None,
    ) -> list[StepRow]:
        """Return every step row across every run sharing a ``session_id``.

        Used by multi-site timeline / Gantt views: a session spans N
        sibling runs (one per site), and the timeline needs them all.
        Ordered by ``site_index`` then ``step_index`` so each site's
        lane reads top-to-bottom.

        Default excludes in-flight rows; pass ``include_incomplete=True``
        for the live timeline view.
        """
        in_session = f"session_id = '{sql_escape(session_id)}'"
        ended_clause = "" if include_incomplete else _FINALIZED_CLAUSE
        return self._rows_from(f"""
            SELECT {_STEP_IO_SELECT}
            FROM steps AS s
            {_step_io_joins(f"run_id IN (SELECT run_id FROM runs WHERE {in_session})")}
            WHERE s.{in_session}
            {ended_clause}
            {_section_clause(step_section)}
            ORDER BY s.site_index, s.step_index, s.step_retry, s.vector_index
        """)

    def tree_for_run(self, run_id: str, *, include_incomplete: bool = False) -> list[StepNode]:
        """Return the step tree for a run, built from ``step_path``.

        Top-level paths (no ``/``) are roots. Children are appended
        under their parent path prefix. Order within each level
        matches ``step_index``.

        A logical step is one node (from the ``steps`` grain); its
        condition points (from the ``vectors`` grain — ``vector_index``
        0..N, sharing the step's ``step_path``) are attached onto
        ``node.vectors`` rather than becoming siblings/children (which would
        show a swept step as N+1 same-named nodes). A step record is keyed by
        ``(step_path, step_target, step_retry, vector_outer_index)`` so a method run under
        each outer sweep iteration keeps its own node and gets its own vectors.

        ``include_incomplete`` also returns the steps and vectors that are running or have
        not started.
        """
        run_id = resolve_run_id(run_id, self._query_dicts) or run_id
        anchors: dict[str, list[StepNode]] = {}
        node_by_key: dict[tuple[str, str | None, int, int | None], StepNode] = {}
        roots: list[StepNode] = []
        nodes: list[tuple[str, StepNode]] = []
        for row in self.list_for_run(run_id, include_incomplete=include_incomplete):
            path = row.step_path or row.step_name or ""
            key = (path, row.step_target, row.step_retry or 0, row.vector_outer_index)
            node = StepNode(step=row)
            node_by_key[key] = node
            # Every execution (rerun / sweep variant) keeps its own node, so reruns
            # are never overwritten and lost.
            anchors.setdefault(path, []).append(node)
            nodes.append((path, node))
        # A step's ``step_index`` counts at its own level, so a group's steps can sort
        # ahead of the group's own row: attach once every row has its node.
        for path, node in nodes:
            # The first node at the parent path, and of two classes of one name in different
            # files the one of this step's file.
            above = anchors.get(path.rsplit("/", 1)[0], []) if "/" in path else []
            own = target_file(node.step.step_target)
            parent = next(
                (n for n in above if target_file(n.step.step_target) == own),
                above[0] if above else None,
            )
            if parent is not None:
                parent.children.append(node)
            else:
                # A top-level step, or an orphan whose parent path never appeared: a root,
                # so it isn't lost.
                roots.append(node)
        # Nest condition points under their step node, matched on the full
        # step-execution key (a vector's ``vector_outer_index`` routes it to
        # the right per-outer method record).
        for vec_row in self.list_vectors_for_run(run_id, include_incomplete=include_incomplete):
            path = vec_row.step_path or vec_row.step_name or ""
            node = node_by_key.get(
                (path, vec_row.step_target, vec_row.step_retry or 0, vec_row.vector_outer_index)
            )
            if node is not None:
                node.vectors.append(vec_row)
        return roots

    def describe_columns(self) -> ColumnSchema:
        """Return the ``steps`` table's column schema."""
        rows = self._query_dicts("DESCRIBE steps")
        fixed = [
            FixedColumnDescriptor(name=str(r["column_name"]), column_type=str(r["column_type"]))
            for r in rows
        ]
        return ColumnSchema(fixed=fixed, fields=[])
