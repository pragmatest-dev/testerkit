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
from testerkit.data.keyset_cursor import InvalidCursor, decode_cursor, encode_cursor
from testerkit.data.measurement_lookup import (
    FIND_PAGE_DEFAULT,
    FIND_PAGE_MAX,
    IdentityResolutionError,
    MeasurementIdentitiesPage,
    MeasurementLookup,
    narrow_hint,
    resolve_identity,
)
from testerkit.data.measurement_summary import (
    CONDITIONS_PAGE_SIZE,
    ROWS_PAGE_SIZE_DEFAULT,
    ROWS_PAGE_SIZE_MAX,
    MeasurementViewResult,
    day_period,
    summarize_conditions,
    summarize_days,
)
from testerkit.data.read_models import (
    IDENTITY_KEY_COLUMNS,
    VALUES_KEY_COLUMNS,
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
    values_row_key,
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
    ``where``, ``input_set_code`` or a cells ``cell``, paged by ``cursor`` and ``limit``. The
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
    cursor: str | None = None
    limit: int = Field(default=ROWS_PAGE_SIZE_DEFAULT, ge=1)

    @model_validator(mode="after")
    def _a_name_unless_a_cell(self) -> MeasurementRowsRequest:
        if self.cell is None and self.measurement_name is None:
            raise ValueError("measurement_name is required unless cell is given")
        return self


class MeasurementRowsResult(BaseModel):
    """One page of raw readings and where it sits in all of them: ``limit`` is the effective
    page size (a larger request is clamped to :data:`ROWS_PAGE_SIZE_MAX`); ``next_cursor`` (an
    opaque keyset token to pass back as ``cursor``) and a narrow-down ``hint`` are set when more
    rows remain."""

    model_config = ConfigDict(extra="forbid")

    data: list[InputSetValueRow]
    total: int
    limit: int
    next_cursor: str | None = None
    hint: str | None = None


def find_identities(
    q: MeasurementsQuery,
    *,
    part: str | None = None,
    station: str | None = None,
    measurement_name: str | None = None,
    step_path: str | None = None,
    name_contains: str | None = None,
    limit: int = FIND_PAGE_DEFAULT,
    cursor: str | None = None,
) -> MeasurementIdentitiesPage:
    """One bounded page of the measurement identities matching the filters: ``limit`` clamped to
    :data:`FIND_PAGE_MAX`, then the identities after the keyset ``cursor`` (the six-column sort
    key of the last identity of the previous page). The filters, the keyset WHERE and the LIMIT
    all run in the SQL read, which asks for one identity more than the page to know whether
    more remain; the ``total`` is counted in SQL. Raises :class:`MeasurementRefusal` for a
    cursor that is not a key of this read."""
    effective = max(1, min(limit, FIND_PAGE_MAX))
    after = None
    if cursor is not None:
        try:
            after = decode_cursor(cursor, expected_len=len(IDENTITY_KEY_COLUMNS))
            found = q.measurement_identities(
                part=part,
                station=station,
                measurement_name=measurement_name,
                step_path=step_path,
                name_contains=name_contains,
                after=after,
                limit=effective + 1,
            )
        except (InvalidCursor, ValueError) as exc:
            raise MeasurementRefusal(
                request_refusal(("cursor",), f"{exc}; pass the next_cursor of a previous page.")
            ) from exc
    else:
        found = q.measurement_identities(
            part=part,
            station=station,
            measurement_name=measurement_name,
            step_path=step_path,
            name_contains=name_contains,
            limit=effective + 1,
        )
    total = q.measurement_identities_count(
        part=part,
        station=station,
        measurement_name=measurement_name,
        step_path=step_path,
        name_contains=name_contains,
    )
    page = found[:effective]
    more = len(found) > effective
    return MeasurementIdentitiesPage(
        data=page,
        total=total,
        limit=effective,
        next_cursor=(
            encode_cursor([getattr(page[-1], column) for column in IDENTITY_KEY_COLUMNS])
            if more
            else None
        ),
        hint=(
            narrow_hint(
                len(page),
                total,
                "cursor=next_cursor",
                "name_contains, measurement_name, step_path, uut_part_number or station_hostname",
            )
            if more
            else None
        ),
    )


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
        last_day = q.input_set_last_day(reading) if request.until is None else None
        period = day_period(request.since, request.until, last_day)
        days = q.input_set_days(reading, period=period)
        _refuse_if(cells_limit_refusal(len(days)))
        return summarize_days(
            identity,
            days,
            sets,
            since=request.since,
            until=request.until,
            matched_input_sets=matched,
            period=period,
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
    existing ``input_set_values`` read) and return one page after ``cursor``
    (``limit`` clamped to :data:`ROWS_PAGE_SIZE_MAX`). The page is keyset-paged: a cursor is the
    sort key of the last row sent, and its keyset WHERE and the LIMIT go into the SQL read of each
    input set; the total is counted in SQL."""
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
    reads: list[InputSetValuesRequest] = []
    for code in codes:
        try:
            reads.append(_values_request(request, identity, code))
        except ValidationError as exc:
            raise MeasurementRefusal(
                RequestNotValidResponse.from_validation_errors(exc.errors()).model_dump(mode="json")
            ) from exc
    limit = min(request.limit, ROWS_PAGE_SIZE_MAX)
    first, after = 0, None
    if request.cursor is not None:
        try:
            values = decode_cursor(request.cursor, expected_len=len(VALUES_KEY_COLUMNS) + 1)
            first = codes.index(values[0])
        except (InvalidCursor, ValueError) as exc:
            raise MeasurementRefusal(
                request_refusal(("cursor",), f"{exc}; pass the next_cursor of a previous page.")
            ) from exc
        after = values[1:]
    total = sum(q.input_set_values_count(read) for read in reads)
    found: list[tuple[str, InputSetValueRow]] = []
    try:
        for index in range(first, len(reads)):
            if len(found) > limit:
                break
            rows = q.input_set_values(
                reads[index],
                limit=limit + 1 - len(found),
                after=after if index == first else None,
            )
            found.extend((codes[index], row) for row in rows)
    except ValueError as exc:  # a cursor whose values are not this read's key types
        raise MeasurementRefusal(request_refusal(("cursor",), str(exc))) from exc
    more = len(found) > limit
    page = found[:limit]
    return MeasurementRowsResult(
        data=[row for _, row in page],
        total=total,
        limit=limit,
        next_cursor=encode_cursor([page[-1][0], *values_row_key(page[-1][1])]) if more else None,
        hint=(
            narrow_hint(
                len(page),
                total,
                "cursor=next_cursor",
                "where, input_set_code, day, uut_part_number, station_hostname, test_phase "
                "or a shorter window",
            )
            if more
            else None
        ),
    )
