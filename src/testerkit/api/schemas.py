"""Wire DTOs for parquet read endpoints.

Field names mirror the write-side event hierarchy in testerkit/data/events.py:
  RunView       ← RunStarted + RunEnded folded together
  StepView      ← StepStarted + StepEnded folded together
  MeasurementView ← one measurement row, under its column names
  InstrumentView  ← InstrumentConnected

build_run_view() composes the entity tree from typed sources:
- Run-level fields from a RunRow (the daemon's ``runs`` table).
- Step list from a list[StepRow] (the daemon's ``steps`` table).
- Measurements per step from flat parquet measurement rows,
  filtered by step_index.

Each layer is sourced independently so measurement-less runs
(setup-only / all-skipped) still render their step list.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any

from pydantic import BaseModel, PrivateAttr

from testerkit.data._json_numbers import SPELLED, Number

if TYPE_CHECKING:
    from testerkit.analysis.steps_query import StepNode, StepRow


def _opt_str(v: Any) -> str | None:
    return str(v) if v else None


class InstrumentView(BaseModel):
    """An instrument as connected during a test step.

    Mirrors the run's ``instruments`` entry (``INSTRUMENT_STRUCT_FIELDS``).
    """

    role: str
    definition: str | None = None
    driver: str | None = None
    resource_name: str | None = None
    protocol: str | None = None
    manufacturer: str | None = None
    model: str | None = None
    serial_number: str | None = None
    firmware: str | None = None
    cal_due: str | None = None
    cal_last: str | None = None
    cal_certificate: str | None = None
    cal_lab: str | None = None
    mocked: bool = False
    connected: bool = False
    identity_source: str | None = None
    cal_source: str | None = None


class MeasurementView(BaseModel):
    """A single measurement.

    One stored measurement row under its column names (Y208), minus step context
    (lifted to StepView).
    """

    measurement_name: str
    measurement_timestamp: datetime | None = None
    measurement_value: Number | None = None
    measurement_unit: str | None = None
    measurement_outcome: str | None = None
    # Which sweep vector of the attempt, and which retry of that vector.
    vector_index: int | None = None
    vector_retry: int | None = None
    limit_low: Number | None = None
    limit_high: Number | None = None
    limit_nominal: Number | None = None
    limit_comparator: str | None = None
    characteristic: str | None = None
    spec_ref: str | None = None
    # Per-measurement signal path (distinct from per-step instruments list)
    uut_pin: str | None = None
    fixture_connection: str | None = None
    instrument_role: str | None = None
    instrument_channel: str | None = None
    # Typed dicts decoded from the query-time inputs_map/outputs_map (one per role)
    inputs: Annotated[dict[str, Any], SPELLED] = {}
    outputs: Annotated[dict[str, Any], SPELLED] = {}
    # Which vector and attempt took the reading, for the CSV report; not part of the view.
    _vector_index: int = PrivateAttr(default=0)
    _retry: int = PrivateAttr(default=0)


class StepView(BaseModel):
    """A test step with its instruments and measurements.

    Mirrors StepStarted + StepEnded folded together (testerkit/data/events.py).
    """

    step_name: str
    step_index: int
    step_path: str = ""
    # "setup", "steps" or "cleanup" for a sequence run; None for plain pytest and older runs.
    step_section: str | None = None
    # 0 for the first attempt; each attempt is its own entry.
    step_retry: int = 0
    # The enclosing class sweep's vector, for a step inside a swept class.
    vector_outer_index: int | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    duration_s: float | None = None
    outcome: str | None = None
    message: str | None = None
    instruments: list[InstrumentView] = []
    measurements: list[MeasurementView] = []


class RequirementSummary(BaseModel):
    """Flat HTTP shape for a part capability requirement."""

    function: str
    direction: str
    characteristic_name: str


class CapabilitySummary(BaseModel):
    """Flat HTTP shape for a station capability."""

    function: str
    direction: str
    instrument_type: str
    role: str
    channel: str | None = None


class RunView(BaseModel):
    """A complete test run with nested steps, instruments, and measurements.

    Mirrors RunStarted + RunEnded folded together (testerkit/data/events.py).
    Returned by GET /api/runs/{run_id} and MCP _get_run.
    """

    run_id: str
    session_id: str | None = None
    station_definition: str | None = None
    uut_serial_number: str | None = None
    uut_part_number: str | None = None
    part_definition: str | None = None
    fixture_definition: str | None = None
    sequence_id: str | None = None
    profile_id: str | None = None
    test_phase: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    outcome: str | None = None
    # Why the run ended early, when it did.
    message: str | None = None
    steps: list[StepView] = []


def instruments_from_records(records: list[dict[str, Any]]) -> list[InstrumentView]:
    """InstrumentViews from the run's ``instruments`` records."""
    return _instruments_from_step_rows([{"instruments": records}])


