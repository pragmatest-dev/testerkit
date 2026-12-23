"""Wire DTOs for one run's detail.

The nested shape of a run as a caller reads it: the run, each attempt of each step, and the
readings that attempt took. Field names are the stored column names; which columns are left out
is a choice, listed in ``tests/test_api/test_run_detail.py``.

:func:`build_run_view` composes it from a RunRow, the run's StepRows (one per attempt), its
measurement rows and its instrument rows. Each is read on its own, so a run without measurements
(setup-only / all-skipped) still renders its step list.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from testerkit.data._sql_helpers import sql_escape

if TYPE_CHECKING:
    from testerkit.analysis.runs_query import RunRow
    from testerkit.analysis.steps_query import StepRow


def _opt_str(v: Any) -> str | None:
    return str(v) if v else None


class InstrumentView(BaseModel):
    """An instrument the run used.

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
    """One reading, under the step attempt that took it. Run and step fields are not repeated."""

    measurement_name: str
    measurement_timestamp: datetime | None = None
    measurement_value: float | None = None
    measurement_unit: str | None = None
    measurement_outcome: str | None = None
    # Which sweep point of the attempt, and which in-body retry of that point.
    vector_index: int | None = None
    vector_retry: int | None = None
    limit_low: float | None = None
    limit_high: float | None = None
    limit_nominal: float | None = None
    limit_comparator: str | None = None
    characteristic: str | None = None
    spec_ref: str | None = None
    # Per-measurement signal path (distinct from the run's instruments list)
    uut_pin: str | None = None
    fixture_connection: str | None = None
    instrument_role: str | None = None
    instrument_channel: str | None = None
    # Typed dicts decoded from the query-time inputs_map/outputs_map (one per role)
    inputs: dict[str, Any] = {}
    outputs: dict[str, Any] = {}


class StepView(BaseModel):
    """One attempt of a step, with the measurements that attempt took."""

    step_name: str
    step_index: int
    step_path: str = ""
    # "setup", "steps" or "cleanup" for a sequence run; None for plain pytest and older runs.
    step_section: str | None = None
    # 0 for the first attempt, N for the Nth retry; each attempt is its own entry.
    step_retry: int = 0
    # The enclosing class sweep's point, for a step inside a swept class.
    vector_outer_index: int | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    duration_s: float | None = None
    outcome: str | None = None
    # Why the attempt ended as it did (error text, skip reason), when one was stated.
    message: str | None = None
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
    """A test run with its instruments, its steps (one entry per attempt) and their measurements.

    ``instruments`` is filled when the run has ended.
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
    instruments: list[InstrumentView] = []
    steps: list[StepView] = []


def _instrument_views(rows: list[dict[str, Any]]) -> list[InstrumentView]:
    """The run's instruments, one per role, from rows of the ``instruments`` view."""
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
        for rec in rows
        if rec.get("role") is not None
    ]


def _measurements_for_step(
    step_rows: list[dict[str, Any]],
) -> list[MeasurementView]:
    """Build MeasurementViews for one step from its measurement rows.

    ``inputs``/``outputs`` are already role-split dicts on each row
    (bare names, values coerced from VARCHAR by ``RunStore.get_measurements``).
    """
    return [
        MeasurementView(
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
        for row in step_rows
    ]


def _attempt_key(step_path: Any, step_retry: Any, vector_outer_index: Any) -> tuple[str, int, Any]:
    """The key one step attempt has within a run (``STEPS_KEY`` without ``run_id``)."""
    return (step_path or "", int(step_retry or 0), vector_outer_index)


def build_run_view(
    run: RunRow,
    steps: list[StepRow],
    measurement_rows: list[dict[str, Any]],
    instrument_rows: list[dict[str, Any]],
) -> RunView:
    """Compose a RunView from one run's rows.

    One ``StepView`` per ``StepRow`` (each attempt is a row), with the measurements that attempt
    took; an attempt that took none has an empty list.
    """
    # ``ParquetBackend._build_empty_row`` writes a row without a ``measurement_name`` for a
    # measurement-less run; it is not a measurement.
    rows_by_attempt: dict[tuple[str, int, Any], list[dict[str, Any]]] = defaultdict(list)
    for row in measurement_rows:
        if row.get("measurement_name"):
            key = _attempt_key(
                row.get("step_path"), row.get("step_retry"), row.get("vector_outer_index")
            )
            rows_by_attempt[key].append(row)

    step_views = [
        StepView(
            step_name=step.step_name or "",
            step_index=int(step.step_index or 0),
            step_path=step.step_path or "",
            step_section=step.step_section,
            step_retry=int(step.step_retry or 0),
            vector_outer_index=step.vector_outer_index,
            started_at=step.started_at,
            ended_at=step.ended_at,
            duration_s=step.duration_s,
            outcome=step.outcome,
            message=step.message,
            measurements=_measurements_for_step(
                rows_by_attempt.get(
                    _attempt_key(step.step_path, step.step_retry, step.vector_outer_index), []
                )
            ),
        )
        for step in sorted(steps, key=lambda s: s.step_index or 0)
    ]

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
        instruments=_instrument_views(instrument_rows),
        steps=step_views,
    )


def load_run_view(
    run_id: str,
    *,
    data_dir: Path | str | None = None,
) -> RunView | None:
    """Compose a RunView for ``run_id`` from typed queries + measurements.

    Single shared composition path used by:
    - ``GET /api/runs/{run_id}`` (HTTP)
    - ``testerkit`` MCP tool's ``get`` action
    - report generation in ``testerkit.reports``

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
        steps = steps_q.list_for_run(run_id)
        instrument_rows = runs_q._query_dicts(  # noqa: SLF001 — direct SQL is the escape hatch
            f"SELECT * FROM instruments WHERE run_id = '{sql_escape(run.run_id or '')}' "
            "ORDER BY role"
        )
    finally:
        runs_q.close()
        steps_q.close()

    backend = ParquetBackend(data_dir=data_dir)
    measurement_rows = backend.get_measurements(run_id)
    return build_run_view(run, steps, measurement_rows, instrument_rows)
