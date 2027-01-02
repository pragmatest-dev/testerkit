"""Measurements — one measurement across runs, drawn cell by cell (D28).

Pick a measurement, narrow the window, then read it through one of four presets:
Conditions (one cell per input set, the default when the inputs vary), Multi-vari (panels by a
second input), Trend (calendar days of the selected input sets, the default when only one
exists) and Stations. Every cell is drawn from its stored summary (min-max bar, ±std box, mean
tick, failure count) and the table beneath lists the cells worst first, with margin. Clicking
a cell opens its trend by day, a day opens its raw values, and a raw row opens its run.

Everything is read through ``MeasurementsQuery`` (cells, per-day cells, input sets,
measurement identities, raw values); the page never reads the index directly. All state is
mirrored into the URL.
"""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, TypeVar

from fastapi import Request
from nicegui import run, ui

from testerkit.analysis.measurement_facets import FieldRef, FieldRole
from testerkit.analysis.measurements_query import IncludeFieldTypeError, MeasurementsQuery
from testerkit.analysis.runs_query import RunsQuery
from testerkit.config_errors import ConfigError
from testerkit.data._flight_errors import FlightPermanentError, FlightQueryError
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.event_store import EventStore
from testerkit.data.models import Outcome
from testerkit.data.read_models import (
    InputSetCell,
    InputSetCellsRequest,
    InputSetsCatalogRow,
    InputSetValueRow,
    InputSetValuesRequest,
    MeasurementCombinationsCatalogRow,
    MeasurementDaySummaryRow,
    MeasurementIdentity,
)
from testerkit.data.step_names import with_files
from testerkit.ui.pages.explore_chart import (
    ChartPlan,
    build_option,
    build_parametric_plan,
    build_trend_plan,
    raw_box_option,
)
from testerkit.ui.pages.explore_model import (
    CONNECT_LABELS,
    DEFAULT_WINDOW_DAYS,
    DEVELOPMENT_HIDDEN_LABEL,
    DEVELOPMENT_ONLY_NOTE,
    GROUP_BY_LABELS,
    NO_VALUE,
    OVERLAY_LIMIT,
    PHASE_ALL,
    PRESET_LABELS,
    PRESETS,
    Cell,
    DevelopmentView,
    ExploreState,
    InputSetInfo,
    Prompt,
    apply_selection,
    cell_limit_prompt,
    default_x,
    development_view,
    drop_development,
    effective_group,
    facet_prompt,
    format_value,
    is_numeric,
    keep_outcomes,
    margin,
    merge_cells,
    no_match_prompt,
    overlay_day_cells,
    parse_input_set,
    phases_from_storage,
    phases_to_storage,
    picked_phases,
    preset_availability,
    rematch_cell,
    resolve_preset,
    rows_of_group,
    set_label,
    state_from_query,
    state_to_params,
    station_group_columns,
    trend_prompt,
    value_options,
    varying_inputs,
    worst_first,
)
from testerkit.ui.shared.components import (
    data_table,
    filter_row,
    format_datetime,
    multi_select_filter,
    page_header,
    page_layout,
    push_url_state,
    refresh_button,
    render_definition_error,
    render_no_data_card,
    render_skeleton,
    station_date_input,
    subscribe_with_refresh,
    table_col,
)
from testerkit.ui.shared.layout import create_layout
from testerkit.ui.shared.services import phase_options

logger = logging.getLogger(__name__)

# The browser-storage key of the viewer's Phase choice (the URL still wins when it names one).
_PHASE_STORAGE_KEY = "testerkit.explore.phases"


# ---------------------------------------------------------------------------
# Identities
# ---------------------------------------------------------------------------


def identity_key(identity: MeasurementIdentity) -> str:
    """A stable text key for a measurement identity (step, its test, name, characteristic and
    pin)."""
    return "\x1f".join(
        [
            identity.step_path,
            identity.step_target or "",
            identity.measurement_name,
            identity.characteristic or "",
            identity.uut_pin or "",
        ]
    )


def identity_options(rows: list[MeasurementCombinationsCatalogRow]) -> dict[str, str]:
    """The picker's options, ``{key: label}``, sorted by label: ``v_out · OUT1`` (name, then
    pin, then characteristic). A name that is not unique across steps carries its step, with
    the file where two files have that step."""
    seen: dict[str, MeasurementIdentity] = {}
    for r in rows:
        if r.step_path is None or r.measurement_name is None:
            continue
        ident = MeasurementIdentity(
            step_path=r.step_path,
            step_target=r.step_target,
            measurement_name=r.measurement_name,
            characteristic=r.characteristic,
            uut_pin=r.uut_pin,
        )
        seen[identity_key(ident)] = ident

    def base(i: MeasurementIdentity) -> str:
        return " · ".join(p for p in (i.measurement_name, i.uut_pin, i.characteristic) if p)

    labels: dict[str, list[str]] = {}
    for key, ident in seen.items():
        labels.setdefault(base(ident), []).append(key)
    steps = dict(
        zip(seen, with_files([(i.step_path, i.step_target) for i in seen.values()]), strict=True)
    )
    options = {
        key: base(ident) if len(labels[base(ident)]) == 1 else f"{base(ident)} ({steps[key]})"
        for key, ident in seen.items()
    }
    return dict(sorted(options.items(), key=lambda kv: (kv[1], kv[0])))


def identity_from_key(key: str) -> MeasurementIdentity:
    step, target, name, char, pin = key.split("\x1f")
    return MeasurementIdentity(
        step_path=step,
        step_target=target or None,
        measurement_name=name,
        characteristic=char or None,
        uut_pin=pin or None,
    )


def state_identity(state: ExploreState) -> MeasurementIdentity:
    return MeasurementIdentity(
        step_path=state.step_path,
        step_target=state.step_target or None,
        measurement_name=state.measurement_name,
        characteristic=state.characteristic,
        uut_pin=state.uut_pin,
    )


def pick_identity(state: ExploreState, options: dict[str, str]) -> MeasurementIdentity | None:
    """The identity the page shows: the URL's when it exists, else the first by label (the
    picker's catalog is count-free, so the default is alphabetical). A URL that names no test
    takes the first one of its step."""
    if state.step_path and state.measurement_name:
        wanted = state_identity(state)
        if identity_key(wanted) in options:
            return wanted
        if not wanted.step_target:
            for key in options:
                found = identity_from_key(key)
                if found.model_copy(update={"step_target": None}) == wanted:
                    return found
    return identity_from_key(next(iter(options))) if options else None


