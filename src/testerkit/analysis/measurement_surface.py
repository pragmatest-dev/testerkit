"""The measurement surface behind ``find`` / ``view`` / ``rows`` (docs/48 2026-12-13, MCP
measurement surface): resolve a measurement by name, then read it through the Query API.

One implementation for the local HTTP routes, the MCP tools and the CLI. Each function raises
:class:`MeasurementRefusal` (a 422 problem body) for a request it cannot answer.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.data.input_value_match import WhereRefused, WhereValue, match_input_sets
from testerkit.data.measurement_lookup import (
    IdentityResolutionError,
    MeasurementLookup,
    resolve_identity,
)
from testerkit.data.measurement_summary import (
    CONDITIONS_PAGE_SIZE,
    ROWS_PAGE_SIZE_DEFAULT,
    MeasurementViewResult,
    summarize_conditions,
    summarize_days,
)
from testerkit.data.read_models import (
    FieldRef,
    InputSetCell,
    InputSetCellsRequest,
    InputSetsCatalogRow,
    InputSetValueRow,
    InputSetValuesRequest,
    MeasurementIdentity,
    cells_limit_refusal,
    request_refusal,
    trend_codes_refusal,
)
from testerkit.models.config_problem import RequestNotValidResponse

Where = dict[str, WhereValue | list[WhereValue]]


class MeasurementRefusal(Exception):
    """A request the surface will not answer: ``body`` is the 422 problem object."""

    def __init__(self, body: dict[str, Any]):
        super().__init__(str(body.get("detail", body)))
        self.body = body


class MeasurementViewRequest(MeasurementLookup):
    """``POST /metrics/measurement-view``: name a measurement (``measurement_name`` plus the
    fields that tell same-named ones apart), a window of station days, and optionally the input
    values (``where``) and scope to read. ``by`` is ``condition`` (the worst conditions first,
    ``offset`` pages them) or ``day`` (one to ten input sets, per day or per week)."""

    since: date
    until: date | None = None
    test_phase: list[str] | None = None
    sequence_id: str | None = None
    include_retried: bool = False
    input_set_codes: list[str] | None = None
    where: Where | None = None
    by: Literal["condition", "day"] = "condition"
    offset: int = Field(default=0, ge=0)


class MeasurementRowsRequest(MeasurementLookup):
    """``POST /metrics/measurement-rows``: the raw readings of the input sets named by
    ``where``, ``input_set_code`` or a cells ``cell``, paged by ``offset`` and ``limit``. The
    other fields are those of ``/metrics/input-set-values``. With a ``cell`` the measurement
    is the cell's: ``measurement_name`` and the other identity fields may be left out, and when
    given must equal the cell's."""

    measurement_name: str | None = None  # type: ignore[assignment]  # not needed with a cell
    since: date
    until: date | None = None
    day: date | None = None
    test_phase: list[str] | None = None
    sequence_id: str | None = None
    include_retried: bool = False
    include: list[FieldRef] | None = None
    outcome: str | None = None
    limit_low: float | None = Field(default=None, allow_inf_nan=False)
    limit_high: float | None = Field(default=None, allow_inf_nan=False)
    limit_comparator: str | None = None
    input_set_code: str | None = None
    where: Where | None = None
    cell: InputSetCell | None = None
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=ROWS_PAGE_SIZE_DEFAULT, ge=1)

    @model_validator(mode="after")
    def _a_name_unless_a_cell(self) -> MeasurementRowsRequest:
        if self.cell is None and self.measurement_name is None:
            raise ValueError("measurement_name is required unless cell is given")
        return self


class MeasurementRowsResult(BaseModel):
    """One page of raw readings and where it sits in all of them."""

    model_config = ConfigDict(extra="forbid")

    data: list[InputSetValueRow]
    total: int
    offset: int
    limit: int


def _resolve(q: MeasurementsQuery, lookup: MeasurementLookup) -> MeasurementIdentity:
    rows = q.measurement_identities(part=lookup.uut_part_number, station=lookup.station_hostname)
    try:
        return resolve_identity(rows, lookup)
    except IdentityResolutionError as exc:
        raise MeasurementRefusal(request_refusal(("measurement_name",), str(exc))) from exc


def _chosen(sets: list[InputSetsCatalogRow], where: Where | None) -> list[str] | None:
    """The codes ``where`` chooses among ``sets``, or none when no ``where`` is given."""
    if where is None:
        return None
    try:
        return match_input_sets(sets, where)
    except WhereRefused as exc:
        raise MeasurementRefusal(request_refusal(("where",), str(exc))) from exc


def _refuse_if(body: dict[str, Any] | None) -> None:
    if body is not None:
        raise MeasurementRefusal(body)