def _instruments_from_step_rows(rows: list[dict[str, Any]]) -> list[InstrumentView]:
    """Reconstruct InstrumentView list from the nested ``instruments`` list on step rows.

    All rows within a step share the same ``instruments`` list (written once per step).
    Uses the first row that has a non-empty list.
    """
    records: list[dict[str, Any]] = []
    for row in rows:
        candidate = row.get("instruments")
        if candidate:
            records = candidate
            break
    return [
        InstrumentView(
            role=str(rec.get("role") or ""),
            definition=_opt_str(rec.get("definition")),
            driver=_opt_str(rec.get("driver")),
            resource_name=_opt_str(rec.get("resource_name")),
            protocol=_opt_str(rec.get("protocol")),
            manufacturer=_opt_str(rec.get("manufacturer")),
            model=_opt_str(rec.get("model")),
            serial_number=_opt_str(rec.get("serial_number")),
            firmware=_opt_str(rec.get("firmware")),
            cal_due=_opt_str(rec.get("cal_due")),
            cal_last=_opt_str(rec.get("cal_last")),
            cal_certificate=_opt_str(rec.get("cal_certificate")),
            cal_lab=_opt_str(rec.get("cal_lab")),
            mocked=bool(rec.get("mocked")),
            connected=bool(rec.get("connected")),
            identity_source=_opt_str(rec.get("identity_source")),
            cal_source=_opt_str(rec.get("cal_source")),
        )
        for rec in records
        if rec.get("role") is not None
    ]


def _measurements_for_step(
    step_rows: list[dict[str, Any]],
) -> list[MeasurementView]:
    """Build MeasurementViews for one step from its measurement rows.

    ``inputs``/``outputs`` are already role-split dicts on each row
    (bare names, values coerced from VARCHAR by ``RunStore.get_measurements``).
    """
    return [_measurement_view(row) for row in step_rows]


def _measurement_view(row: dict[str, Any]) -> MeasurementView:
    view = MeasurementView(
        measurement_name=row.get("measurement_name") or "",
        measurement_timestamp=row.get("measurement_timestamp"),
        measurement_value=row.get("measurement_value"),
        measurement_unit=row.get("measurement_unit"),
        measurement_outcome=row.get("measurement_outcome"),
        vector_index=row.get("vector_index"),
        vector_retry=row.get("vector_retry"),
        limit_low=row.get("limit_low"),
        limit_high=row.get("limit_high"),
        limit_nominal=row.get("limit_nominal"),
        limit_comparator=row.get("limit_comparator"),
        characteristic=row.get("characteristic"),
        spec_ref=row.get("spec_ref"),
        uut_pin=row.get("uut_pin"),
        fixture_connection=row.get("fixture_connection"),
        instrument_role=row.get("instrument_role"),
        instrument_channel=row.get("instrument_channel"),
        inputs=row.get("inputs") or {},
        outputs=row.get("outputs") or {},
    )
    # A test that is not swept has no vector: its attempts are the step's.
    vector_index = row.get("vector_index")
    view._vector_index = vector_index or 0
    view._retry = row.get("step_retry" if vector_index is None else "vector_retry") or 0
    return view