# ---------------------------------------------------------------------------
# Fetch — Query API only; safe to call through run.io_bound
# ---------------------------------------------------------------------------


@dataclass
class CatalogData:
    identities: list[MeasurementCombinationsCatalogRow]
    phases: list[str]


@dataclass
class ViewData:
    """What one fetch brings: the window's cells, the input sets they refer to, and the
    development rule's state."""

    sets: dict[str, InputSetInfo]
    rows: list[InputSetCell]  # the cells to draw: development already dropped when hidden
    development: DevelopmentView
    window: tuple[str, str | None]
    request: InputSetCellsRequest
    day_label: str  # the trend axis name: how the stations in view cut their days
    step_target: str | None = None  # the test shown, for a run without a sequence


def _fetch_catalog(data_dir: str, asked: Sequence[str] = ()):
    """Every measurement identity (with the parts and stations that recorded it) and the
    phases to offer (``asked``: the address's). The picker narrows these rows on the page.
    Phases come from the runs (the same list as the Results filter): a phase is run-level,
    and grouping every measurement for it grew with all history."""
    with MeasurementsQuery(_data_dir=data_dir) as q:
        identities = q.measurement_identities()
    with RunsQuery(_data_dir=data_dir) as rq:
        phases = rq.distinct_filter_values()["test_phase"]
    return CatalogData(identities=identities, phases=phase_options(phases, asked))


def _definition_text(definition: str) -> str:
    """The station definition in the "no readings" sentence, when the page filters by one."""
    return f", station definition {definition}" if definition else ""


def identity_rows_for(
    rows: list[MeasurementCombinationsCatalogRow], part: str, hostname: str, definition: str
) -> list[MeasurementCombinationsCatalogRow]:
    """The catalog rows recorded under ``part``, ``hostname`` and ``definition`` (each may be
    empty)."""
    return [
        r
        for r in rows
        if (not part or r.uut_part_number == part)
        and (not hostname or r.station_hostname == hostname)
        and (not definition or r.station_definition == definition)
    ]


def window_of(state: ExploreState, today: date | None = None) -> tuple[str, str | None]:
    """The window every preset shares: Since defaults to 90 days back (D7)."""
    since = (
        state.since
        or ((today or datetime.now(UTC).date()) - timedelta(days=DEFAULT_WINDOW_DAYS)).isoformat()
    )
    return since, state.until or None


def cells_request(
    state: ExploreState, window: tuple[str, str | None], phases: list[str] | None
) -> InputSetCellsRequest:
    return InputSetCellsRequest(
        step_path=state.step_path,
        step_target=state.step_target or None,
        measurement_name=state.measurement_name,
        characteristic=state.characteristic,
        uut_pin=state.uut_pin,
        since=date.fromisoformat(window[0]),
        until=date.fromisoformat(window[1]) if window[1] else None,
        uut_part_number=state.part or None,
        station_hostname=state.station_hostname or None,
        station_definition=state.station_definition or None,
        test_phase=phases,
        include_retried=state.include_retried,
    )


_Row = TypeVar("_Row", InputSetCell, InputSetsCatalogRow, MeasurementDaySummaryRow)


def _of_shown(rows: list[_Row], target: str | None) -> list[_Row]:
    """The rows of the shown test. A request names a test by its ``step_target``; a sequence
    step has none, which a request can't ask for, so its rows are kept here."""
    return rows if target else [r for r in rows if r.step_target is None]


def _fetch_view(data_dir: str, state: ExploreState, today: date | None = None) -> ViewData:
    """Read the cells and input sets of the state's measurement. The reads apply no default
    phase filter, so with no phase picked the page reads every phase and applies the
    development rule to this measurement's own cells (docs/48, 2026-11-17)."""
    window = window_of(state, today)
    request = cells_request(state, window, picked_phases(state.phases))
    with MeasurementsQuery(_data_dir=data_dir) as q:
        identity = state_identity(state)
        target = identity.step_target
        read = _of_shown(q.input_set_cells(request), target)
        catalog = _of_shown(q.input_sets(identity), target)
        sets = {s.code: s for s in map(parse_input_set, catalog)}
        day_label = q.station_day_label(
            uut_part_number=state.part or None,
            station_hostname=state.station_hostname or None,
            station_definition=state.station_definition or None,
            since=window[0],
            until=window[1],
        ).label
    development = development_view(state.phases, (r.test_phase for r in read))
    return ViewData(
        sets=sets,
        rows=drop_development(read, development),
        development=development,
        window=window,
        request=request,
        day_label=day_label,
        step_target=target,
    )


def _fetch_days(data_dir: str, request: InputSetCellsRequest) -> list[MeasurementDaySummaryRow]:
    with MeasurementsQuery(_data_dir=data_dir) as q:
        return q.input_set_days(request)


def fetch_day_rows(data_dir: str, view: ViewData) -> list[MeasurementDaySummaryRow]:
    """The per-day rows of the view's cells, with the development rule applied the same way."""
    rows = _fetch_days(data_dir, view.request)
    return drop_development(_of_shown(rows, view.step_target), view.development)


def raw_request(
    view: ViewData,
    state: ExploreState,
    cell: Cell,
    *,
    day: date | None,
    include: list[FieldRef],
    group_by: str | None = None,
) -> InputSetValuesRequest:
    """The raw-values request for a drawn cell: its input set and exact limit set, the
    window or one day, the page's filters, and the cell's group (a named group only: a
    ``(none)`` group is narrowed on the page, see :func:`fetch_cell_rows`). ``group_by`` is
    the grouping the chart drew; it defaults to the state's own."""
    group_by = group_by or state.group_by
    base = view.request
    fields: dict[str, Any] = {
        "step_path": base.step_path,
        "step_target": base.step_target,
        "measurement_name": base.measurement_name,
        "characteristic": base.characteristic,
        "uut_pin": base.uut_pin,
        "since": base.since,
        "until": base.until,
        "uut_part_number": base.uut_part_number,
        "station_hostname": base.station_hostname,
        "station_definition": base.station_definition,
        "test_phase": base.test_phase,
        "include_retried": base.include_retried,
        "input_set_code": cell.code,
        "day": day,
        "include": include or None,
        # the limit set, named exactly (a null limit is part of it)
        "limit_low": cell.limit_low,
        "limit_high": cell.limit_high,
        "limit_comparator": cell.limit_comparator,
    }
    if cell.group is not None and cell.group != NO_VALUE:
        group = {
            "part": "uut_part_number",
            "outcome": "measurement_outcome",
        }.get(group_by)
        if group_by == "station":
            fields.update(station_group_columns(cell.group))
        elif group:
            fields[group] = cell.group
        elif group_by == "phase":
            fields["test_phase"] = [cell.group]
    return InputSetValuesRequest.model_validate(fields)


