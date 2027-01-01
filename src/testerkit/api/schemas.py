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

import logging
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any
from uuid import UUID

from pydantic import BaseModel, Field, PrivateAttr

from testerkit.data._json_numbers import SPELLED, Number
from testerkit.data.event_store import EventStore
from testerkit.data.index_wait import IndexNotReadyError

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from testerkit.analysis.steps_query import StepNode, StepRow


def _opt_str(v: Any) -> str | None:
    return str(v) if v else None


class RunWarning(BaseModel):
    """A warning of TesterKit during a run (the run's ``warning.raised`` events)."""

    message: str = Field(description="Text of the warning.")
    step_path: str | None = Field(
        default=None, description="Path of the step that it belongs to; empty outside a step."
    )
    step_index: int | None = Field(
        default=None,
        description="Position of the step in the run, counted from 0; empty outside a step.",
    )


def load_run_warnings(run_id: str, *, data_dir: Path | str | None = None) -> list[RunWarning]:
    """The warnings of the run, oldest first; none when its events are no longer kept or
    cannot be read."""
    try:
        store = EventStore(_data_dir=Path(data_dir) if data_dir else None)
        try:
            events = store.events(run_id=UUID(run_id), event_type="warning.raised")
        finally:
            store.close()
    except IndexNotReadyError:
        raise
    except Exception:  # noqa: BLE001 — the run is shown without them
        logger.warning("The warnings of run %s could not be read", run_id, exc_info=True)
        return []
    return [RunWarning.model_validate(event) for event in events]