def measurement_view(
    q: MeasurementsQuery, request: MeasurementViewRequest
) -> MeasurementViewResult:
    """Resolve the measurement, read its cells (``by="condition"``) or day rows
    (``by="day"``) under the chart limits, and summarize them within the byte budget."""
    identity = _resolve(q, request)
    sets = q.input_sets(identity)
    chosen = _chosen(sets, request.where)
    codes = request.input_set_codes
    if chosen is not None:
        codes = [c for c in chosen if codes is None or c in codes]
        if not codes:
            raise MeasurementRefusal(
                request_refusal(
                    ("input_set_codes",),
                    "none of the input sets chosen by where is in input_set_codes "
                    f"({', '.join(request.input_set_codes or [])}); drop one of the two or "
                    "give codes that where chooses.",
                )
            )
    reading = InputSetCellsRequest(
        step_path=identity.step_path,
        measurement_name=identity.measurement_name,
        characteristic=identity.characteristic,
        uut_pin=identity.uut_pin,
        since=request.since,
        until=request.until,
        uut_part_number=request.uut_part_number,
        station_hostname=request.station_hostname,
        test_phase=request.test_phase,
        sequence_id=request.sequence_id,
        input_set_codes=codes,
        include_retried=request.include_retried,
    )
    matched = len(codes) if codes is not None else len(sets)
    if request.by == "day":
        _refuse_if(trend_codes_refusal(codes))
        days = q.input_set_days(reading)
        _refuse_if(cells_limit_refusal(len(days)))
        return summarize_days(
            identity,
            days,
            sets,
            since=request.since,
            until=request.until,
            matched_input_sets=matched,
            offset=request.offset,
        )
    cells = q.input_set_cells(reading)
    _refuse_if(cells_limit_refusal(len(cells)))
    return summarize_conditions(
        identity,
        cells,
        sets,
        since=request.since,
        until=request.until,
        matched_input_sets=matched,
        offset=request.offset,
        top=CONDITIONS_PAGE_SIZE,
    )


def _cell_identity(request: MeasurementRowsRequest, cell: InputSetCell) -> MeasurementIdentity:
    """The cell's measurement; any identity field the request names must equal it."""
    if cell.step_path is None or cell.measurement_name is None:
        raise MeasurementRefusal(
            request_refusal(("cell",), "cell has no step_path or measurement_name")
        )
    identity = MeasurementIdentity(
        step_path=cell.step_path,
        measurement_name=cell.measurement_name,
        characteristic=cell.characteristic,
        uut_pin=cell.uut_pin,
    )
    for field in ("measurement_name", "step_path", "characteristic", "uut_pin"):
        named, recorded = getattr(request, field), getattr(identity, field)
        if named is not None and named != recorded:
            raise MeasurementRefusal(
                request_refusal(
                    (field,), f"{field} {named!r} is not the cell's ({recorded!r}); drop it."
                )
            )
    return identity


def _lookup(request: MeasurementRowsRequest) -> MeasurementLookup:
    return MeasurementLookup(
        measurement_name=request.measurement_name or "",
        step_path=request.step_path,
        characteristic=request.characteristic,
        uut_pin=request.uut_pin,
        uut_part_number=request.uut_part_number,
        station_hostname=request.station_hostname,
    )


def _values_request(
    request: MeasurementRowsRequest, identity: MeasurementIdentity, code: str
) -> InputSetValuesRequest:
    """The ``input_set_values`` read of one input set. A limit set is named (a null counts) only
    when the request names one of its three fields."""

    def build(**limit_set: Any) -> InputSetValuesRequest:
        return InputSetValuesRequest(
            step_path=identity.step_path,
            measurement_name=identity.measurement_name,
            characteristic=identity.characteristic,
            uut_pin=identity.uut_pin,
            input_set_code=code,
            since=request.since,
            until=request.until,
            day=request.day,
            uut_part_number=request.uut_part_number,
            station_hostname=request.station_hostname,
            test_phase=request.test_phase,
            sequence_id=request.sequence_id,
            include_retried=request.include_retried,
            include=request.include,
            outcome=request.outcome,
            cell=request.cell,
            **limit_set,
        )

    if request.model_fields_set & {"limit_low", "limit_high", "limit_comparator"}:
        return build(
            limit_low=request.limit_low,
            limit_high=request.limit_high,
            limit_comparator=request.limit_comparator,
        )
    return build()


def measurement_rows(
    q: MeasurementsQuery, request: MeasurementRowsRequest
) -> MeasurementRowsResult:
    """Resolve the measurement, read the raw rows of the input sets the request names (the
    existing ``input_set_values`` read), and return the page ``offset`` .. ``offset + limit``."""
    named = [
        n
        for n, given in (
            ("where", request.where is not None),
            ("input_set_code", request.input_set_code is not None),
            ("cell", request.cell is not None),
        )
        if given
    ]
    if len(named) != 1:
        raise MeasurementRefusal(
            request_refusal(
                (),
                "name the condition with exactly one of where, input_set_code or cell"
                + (f"; got {named}." if named else "."),
            )
        )
    if request.cell is not None:
        identity = _cell_identity(request, request.cell)
        codes = [request.cell.input_set_code]
    else:
        identity = _resolve(q, _lookup(request))
        if request.input_set_code is not None:
            codes = [request.input_set_code]
        else:
            codes = _chosen(q.input_sets(identity), request.where) or []
    rows: list[InputSetValueRow] = []
    for code in codes:
        try:
            values = _values_request(request, identity, code)
        except ValidationError as exc:
            raise MeasurementRefusal(
                RequestNotValidResponse.from_validation_errors(exc.errors()).model_dump(mode="json")
            ) from exc
        rows.extend(q.input_set_values(values))
    page = rows[request.offset : request.offset + request.limit]
    return MeasurementRowsResult(
        data=page, total=len(rows), offset=request.offset, limit=request.limit
    )