def _fetch_raw(data_dir: str, request: InputSetValuesRequest) -> list[InputSetValueRow] | str:
    """The raw rows, or a message when an included field holds several types."""
    with MeasurementsQuery(_data_dir=data_dir) as q:
        try:
            return q.input_set_values(request)
        except IncludeFieldTypeError as exc:
            return str(exc)


def fetch_cell_rows(
    data_dir: str,
    view: ViewData,
    state: ExploreState,
    cell: Cell,
    *,
    day: date | None,
    include: list[FieldRef],
    group_by: str | None = None,
) -> list[InputSetValueRow] | str:
    """A cell's raw rows, exactly: the request narrows to its input set, limit set and named
    group; the page then drops development rows the rule hides, keeps only the rows of a
    ``(none)`` group (a null part, station, phase or outcome) and applies the Outcome filter,
    the same predicates the chart's cells went through. A message when an included field
    holds several types."""
    group_by = group_by or state.group_by or None
    result = _fetch_raw(
        data_dir, raw_request(view, state, cell, day=day, include=include, group_by=group_by)
    )
    if isinstance(result, str):
        return result
    if not view.step_target:  # see _of_shown: a sequence step's rows
        result = [r for r in result if r.sequence_id or r.step_target is None]
    rows = drop_development(result, view.development)
    rows = rows_of_group(rows, group_by, cell.group)
    return keep_outcomes(rows, state.outcomes)


def _sig(value: float | None, digits: int = 6) -> float | None:
    """A value rounded to ``digits`` significant digits, still a number; ``None`` for no value
    (or one that is not finite, which a table cell cannot hold)."""
    return None if value is None or not math.isfinite(value) else float(f"{value:.{digits}g}")


def cell_table_row(c: Cell, info: InputSetInfo | None) -> dict[str, Any]:
    """One table row for a cell. Numeric columns hold numbers (not formatted text), so the
    table sorts them as numbers; the margin's unit is in the column header."""
    low, high = c.limit_low, c.limit_high
    return {
        "key": c.key,
        "set": set_label(info) if info else c.code,
        "group": c.group or "",
        "n": c.stats.n,
        "mean": _sig(c.mean),
        "std": _sig(c.std, 3),
        "vmin": _sig(c.stats.vmin),
        "vmax": _sig(c.stats.vmax),
        "failed": c.failures,
        "margin": _sig(margin(c), 4),
        "limits": (
            f"{format_limit(low)} … {format_limit(high)}"
            if low is not None or high is not None
            else "none"
        ),
    }


def format_limit(value: float | None) -> str:
    return "" if value is None else format(value, ".6g")


def _fetch_include_options(data_dir: str) -> dict[str, FieldRef]:
    """The input and output fields a raw row can include, by label."""
    with MeasurementsQuery(_data_dir=data_dir) as q:
        schema = q.describe_columns()
    return {
        f"{f.name} ({f.role.value})": FieldRef(role=f.role, name=f.name)
        for f in schema.fields
        if f.role in (FieldRole.INPUT, FieldRole.OUTPUT)
    }


# ---------------------------------------------------------------------------
# Empty states
# ---------------------------------------------------------------------------


def _render_no_measurements_state() -> None:
    """Render the empty state for ``/explore`` when no measurements exist."""
    with page_layout():
        page_header("Measurements", icon="scatter_plot")
        with ui.card().classes("w-full max-w-3xl"):
            with ui.card_section():
                ui.label("No measurements recorded yet.").classes("text-lg text-text")
                ui.label(
                    "This page draws each measurement across runs, one cell per set of test "
                    "conditions — drift, spread, failures against limits. It needs at "
                    "least one finished run that recorded a value via "
                    "``logger.measure()`` or the ``verify`` fixture."
                ).classes("text-sm text-muted mt-1")
            ui.separator()
            with ui.card_section():
                ui.label("Quick start").classes("text-xs text-muted")
                ui.html(
                    """
                    <pre class="text-xs bg-sunken p-3 rounded mt-2 overflow-auto">"""
                    """from testerkit.models.test_config import Limit\n\n"""
                    """def test_voltage_in_range(verify):\n"""
                    """    verify("vout", 3.3, limit=Limit(low=3.0, high=3.6, unit="V"))</pre>""",
                    sanitize=False,
                )
                ui.label(
                    "Run that with ``testerkit serve`` (or ``pytest`` directly), "
                    "then revisit this page."
                ).classes("text-xs text-muted mt-2")


def _query_dict_from_request(request: Request) -> dict[str, list[str]]:
    """Multi-value query string → ``{key: [v1, v2, ...]}``."""
    return {k: request.query_params.getlist(k) for k in set(request.query_params)}


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------