class InstrumentView(BaseModel):
    """An instrument as connected during a test step.

    Mirrors the run's ``instruments`` entry (``INSTRUMENT_STRUCT_FIELDS``).
    """

    role: str = Field(description="Role of the instrument on the station, such as `dmm`.")
    definition: str | None = Field(default=None, description="Instrument definition of the role.")
    driver: str | None = Field(default=None, description="Import path of the driver.")
    resource_name: str | None = Field(default=None, description="Address of the instrument.")
    protocol: str | None = Field(
        default=None, description="How the instrument is connected, such as `visa` or `serial`."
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
    mocked: bool = Field(
        default=False, description="True when a mock was used in place of the instrument."
    )
    connected: bool = Field(
        default=False,
        description=(
            "True: the instrument was connected. Runs of 0.7 and earlier also hold `false`, "
            "for an instrument of the station that nothing connected."
        ),
    )
    identity_source: str | None = Field(
        default=None,
        description=(
            "Where the serial number came from: `reported` by the instrument, `config` or `none`."
        ),
    )
    cal_source: str | None = Field(
        default=None,
        description=(
            "Where the calibration date came from: `reported` by the instrument, `config` "
            "or `none`."
        ),
    )


class MeasurementView(BaseModel):
    """A single measurement.

    One stored measurement row under its column names (Y208), minus step context
    (lifted to StepView).
    """

    measurement_name: str = Field(description="Name of the measurement.")
    measured_at: datetime | None = Field(
        default=None, description="When the value was read, in UTC."
    )
    measurement_value: Number | None = Field(default=None, description="Value that was read.")
    measurement_unit: str | None = Field(default=None, description="Unit of the value.")
    measurement_outcome: str | None = Field(
        default=None,
        description="Result of the measurement; `done` means that no limit was checked.",
    )
    vector_index: int | None = Field(
        default=None, description="Number of the vector within the step, counted from 0."
    )
    vector_retry: int | None = Field(
        default=None,
        description="Attempt of the vector: 0 for the first one, 1 for the first retry.",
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
    # Per-measurement signal path (distinct from per-step instruments list)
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
    # Typed dicts decoded from the query-time inputs_map/outputs_map (one per role)
    inputs: Annotated[dict[str, Any], SPELLED] = Field(
        default={}, description="Conditions and other inputs, by name."
    )
    outputs: Annotated[dict[str, Any], SPELLED] = Field(
        default={}, description="Values that the test recorded without judging them, by name."
    )
    # Which vector and attempt took the reading, for the CSV report; not part of the view.
    _vector_index: int = PrivateAttr(default=0)
    _retry: int = PrivateAttr(default=0)


class StepView(BaseModel):
    """A test step with its instruments and measurements.

    Mirrors StepStarted + StepEnded folded together (testerkit/data/events.py).
    """

    step_name: str = Field(description="Name of the step.")
    step_index: int = Field(description="Position of the step in the run, counted from 0.")
    step_path: str = Field(
        default="",
        description=(
            "Path of the step: the names of the steps around it and its own, joined with `/`."
        ),
    )
    step_section: str | None = Field(
        default=None,
        description=(
            "Part of the sequence that the step belongs to: `setup`, `main` (the `steps` "
            "list) or `cleanup`; empty without a sequence."
        ),
    )
    step_target: str | None = Field(
        default=None, description="What the step runs, such as a test function with its file."
    )
    step_retry: int = Field(
        default=0, description="Attempt of the step: 0 for the first one, 1 for the first retry."
    )
    vector_outer_index: int | None = Field(
        default=None,
        description=(
            "Number of the enclosing step's vector, when that step is repeated with several values."
        ),
    )
    started_at: datetime | None = Field(default=None, description="When the step started, in UTC.")
    ended_at: datetime | None = Field(default=None, description="When the step ended, in UTC.")
    duration_seconds: float | None = Field(default=None, description="Duration in seconds.")
    outcome: str | None = Field(default=None, description="Result of the step.")
    message: str | None = Field(
        default=None,
        description=(
            "Reason for the result, such as the text of an error or why the step was "
            "skipped; empty when there is none."
        ),
    )
    instruments: list[InstrumentView] = Field(
        default=[], description="Instruments that the step used."
    )
    measurements: list[MeasurementView] = Field(default=[], description="Measurements of the step.")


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

    run_id: str = Field(description="Id of the run.")
    session_id: str | None = Field(
        default=None, description="Id of the session that the run belongs to."
    )
    station_definition: str | None = Field(
        default=None,
        description=(
            "Station definition that the run used: its file name in `stations/` without `.yaml`."
        ),
    )
    uut_serial_number: str | None = Field(default=None, description="Serial number of the unit.")
    uut_part_number: str | None = Field(default=None, description="Part number of the unit.")
    part_definition: str | None = Field(
        default=None,
        description=(
            "Part definition that the run used: its file name in `parts/` without `.yaml`."
        ),
    )
    fixture_definition: str | None = Field(
        default=None,
        description=(
            "Fixture definition that the run used: its file name in `fixtures/` without `.yaml`."
        ),
    )
    sequence_id: str | None = Field(
        default=None, description="Sequence that the run used; empty without one."
    )
    profile_id: str | None = Field(
        default=None, description="Profile that the run used; empty without one."
    )
    test_phase: str | None = Field(
        default=None, description="Phase of the run, such as `development` or `production`."
    )
    run_rehearsal: bool | None = Field(
        default=None, description="True for a rehearsal; empty for every other run."
    )
    started_at: datetime | None = Field(default=None, description="When the run started, in UTC.")
    ended_at: datetime | None = Field(
        default=None, description="When the run ended, in UTC; empty until then."
    )
    outcome: str | None = Field(
        default=None,
        description=(
            "Result of the run: `passed`, `failed`, `errored`, `skipped`, `done`, "
            "`terminated` or `aborted`; empty while it is running."
        ),
    )
    message: str | None = Field(
        default=None, description="Why the run ended early; empty for a normal end."
    )
    steps: list[StepView] = Field(default=[], description="Steps of the run, in order.")
    warnings: list[RunWarning] = Field(
        default=[], description="Warnings of TesterKit during the run, oldest first."
    )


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
    (bare names, with their saved types, from ``RunStore.get_measurements``).
    """
    return [_measurement_view(row) for row in step_rows]


def _measurement_view(row: dict[str, Any]) -> MeasurementView:
    view = MeasurementView(
        measurement_name=row.get("measurement_name") or "",
        measured_at=row.get("measured_at"),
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
        include_incomplete: Also return the steps that are running or have not started.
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
        (
            int(s.step_index or 0),
            s.step_path,
            s.step_target,
            s.step_retry or 0,
            s.vector_outer_index,
        ): i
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
            row.get("step_target"),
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
            row.get("step_target"),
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
        key = (
            step_idx,
            step.step_path,
            step.step_target,
            step.step_retry or 0,
            step.vector_outer_index,
        )
        step_views.append(
            StepView(
                step_name=step.step_name or "",
                step_index=step_idx,
                step_path=step.step_path or "",
                step_section=step.step_section,
                step_target=step.step_target,
                step_retry=step.step_retry or 0,
                vector_outer_index=step.vector_outer_index,
                started_at=step.started_at,
                ended_at=step.ended_at,
                duration_seconds=step.duration_seconds,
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
        run_rehearsal=run.run_rehearsal,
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

    ``include_incomplete`` also returns the steps that are running or have not started.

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
    view = build_run_view(
        run,
        steps,
        measurement_rows,
        backend.get_step_instruments(run_id),
        include_incomplete=include_incomplete,
    )
    view.warnings = load_run_warnings(run_id, data_dir=data_dir)
    return view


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