def build_run_view(
    run: Any,
    steps: list[Any],
    measurement_rows: list[dict[str, Any]],
    step_records: list[dict[str, Any]] | None = None,
    *,
    include_incomplete: bool = False,
) -> RunView:
    """Compose a RunView from typed inputs.

    Args:
        run: ``RunRow`` from ``RunsQuery.get(run_id)`` — the run-level
            metadata source. Typed as ``Any`` to avoid a hard import
            cycle (``api.schemas`` is imported by paths that don't
            need ``testerkit.analysis.runs_query``).
        steps: ``list[StepRow]`` from
            ``StepsQuery.list_for_run(run_id)`` — the step list. One
            ``StepView`` is rendered per ``StepRow`` regardless of
            whether the step has measurements.
        measurement_rows: Flat measurement parquet rows (from
            ``ParquetBackend.get_measurements``). May be empty for
            setup-only / all-skipped runs.
        step_records: The run file's step rows with the instruments each step used.
        include_incomplete: Also return the steps that are running, waiting or never ran.
            Without it ``steps`` may still hold them: their readings are left out with them
            instead of showing on another step.

    Each step's ``MeasurementView``s come from ``measurement_rows``
    filtered by ``step_index``, and its instruments from its own step row.
    A step without readings still appears in the view.
    """
    # Group measurement rows by the step record that took them: a retried step has one record
    # per attempt under one step_index. Steps without measurements get an empty list — the
    # step still renders.
    #
    # Filter out the placeholder "empty row" written by
    # ``ParquetBackend._build_empty_row`` for measurement-less runs.
    # That row exists only to keep the measurement parquet schema
    # well-formed; it has no real measurement (``measurement_name``
    # is None) and shouldn't show up as a measurement in the view.
    ordered = sorted(steps, key=lambda s: s.step_index or 0)
    records = {
        (int(s.step_index or 0), s.step_path, s.step_retry or 0, s.vector_outer_index): i
        for i, s in enumerate(ordered)
    }
    at_index = {int(s.step_index or 0): i for i, s in enumerate(ordered)}
    rows_by_record: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in measurement_rows:
        if not row.get("measurement_name"):
            continue
        step_idx = int(row.get("step_index") or 0)
        key = (
            step_idx,
            row.get("step_path"),
            row.get("step_retry") or 0,
            row.get("vector_outer_index"),
        )
        # A row that matches no record exactly still shows, under its step_index.
        record = records.get(key, at_index.get(step_idx))
        if record is not None:
            rows_by_record[record].append(row)

    used = {
        (
            int(row.get("step_index") or 0),
            row.get("step_path"),
            row.get("step_retry") or 0,
            row.get("vector_outer_index"),
        ): row
        for row in step_records or []
    }

    step_views: list[StepView] = []
    for record, step in enumerate(ordered):
        if not (include_incomplete or step.is_final):
            continue
        step_idx = int(step.step_index or 0)
        step_rows = rows_by_record.get(record, [])
        key = (step_idx, step.step_path, step.step_retry or 0, step.vector_outer_index)
        step_views.append(
            StepView(
                step_name=step.step_name or "",
                step_index=step_idx,
                step_path=step.step_path or "",
                step_section=step.step_section,
                step_retry=step.step_retry or 0,
                vector_outer_index=step.vector_outer_index,
                started_at=step.started_at,
                ended_at=step.ended_at,
                duration_s=step.duration_s,
                outcome=step.outcome,
                message=step.message,
                instruments=_instruments_from_step_rows([used.get(key, {})]),
                measurements=_measurements_for_step(step_rows),
            )
        )

    return RunView(
        run_id=run.run_id or "",
        session_id=run.session_id,
        station_definition=run.station_definition,
        uut_serial_number=run.uut_serial_number,
        uut_part_number=run.uut_part_number,
        part_definition=run.part_definition,
        fixture_definition=run.fixture_definition,
        sequence_id=run.sequence_id,
        profile_id=run.profile_id,
        test_phase=run.test_phase,
        started_at=run.started_at,
        ended_at=run.ended_at,
        outcome=run.outcome,
        message=run.message,
        steps=step_views,
    )


def load_run_view(
    run_id: str,
    *,
    include_incomplete: bool = False,
    data_dir: Path | str | None = None,
) -> RunView | None:
    """Compose a RunView for ``run_id`` from typed queries + measurements.

    Single shared composition path used by:
    - ``GET /api/runs/{run_id}`` (HTTP)
    - ``testerkit`` MCP tool's ``get`` action
    - report generation in ``testerkit.reports``

    ``include_incomplete`` also returns the steps that are running, waiting or never ran.

    Returns ``None`` if the run isn't in the runs table. Callers
    decide whether that means 404 or a fallback view.
    """
    # Lazy imports — avoid circular: api.schemas is imported by paths
    # that don't always need the analysis or backends modules.
    from testerkit.analysis.runs_query import RunsQuery
    from testerkit.analysis.steps_query import StepsQuery
    from testerkit.data.backends.parquet import ParquetBackend

    runs_q = RunsQuery(_data_dir=data_dir)
    steps_q = StepsQuery(_data_dir=data_dir)
    try:
        run = runs_q.get(run_id)
        if run is None:
            return None
        run_id = run.run_id or run_id
        # Every step, so that each reading finds its own; the view leaves the unfinished out.
        steps = steps_q.list_for_run(run_id, include_incomplete=True)
    finally:
        runs_q.close()
        steps_q.close()

    backend = ParquetBackend(data_dir=data_dir)
    measurement_rows = backend.get_measurements(run_id)
    return build_run_view(
        run,
        steps,
        measurement_rows,
        backend.get_step_instruments(run_id),
        include_incomplete=include_incomplete,
    )


def load_run_steps(
    run_id: str,
    *,
    tree: bool = False,
    include_incomplete: bool = False,
    data_dir: Path | str | None = None,
) -> list[StepRow] | list[StepNode] | None:
    """The steps of a run, for ``GET /api/runs/{run_id}/steps[/tree]`` and the
    ``testerkit_steps`` MCP tool: an empty list when the run has none yet, ``None`` when there
    is no such run."""
    from testerkit.analysis.runs_query import RunsQuery
    from testerkit.analysis.steps_query import StepsQuery

    with StepsQuery(_data_dir=data_dir) as steps:
        read = steps.tree_for_run if tree else steps.list_for_run
        rows = read(run_id, include_incomplete=include_incomplete)
    if rows:
        return rows
    with RunsQuery(_data_dir=data_dir) as runs:
        return rows if runs.get(run_id) is not None else None