@ui.page("/explore")
async def explore_page(request: Request):  # noqa: PLR0915
    """Measurements page: filters above, presets and drawing controls, chart, table, drill-down."""
    create_layout("Measurements")
    try:
        data_dir = str(resolve_data_dir())
    except ConfigError as exc:
        render_definition_error(exc)  # testerkit.yaml does not load: the card names why
        return

    state = state_from_query(_query_dict_from_request(request))
    try:
        catalog: CatalogData = await run.io_bound(_fetch_catalog, data_dir, state.phases)
    except FlightPermanentError:
        _render_no_measurements_state()
        return
    except (OSError, ValueError, RuntimeError) as exc:
        with page_layout():
            page_header("Measurements", icon="scatter_plot")
            render_no_data_card(
                ui.column().classes("w-full"),
                title="Measurements are unavailable",
                reason=f"The query failed: {exc}. Check the runs service, then reload.",
                emphasis="warning",
            )
        return
    if not identity_options(catalog.identities):
        _render_no_measurements_state()
        return
    options = identity_options(
        identity_rows_for(
            catalog.identities, state.part, state.station_hostname, state.station_definition
        )
    )
    chosen = pick_identity(state, options)
    if chosen is None:  # the URL's part and station recorded no measurement
        options = identity_options(catalog.identities)
        chosen = pick_identity(state, options)
    assert chosen is not None
    state.step_path, state.measurement_name = chosen.step_path, chosen.measurement_name
    state.step_target = chosen.step_target or ""
    state.characteristic, state.uut_pin = chosen.characteristic, chosen.uut_pin
    parts = sorted({r.uut_part_number for r in catalog.identities if r.uut_part_number})
    hostnames = sorted({r.station_hostname for r in catalog.identities if r.station_hostname})
    definitions = sorted({r.station_definition for r in catalog.identities if r.station_definition})
    include_options: dict[str, FieldRef] = {}
    try:
        include_options = await run.io_bound(_fetch_include_options, data_dir)
    except (OSError, ValueError, RuntimeError):
        include_options = {}

    # ── runtime holders (closure cells) ────────────────────────────────
    view: dict[str, ViewData | None] = {"data": None}
    days_cache: dict[str, list[MeasurementDaySummaryRow]] = {}
    drawn: dict[str, list[Cell]] = {"cells": []}
    # ``overlay`` holds the whole-window cells ticked in the table
    selected: dict[str, Any] = {"cell": None, "day": None, "all_days": False, "overlay": []}
    include_fields: dict[str, list[FieldRef]] = {"refs": []}
    widgets: dict[str, Any] = {"cond_sig": None, "group_by": None}
    busy = {"active": False, "dirty": False}

    def _push_url() -> None:
        push_url_state("/explore", state_to_params(state))

    def _clear_selection() -> None:
        selected.update(cell=None, day=None, all_days=False, overlay=[])

    # ── refresh loop ───────────────────────────────────────────────────
    async def _reload() -> None:
        """Re-fetch cells for the data filters, then redraw. An open drill-down stays open
        when its cell is still there (a run that finishes does not close it)."""
        days_cache.clear()
        await _refresh(fetch=True)

    async def _rerender() -> None:
        await _refresh(fetch=False)

    async def _refresh(*, fetch: bool) -> None:
        if busy["active"]:
            busy["dirty"] = busy["dirty"] or fetch
            return
        busy["active"] = True
        try:
            do_fetch = fetch
            while True:
                busy["dirty"] = False
                if do_fetch or view["data"] is None:
                    render_skeleton(chart_status, "h-64")
                    try:
                        view["data"] = await run.io_bound(_fetch_view, data_dir, state)
                    except (OSError, ValueError, RuntimeError) as exc:
                        view["data"] = None
                        chart_status.clear()
                        render_no_data_card(
                            chart_status,
                            title="The measurement could not be read",
                            reason=f"{exc}. Try Refresh; if it persists, check the runs service.",
                            emphasis="warning",
                        )
                        return
                await _render()
                if not busy["dirty"]:
                    break
                do_fetch = True
        finally:
            busy["active"] = False

    # ── derived view ───────────────────────────────────────────────────
    def _sets_in_view(data: ViewData) -> list[InputSetInfo]:
        codes = {r.input_set_code for r in data.rows}
        return [s for c, s in data.sets.items() if c in codes]

    async def _render() -> None:
        data = view["data"]
        assert data is not None
        _push_url()
        _sync_development(data)
        rows = keep_outcomes(data.rows, state.outcomes)
        in_view = _sets_in_view(data)
        if not in_view:
            _render_empty_window(data)
            return
        varying = varying_inputs(in_view)
        stations_in_view = {
            (r.station_hostname, r.station_definition) for r in data.rows if r.station_hostname
        }
        availability = preset_availability(varying, len(stations_in_view), len(in_view))
        preset = resolve_preset(state.preset, varying, availability)
        _sync_presets(preset, availability)
        _sync_conditions(in_view, varying)
        _sync_drawing_controls(preset, in_view, varying)

        group_by = effective_group(preset, state.group_by)
        widgets["group_by"] = group_by
        selected_sets = apply_selection(in_view, state.selection)
        codes = {s.code for s in selected_sets}
        cells = merge_cells(rows, group_by=group_by, codes=codes)
        drawn["cells"] = cells
        selected["cell"] = rematch_cell(cells, selected["cell"])
        if selected["cell"] is None:
            selected.update(day=None, all_days=False)
        selected["overlay"] = [
            c for c in (rematch_cell(cells, old) for old in selected["overlay"]) if c is not None
        ]
        unit = next((c.unit for c in cells if c.unit), None)
        y_name = f"{state.measurement_name} ({unit})" if unit else state.measurement_name

        plan: ChartPlan | None = None
        prompt: Prompt | None = None
        x_input = state.x if state.x in varying else default_x(varying)
        facet_by = state.facet if state.facet in varying and state.facet != x_input else None
        if preset == "multivari" and facet_by is None:
            facet_by = next((v for v in varying if v != x_input), None)
        if state.selection and not selected_sets:
            prompt = no_match_prompt(state.selection)
        elif preset == "trend":
            prompt = trend_prompt(in_view, state.selection, varying)
            if prompt is None:
                plan = await _trend_plan(data, codes, group_by, y_name)
        else:
            if preset == "multivari" or state.facet:
                prompt = facet_prompt(in_view, state.selection, varying, facet_by or "")
            prompt = prompt or cell_limit_prompt(len(cells), in_view, state.selection, varying)
            if prompt is None and x_input is not None and cells:
                plan = build_parametric_plan(
                    cells,
                    data.sets,
                    x_input=x_input,
                    facet_by=facet_by,
                    group_by=group_by,
                    y_name=y_name,
                    connect=state.connect,
                )
        _draw_chart(plan, prompt)
        _draw_table(cells, data, unit)
        await _draw_overlay(data)
        await _draw_detail(data)

    async def _trend_plan(
        data: ViewData, codes: set[str], group_by: str | None, y_name: str
    ) -> ChartPlan | None:
        day_rows = await _days_for(data)
        day_cells = merge_cells(day_rows, group_by=group_by, by_day=True, codes=codes)
        if not day_cells:
            return None
        return build_trend_plan(
            day_cells, data.sets, group_by=group_by, y_name=y_name, day_label=data.day_label
        )

    async def _days_for(data: ViewData) -> list[MeasurementDaySummaryRow]:
        """The per-day rows every trend folds, with the Outcome filter applied here, once, so
        the Trend preset, a cell's trend and the overlay all add up to the cells."""
        key = repr(data.request.model_dump(mode="json"))
        if key not in days_cache:
            days_cache[key] = await run.io_bound(fetch_day_rows, data_dir, data)
        return keep_outcomes(days_cache[key], state.outcomes)

    # ── widgets that reflect the view ─────────────────────────────────
    def _sync_development(data: ViewData) -> None:
        chip.set_visibility(data.development == "hidden")
        note.set_visibility(data.development == "only")

    def _sync_presets(active: str, availability: dict[str, str | None]) -> None:
        for name, (button, holder) in preset_buttons.items():
            reason = availability[name]
            button.props(remove="disable color outline")
            button.props("color=primary" if name == active else "outline color=primary")
            if reason:
                button.props("disable")
            holder.tooltip(reason or f"Show {PRESET_LABELS[name]}")

    def _sync_drawing_controls(
        preset: str, in_view: list[InputSetInfo], varying: list[str]
    ) -> None:
        x_options = {v: v for v in varying}
        x_select.options = x_options
        widgets["x_resolved"] = state.x if state.x in x_options else (default_x(varying) or None)
        x_select.value = widgets["x_resolved"]
        x_select.set_visibility(preset != "trend" and bool(varying))
        facet_options = {"": "(none)", **{v: v for v in varying if v != x_select.value}}
        facet_select.options = facet_options
        widgets["facet_resolved"] = state.facet if state.facet in facet_options else ""
        facet_select.value = widgets["facet_resolved"]
        facet_select.set_visibility(preset in ("conditions", "multivari", "stations"))
        group_choice = state.group_by if state.group_by in GROUP_BY_LABELS else ""
        widgets["group_resolved"] = effective_group(preset, group_choice) or ""
        # Trend always groups (Outcome unless chosen), so it offers no "(none)"
        group_select.options = (
            dict(GROUP_BY_LABELS) if preset == "trend" else {"": "(none)", **GROUP_BY_LABELS}
        )
        group_select.value = widgets["group_resolved"]  # Trend shows its Outcome default
        group_select.update()
        group_select.set_visibility(preset != "stations")
        numeric_x = bool(x_select.value) and is_numeric(in_view, str(x_select.value))
        connect_select.set_visibility(preset != "trend" and numeric_x)
        x_select.update()
        facet_select.update()

    def _sync_conditions(in_view: list[InputSetInfo], varying: list[str]) -> None:
        signature = (tuple(varying), tuple(tuple(value_options(in_view, v)) for v in varying))
        if widgets["cond_sig"] == signature:
            return
        widgets["cond_sig"] = signature
        cond_row.clear()
        with cond_row:
            if not varying:
                ui.label("This measurement ran at one input set; nothing varies.").classes(
                    "text-sm text-muted"
                )
            for name in varying:

                async def _on_change(e: Any, input_name: str = name) -> None:
                    chosen_values = list(e.value or [])
                    if chosen_values:
                        state.selection[input_name] = chosen_values
                    else:
                        state.selection.pop(input_name, None)
                    _clear_selection()
                    await _rerender()

                multi_select_filter(
                    name,
                    value_options(in_view, name),
                    state.selection.get(name, []),
                    on_change=_on_change,
                    classes="w-44",
                    placeholder="All values",
                )

    # ── empty / prompt / chart / table / drill-down ───────────────────
    def _render_empty_window(data: ViewData) -> None:
        chart_status.clear()
        chart_host.clear()
        table_host.clear()
        overlay_host.clear()
        detail_host.clear()
        cond_row.clear()
        widgets["cond_sig"] = None
        since, until = data.window
        render_no_data_card(
            chart_status,
            title=f"No readings of {state.measurement_name} in this window",
            reason=(
                f"{since} to {until or 'now'}"
                f"{', part ' + state.part if state.part else ''}"
                f"{', hostname ' + state.station_hostname if state.station_hostname else ''}"
                f"{_definition_text(state.station_definition)}. "
                "Widen Since, clear Part, Hostname or Station definition, pick Phase 'all', "
                "or turn on Include retried attempts."
            ),
            icon="search_off",
        )

    def _draw_chart(plan: ChartPlan | None, prompt: Prompt | None) -> None:
        chart_status.clear()
        chart_host.clear()
        if prompt is not None:
            _render_prompt(prompt)
            return
        if plan is None or not plan.cells:
            render_no_data_card(
                chart_status,
                title="Nothing to draw for these selections",
                reason=(
                    "The selected input sets have no values to draw in the window: their "
                    "rows are empty or NaN, or the Outcome filter removed them. Clear the "
                    "Outcome filter or widen the window."
                ),
                icon="insights",
            )
            return
        option = build_option(plan)
        rows_n = -(-len(plan.panels) // min(len(plan.panels), 3))
        with chart_host:
            ui.echart(option, on_point_click=_on_point_click).classes("w-full").style(
                f"height: {max(rows_n * 320, 360)}px"
            ).props('data-testid="explore-chart"')
        widgets["plan"] = plan

    def _render_prompt(prompt: Prompt) -> None:
        with chart_status, ui.card().classes("w-full").props('data-testid="explore-prompt"'):
            ui.label(prompt.title).classes("text-lg font-semibold text-text")
            ui.label(prompt.message).classes("text-sm text-muted")
            for name, counts in prompt.narrow_by:
                with ui.row().classes("items-center gap-2 flex-wrap"):
                    ui.label(name).classes("text-xs text-muted w-28")
                    for key, label, count in counts:

                        async def _pick(input_name: str = name, picked: str = key) -> None:
                            state.selection.setdefault(input_name, []).append(picked)
                            widgets["cond_sig"] = None
                            await _rerender()

                        ui.button(
                            f"{label} ({count} {'set' if count == 1 else 'sets'})", on_click=_pick
                        ).classes("testerkit-button").props("outline dense no-caps size=sm")

    async def _on_point_click(e: Any) -> None:
        data = e.data if isinstance(e.data, dict) else {}
        plan = widgets.get("plan")
        if plan is None or "cell" not in data:
            return
        picked: Cell = plan.cells[int(data["cell"])].cell
        view_data = view["data"]
        assert view_data is not None
        if picked.day is not None:
            selected.update(cell=_whole_cell_of(picked), day=picked.day, all_days=False)
        else:
            selected.update(cell=picked, day=None, all_days=False)
        await _draw_detail(view_data)

    def _whole_cell_of(day_cell: Cell) -> Cell:
        """The whole-window cell a day cell belongs to (same set, group and limit set)."""
        return rematch_cell(drawn["cells"], day_cell) or day_cell

    def _draw_table(cells: list[Cell], data: ViewData, unit: str | None) -> None:
        table_host.clear()
        ordered = worst_first(cells)
        with table_host:
            ui.label(f"{len(ordered):,} cells, worst first").classes("text-xs text-muted")
            if not ordered:
                render_no_data_card(
                    ui.column().classes("w-full"),
                    title="No cells match the selection",
                    reason="Clear a Conditions value or the Outcome filter.",
                )
                return
            rows = [cell_table_row(c, data.sets.get(c.code)) for c in ordered]
            # numbers stay numbers (the browser sorts them as numbers); the unit is in the header
            columns = [
                {**table_col("set", "Input set"), "sortable": True},
                {**table_col("group", "Group"), "sortable": True},
                {**table_col("n", "n", align="right"), "sortable": True},
                {**table_col("mean", "Mean", align="right"), "sortable": True},
                {**table_col("std", "Std", align="right"), "sortable": True},
                {**table_col("vmin", "Min", align="right"), "sortable": True},
                {**table_col("vmax", "Max", align="right"), "sortable": True},
                {**table_col("failed", "Failed", align="right"), "sortable": True},
                {
                    **table_col("margin", f"Margin ({unit})" if unit else "Margin", align="right"),
                    "sortable": True,
                },
                table_col("limits", "Limits"),
            ]
            by_key = {c.key: c for c in ordered}

            async def _row_click(row: dict) -> None:
                selected.update(cell=by_key.get(row["key"]), day=None, all_days=False)
                await _draw_detail(data)

            async def _on_select(e: Any) -> None:
                selected["overlay"] = [by_key[r["key"]] for r in e.selection if r["key"] in by_key]
                await _draw_overlay(data)

            table = data_table(columns, rows, row_key="key", on_row_click=_row_click)
            table.selection = "multiple"
            table.selected = [r for r in rows if by_key[r["key"]] in selected["overlay"]]
            table.on_select(_on_select)

    async def _draw_overlay(data: ViewData) -> None:
        """The days of the cells ticked in the table, overlaid on one trend."""
        overlay_host.clear()
        cells: list[Cell] = selected["overlay"]
        if not cells:
            return
        ticked = len(cells)
        cells = cells[:OVERLAY_LIMIT]
        day_cells = overlay_day_cells(await _days_for(data), widgets["group_by"], cells)
        unit = next((c.unit for c in cells if c.unit), None)
        y_name = f"{state.measurement_name} ({unit})" if unit else state.measurement_name
        with (
            overlay_host,
            ui.card()
            .classes("w-full")
            .props('data-testid="explore-overlay"')
            .mark("explore-overlay"),
        ):
            ui.label(f"{ticked} selected, over the days").classes(
                "text-base font-semibold text-text"
            )
            if ticked > OVERLAY_LIMIT:
                ui.label(
                    f"Drawing the first {OVERLAY_LIMIT} of {ticked} ticked cells, one colour "
                    "each. Untick some to compare others."
                ).classes("text-sm text-warn").props('data-testid="explore-overlay-cap"').mark(
                    "explore-overlay-cap"
                )
            plan = build_trend_plan(
                day_cells,
                data.sets,
                group_by=None,
                y_name=y_name,
                color_by_series=True,
                day_label=data.day_label,
            )
            if not plan.cells:
                ui.label("The selected cells have no values on any day in the window.").classes(
                    "text-sm text-muted"
                )
                return
            ui.echart(build_option(plan)).classes("w-full").style("height: 320px")

    # ── drill-down: cell → trend by day → raw values → run ────────────
    async def _draw_detail(data: ViewData) -> None:
        detail_host.clear()
        cell: Cell | None = selected["cell"]
        if cell is None:
            return
        info = data.sets.get(cell.code)
        with (
            detail_host,
            ui.card()
            .classes("w-full")
            .props('data-testid="explore-detail"')
            .mark("explore-detail"),
        ):
            ui.label(
                f"{set_label(info) if info else cell.code}"
                + (f" · {cell.group}" if cell.group else "")
            ).classes("text-base font-semibold text-text")
            ui.label(
                f"{cell.stats.n:,} values in {cell.stats.row_count:,} rows · "
                f"{cell.failures:,} failed"
            ).classes("text-sm text-muted")
            trend_host = ui.column().classes("testerkit-holder w-full")
            raw_host = ui.column().classes("testerkit-holder w-full")
        await _fill_detail(data, cell, trend_host, raw_host)

    async def _fill_detail(data: ViewData, cell: Cell, trend_host: Any, raw_host: Any) -> None:
        day_cells = overlay_day_cells(await _days_for(data), widgets["group_by"], [cell])
        with trend_host:
            if day_cells:
                unit = f" ({cell.unit})" if cell.unit else ""
                plan = build_trend_plan(
                    day_cells,
                    data.sets,
                    group_by=None,
                    y_name=f"{state.measurement_name}{unit}",
                    day_label=data.day_label,
                )
                ui.echart(build_option(plan), on_point_click=_on_day_click).classes("w-full").style(
                    "height: 280px"
                ).props('data-testid="explore-trend"')
                widgets["detail_plan"] = plan
            with ui.row().classes("items-center gap-2"):

                async def _all(_: Any = None) -> None:
                    selected.update(day=None, all_days=True)
                    await _fill_raw(data, cell, raw_host)

                ui.button("All days", on_click=_all).classes("testerkit-button").props(
                    "outline dense no-caps"
                )
                ui.label("Click a day on the trend to read its raw values.").classes(
                    "text-xs text-muted"
                )
        if selected["day"] is not None or selected["all_days"]:
            await _fill_raw(data, cell, raw_host)

    async def _on_day_click(e: Any) -> None:
        plan = widgets.get("detail_plan")
        data = e.data if isinstance(e.data, dict) else {}
        if plan is None or "cell" not in data:
            return
        day = plan.cells[int(data["cell"])].cell.day
        selected.update(day=day, all_days=False)
        view_data = view["data"]
        assert view_data is not None
        await _draw_detail(view_data)

    async def _fill_raw(data: ViewData, cell: Cell, raw_host: Any) -> None:
        raw_host.clear()
        day: date | None = selected["day"]
        with raw_host:
            ui.label(f"Raw values{f' on {day}' if day else ' in the window'}").classes(
                "text-xs text-muted"
            )

            async def _on_include(e: Any) -> None:
                include_fields["refs"] = [include_options[v] for v in (e.value or [])]
                await _fill_raw(data, cell, raw_host)

            ui.select(
                list(include_options),
                multiple=True,
                value=[
                    label for label, ref in include_options.items() if ref in include_fields["refs"]
                ],
                label="Include input / output values",
                on_change=_on_include,
            ).classes("w-72").props("use-chips")
        result = await run.io_bound(
            lambda: fetch_cell_rows(
                data_dir,
                data,
                state,
                cell,
                day=day,
                include=include_fields["refs"],
                group_by=widgets["group_by"],
            )
        )
        with raw_host:
            if isinstance(result, str):
                ui.notify(result, type="warning")
                render_no_data_card(
                    ui.column().classes("w-full"),
                    title="Those fields cannot be included together",
                    reason=result,
                    emphasis="warning",
                )
                return
            rows_ = result
            if not rows_:
                render_no_data_card(
                    ui.column().classes("w-full"),
                    title="No raw values for this selection",
                    reason="Pick another day, or clear the Outcome filter.",
                )
                return
            values = [
                v for r in rows_ if (v := r.measurement_value) is not None and math.isfinite(v)
            ]
            if values:
                ui.echart(
                    raw_box_option(
                        values,
                        name=f"{len(values):,} values",
                        unit=cell.unit,
                        limits=(cell.limit_low, cell.limit_high),
                    )
                ).classes("w-full").style("height: 220px").props('data-testid="explore-box"')
            columns = [
                table_col("run_started_at", "Run started"),
                table_col("serial", "UUT"),
                table_col("value", "Value", align="right"),
                table_col("outcome", "Outcome"),
                table_col("attempt", "Attempt"),
                table_col("vector", "Vector", align="right"),
                *[
                    table_col(f"in_{r.name}", f"{r.name} (in)", align="right")
                    for r in include_fields["refs"]
                    if r.role is FieldRole.INPUT
                ],
                *[
                    table_col(f"out_{r.name}", f"{r.name} (out)", align="right")
                    for r in include_fields["refs"]
                    if r.role is FieldRole.OUTPUT
                ],
            ]
            table_rows = []
            runs_by_key: dict[str, str] = {}
            for i, r in enumerate(rows_):
                key = f"{r.run_id}-{i}"
                runs_by_key[key] = r.run_id
                row = {
                    "key": key,
                    "run_started_at": format_datetime(r.run_started_at),
                    "serial": r.uut_serial_number or "",
                    "value": "" if r.measurement_value is None else f"{r.measurement_value:.6g}",
                    "outcome": r.measurement_outcome or "",
                    "attempt": r.attempt,
                    "vector": "" if r.vector_index is None else str(r.vector_index),
                }
                for name, value in r.inputs.items():
                    row[f"in_{name}"] = format_value(value)
                for name, value in r.outputs.items():
                    row[f"out_{name}"] = format_value(value)
                table_rows.append(row)
            ui.label("Click a row to open its run.").classes("text-xs text-muted")
            data_table(
                columns,
                table_rows,
                row_key="key",
                time_columns=["run_started_at"],
                on_row_click=lambda row: ui.navigate.to(f"/results/{runs_by_key[row['key']]}"),
            )

    # ── filter handlers ───────────────────────────────────────────────
    async def _on_identity(e: Any) -> None:
        if not e.value:
            return  # no measurement is offered for this part and station
        ident = identity_from_key(str(e.value))
        if identity_key(ident) == identity_key(state_identity(state)):
            return  # the page set the picker itself (narrowing kept or changed the choice)
        _switch_identity(ident)
        await _reload()

    def _switch_identity(ident: MeasurementIdentity) -> None:
        state.step_path, state.measurement_name = ident.step_path, ident.measurement_name
        state.step_target = ident.step_target or ""
        state.characteristic, state.uut_pin = ident.characteristic, ident.uut_pin
        state.selection.clear()
        state.x = state.facet = ""
        widgets["cond_sig"] = None
        _clear_selection()

    async def _on_part(e: Any) -> None:
        state.part = str(e.value or "")
        _narrow_identities()
        await _reload()

    async def _on_hostname(e: Any) -> None:
        state.station_hostname = str(e.value or "")
        _narrow_identities()
        await _reload()

    async def _on_definition(e: Any) -> None:
        state.station_definition = str(e.value or "")
        _narrow_identities()
        await _reload()

    def _narrow_identities() -> None:
        """The picker follows Part, Hostname and Station definition, from the catalog rows
        already loaded (no read): it keeps the measurement when it is still offered, else takes
        the first by label."""
        opts = identity_options(
            identity_rows_for(
                catalog.identities, state.part, state.station_hostname, state.station_definition
            )
        )
        identity_select.options = opts
        if identity_key(state_identity(state)) not in opts and opts:
            _switch_identity(identity_from_key(next(iter(opts))))
        identity_select.value = identity_key(state_identity(state)) if opts else None
        identity_select.update()

    async def _on_phase(values: list[str]) -> None:
        if values == state.phases:
            return  # the page restored the remembered choice itself
        state.phases = values
        await _remember_phases(values)
        await _reload()

    async def _on_since(_e: Any) -> None:
        new = since_input.value or ""  # the parsed YYYY-MM-DD, never the typed text
        if new == (state.since or window_of(state)[0]):
            return  # the date input echoes its own initial value on mount: not a change
        state.since = new
        await _reload()

    async def _on_until(_e: Any) -> None:
        new = until_input.value or ""
        if new == state.until:
            return
        state.until = new
        await _reload()

    async def _on_retried(e: Any) -> None:
        state.include_retried = bool(e.value)
        await _reload()

    async def _on_outcome(values: list[str]) -> None:
        state.outcomes = values
        _clear_selection()
        await _rerender()

    async def _on_preset(name: str) -> None:
        state.preset = name
        _clear_selection()
        await _rerender()

    async def _on_x(e: Any) -> None:
        # setting the select from the page (the resolved default) is not a choice
        if e.value and e.value != widgets.get("x_resolved"):
            state.x = str(e.value)
            await _rerender()

    async def _on_facet(e: Any) -> None:
        if (e.value or "") != widgets.get("facet_resolved", ""):
            state.facet = str(e.value or "")
            await _rerender()

    async def _on_group(e: Any) -> None:
        # setting the select from the page (the preset's default group) is not a choice
        if (e.value or "") != widgets.get("group_resolved", ""):
            state.group_by = str(e.value or "")
            await _rerender()

    async def _on_connect(e: Any) -> None:
        state.connect = str(e.value or "")
        await _rerender()

    async def _include_development() -> None:
        phase_filter.value = [PHASE_ALL]  # its change handler records the choice and reloads

    async def _remember_phases(phases: list[str]) -> None:
        """Store the Phase choice in this browser; storage that is blocked or full, or a
        browser that has gone, is ignored."""
        script = (
            f"const key = {json.dumps(_PHASE_STORAGE_KEY)};"
            f" try {{ localStorage.setItem(key, {json.dumps(phases_to_storage(phases))}); }}"
            " catch (e) {}"
        )
        try:
            await ui.run_javascript(script)
        except (TimeoutError, RuntimeError):
            pass

    async def _remembered_phases() -> list[str]:
        """This browser's stored Phase choice, limited to phases the page offers; none when
        storage is blocked, empty or damaged."""
        script = (
            f"const key = {json.dumps(_PHASE_STORAGE_KEY)};"
            " try { return localStorage.getItem(key); } catch (e) { return null; }"
        )
        try:
            raw = await ui.run_javascript(script)
        except (TimeoutError, RuntimeError):
            return []
        return [p for p in phases_from_storage(raw) if p in [PHASE_ALL, *catalog.phases]]

    # ── layout ────────────────────────────────────────────────────────
    with page_layout():
        page_header("Measurements", icon="scatter_plot")

        # FILTERS — above everything they filter
        with ui.card().classes("w-full").props('data-testid="explore-filters"'):
            with filter_row():
                identity_select = ui.select(
                    options,
                    value=identity_key(state_identity(state)),
                    label="Measurement",
                    with_input=True,
                    on_change=_on_identity,
                ).classes("w-72 testerkit-wide")
                ui.select(
                    parts,
                    value=state.part if state.part in parts else None,
                    label="Part",
                    clearable=True,
                    on_change=_on_part,
                ).classes("w-48")
                ui.select(
                    hostnames,
                    value=state.station_hostname if state.station_hostname in hostnames else None,
                    label="Hostname",
                    clearable=True,
                    on_change=_on_hostname,
                ).classes("w-48")
                ui.select(
                    definitions,
                    value=(
                        state.station_definition
                        if state.station_definition in definitions
                        else None
                    ),
                    label="Station definition",
                    clearable=True,
                    on_change=_on_definition,
                ).classes("w-48")
                phase_filter = multi_select_filter(
                    "Phase",
                    list(dict.fromkeys((PHASE_ALL, *catalog.phases))),
                    state.phases,
                    on_change=_on_phase,
                    classes="w-56",
                    placeholder="Development hidden when other phases exist",
                )
                since_default = window_of(state)[0]
                since_input = station_date_input(
                    "Since", value=state.since or since_default, on_change=_on_since, classes="w-36"
                )
                until_input = station_date_input(
                    "Until", value=state.until or None, on_change=_on_until, classes="w-36"
                )
                multi_select_filter(
                    "Outcome",
                    [o.value for o in Outcome],
                    state.outcomes,
                    on_change=_on_outcome,
                    classes="w-44",
                    placeholder="All outcomes",
                )
                ui.switch(
                    "Include retried attempts", value=state.include_retried, on_change=_on_retried
                )
                chip = ui.chip(
                    DEVELOPMENT_HIDDEN_LABEL,
                    icon="visibility_off",
                    on_click=_include_development,
                ).props('data-testid="explore-development-hidden"')
                chip.tooltip("Click to include development runs")
                chip.set_visibility(False)
                note = (
                    ui.label(DEVELOPMENT_ONLY_NOTE)
                    .props('data-testid="explore-development-only"')
                    .classes("text-sm text-muted")
                )
                note.set_visibility(False)
                refresh_button(_reload)
            ui.label("Conditions").classes("text-xs font-semibold text-muted mt-2")
            cond_row = ui.row().classes("w-full gap-3 flex-wrap items-end")

        # PRESETS and drawing controls
        with (
            ui.row()
            .classes("w-full items-center gap-3 flex-wrap")
            .props('data-testid="explore-presets"')
        ):
            preset_buttons: dict[str, tuple[Any, Any]] = {}
            for name in PRESETS:
                holder = ui.element("div")
                with holder:
                    button = (
                        ui.button(PRESET_LABELS[name], on_click=lambda _, n=name: _on_preset(n))
                        .classes("testerkit-button")
                        .props("outline color=primary dense no-caps")
                    )
                preset_buttons[name] = (button, holder)
            x_select = ui.select({}, label="X", on_change=_on_x).classes("w-44")
            facet_select = ui.select(
                {"": "(none)"}, value="", label="Panels by", on_change=_on_facet
            ).classes("w-44")
            group_select = ui.select(
                {"": "(none)", **GROUP_BY_LABELS},
                value=state.group_by if state.group_by in GROUP_BY_LABELS else "",
                label="Group by",
                on_change=_on_group,
            ).classes("w-40")
            connect_select = ui.select(
                {"": "(off)", **CONNECT_LABELS},
                value=state.connect if state.connect in CONNECT_LABELS else "",
                label="Connect",
                on_change=_on_connect,
            ).classes("w-48")
            connect_select.set_visibility(False)

        chart_status = ui.column().classes("testerkit-holder w-full")
        chart_host = ui.column().classes("testerkit-holder w-full")
        table_host = (
            ui.column().classes("testerkit-holder w-full").style("flex: none; height: 400px")
        )
        overlay_host = ui.column().classes("testerkit-holder w-full")
        detail_host = ui.column().classes("testerkit-holder w-full")
        render_skeleton(chart_status, "h-64")

    async def _first_load() -> None:
        """Draw once, then follow finished runs (subscribing first would re-draw the page
        while it is still loading)."""
        if not state.phases:  # a phase in the URL wins over the one this browser remembers
            remembered = await _remembered_phases()
            if remembered:
                state.phases = remembered
                phase_filter.value = remembered  # same as the state: no reload from the handler
        await _reload()
        try:
            event_store = EventStore.get_shared(resolve_data_dir())
            # run.materialized, not run.ended: only then does the index hold the run.
            # No replay: the load just drew the page, so past events must not redraw it.
            subscribe_with_refresh(event_store, ["run.materialized"], _reload, replay="none")
        except (ConfigError, FlightQueryError, OSError, RuntimeError) as exc:
            logger.warning("Live updates unavailable: %s", exc)

    ui.timer(0.0, _first_load, once=True)
