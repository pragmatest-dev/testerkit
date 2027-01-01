"""Yield & manufacturing metrics page."""

import logging
import traceback
from datetime import UTC, datetime, timedelta
from typing import Any, TypedDict

from fastapi import Request
from nicegui import run, ui

from testerkit.analysis.measurement_facets import ReadingChoice, pareto_buckets
from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepsQuery
from testerkit.config_errors import ConfigError
from testerkit.data._flight_errors import FlightQueryError
from testerkit.data.data_dir import events_folder, resolve_data_dir
from testerkit.data.event_store import EventStore
from testerkit.data.measurement_text import statistic_text
from testerkit.data.models import ensure_utc
from testerkit.data.step_names import with_files
from testerkit.ui.pages.explore_model import DevelopmentView
from testerkit.ui.shared.components import (
    data_table,
    filter_row,
    format_number,
    multi_select_filter,
    page_header,
    page_layout,
    push_url_state,
    refresh_button,
    render_definition_error,
    render_empty_card,
    render_skeleton,
    station_date_input,
    subscribe_with_refresh,
)
from testerkit.ui.shared.layout import create_layout
from testerkit.ui.shared.services import get_runs_filter_options, phase_options
from testerkit.ui.shared.theme import colour

logger = logging.getLogger(__name__)


class MetricsDashboardData(TypedDict):
    fpy: float | None
    final_yield: float | None
    total_runs: int
    total_failed: int
    units_without_attempt: int
    rty: float | None
    dpmo: float | None
    by_sequence: list[Any]
    ppk_data: list[Any]
    trend_data: list[Any]
    time_stats: dict[str, Any]


@ui.page("/metrics")
async def metrics_page(
    request: Request,
    lot: str = "",
    since: str = "",
    until: str = "",
    tab: str = "",
    pareto_group: str = "",
    readings: str = "",
):
    """Metrics dashboard — yield, pareto, ppk, retest, time-loss, assets.

    Page handler returns immediately with chrome + skeleton placeholders.
    Per-tab data loads asynchronously via ui.timer after the page paints.
    Only the active tab fetches; switching tabs loads that tab on demand.

    Args:
        request: FastAPI Request — used to read repeated query params.
        lot: Lot number filter (free text).
        since / until: Date range (YYYY-MM-DD).
        tab: Active tab name (Yield / Pareto / Ppk / Retest /
            Time loss / Assets).
        pareto_group: Pareto group-by lens (part / step /
            measurement) — only meaningful on the Pareto tab.
    """
    part = request.query_params.getlist("part")
    # ``station`` is the name of the parameter in older links.
    station = request.query_params.getlist("station_hostname") or request.query_params.getlist(
        "station"
    )
    definition = request.query_params.getlist("station_definition")
    profile = request.query_params.getlist("profile")
    sequence = request.query_params.getlist("sequence")

    create_layout("Metrics")
    try:
        data_dir = str(resolve_data_dir())
    except ConfigError as exc:
        render_definition_error(exc)  # testerkit.yaml does not load: the card names why
        return

    # Indexed distincts — ~50ms, fast enough to do before chrome.
    filter_options = await run.io_bound(get_runs_filter_options)
    parts = filter_options.get("uut_part_number", [])
    stations = filter_options.get("station_hostname", [])
    definitions = filter_options.get("station_definition", [])
    profiles = filter_options.get("profile_id", [])
    sequences = filter_options.get("sequence_id", [])
    asked_phases = request.query_params.getlist("phase")
    phase_choices = _phase_options(filter_options.get("test_phase", []), asked_phases)

    # With no phase picked the query hides development only when the data in
    # view holds another phase (development is mock/dirty-git data). Default to
    # a recent window rather than all of history; overridable via filters/URL.
    initial_phase, since = _initial_filter_state(asked_phases, since)

    # ---------------------------------------------------------------------------
    # Forward-declare ALL mutable state first. Python 3.13 raises
    # NameError if a closure references a name that hasn't been assigned
    # yet in the enclosing scope — even if the closure is only *called*
    # after assignment. Forward-declaring to None satisfies the binder
    # while the closures below guard against None at call time.
    # ---------------------------------------------------------------------------
    phase_filter: Any = None
    part_filter: Any = None
    station_filter: Any = None
    definition_filter: Any = None
    lot_filter: Any = None
    profile_filter: Any = None
    sequence_filter: Any = None
    since_filter: Any = None
    until_filter: Any = None
    development_chip: Any = None
    development_note: Any = None
    # One state for the tabs that count runs, one for those that count only readings.
    development_view: dict[str, DevelopmentView] = {"runs": "none", "readings": "none"}
    pareto_group_select: Any = None
    ppk_readings_select: Any = None
    tabs: Any = None
    summary_container: Any = None
    sequence_table_container: Any = None
    trend_chart_container: Any = None
    time_stats_container: Any = None
    pareto_chart_container: Any = None
    ppk_table_container: Any = None
    retest_container: Any = None
    time_loss_container: Any = None
    assets_container: Any = None

    valid_pareto_groups = {"part", "step", "measurement"}
    initial_pareto_group = pareto_group if pareto_group in valid_pareto_groups else "part"

    initial_readings = readings if readings in _READINGS_LABELS else "first"

    loaded_tabs: set[str] = set()
    filters_sig: dict[str, Any] = {"value": None}

    def update_url() -> None:
        if (
            phase_filter is None
            or part_filter is None
            or station_filter is None
            or definition_filter is None
            or lot_filter is None
            or profile_filter is None
            or sequence_filter is None
            or since_filter is None
            or until_filter is None
            or pareto_group_select is None
            or ppk_readings_select is None
            or tabs is None
        ):
            return
        push_url_state(
            "/metrics",
            {
                "phase": list(phase_filter.value or []),
                "part": list(part_filter.value or []),
                "station_hostname": list(station_filter.value or []),
                "station_definition": list(definition_filter.value or []),
                "lot": lot_filter.value,
                "profile": list(profile_filter.value or []),
                "sequence": list(sequence_filter.value or []),
                "since": since_filter.value,
                "until": until_filter.value,
                "tab": tabs.value if tabs.value != "Yield" else "",
                "pareto_group": (
                    pareto_group_select.value if pareto_group_select.value != "part" else ""
                ),
                "readings": (
                    ppk_readings_select.value if ppk_readings_select.value != "first" else ""
                ),
            },
        )

    def _current_filters() -> tuple:
        return (
            tuple(sorted(phase_filter.value or [])),
            tuple(sorted(part_filter.value or [])),
            tuple(sorted(station_filter.value or [])),
            tuple(sorted(definition_filter.value or [])),
            lot_filter.value or "",
            tuple(sorted(profile_filter.value or [])),
            tuple(sorted(sequence_filter.value or [])),
            since_filter.value or "",
            until_filter.value or "",
            pareto_group_select.value or "part",
            ppk_readings_select.value or "first",
        )

    def _filter_args() -> tuple:
        return (
            _phase_query_arg(list(phase_filter.value or [])),
            list(part_filter.value or []) or None,
            list(station_filter.value or []) or None,
            # since_filter.value / until_filter.value are station days (YYYY-MM-DD, as
            # picked) from the StationDateHandle — compared to the stations' local dates.
            since_filter.value,
            until_filter.value,
            (lot_filter.value or "").strip() or None,
            list(profile_filter.value or []) or None,
            list(sequence_filter.value or []) or None,
            list(definition_filter.value or []) or None,
        )

    # ---------------------------------------------------------------------------
    # Per-tab lazy loaders — defined before chrome so event handlers can
    # reference them safely. Each guards against None containers (the
    # containers are assigned inside the chrome-building block below).
    # ---------------------------------------------------------------------------

    day_label_cache: dict[str, Any] = {"key": None, "value": ""}

    async def _day_label() -> str:
        """The station-day label for the current filters, read once per filter change."""
        _, part_, station_, since_, until_, _, _, _, definition_ = _filter_args()
        key = (
            tuple(part_ or ()),
            tuple(station_ or ()),
            tuple(definition_ or ()),
            since_,
            until_,
        )
        if day_label_cache["key"] != key:
            day_label_cache["value"] = await run.io_bound(
                _fetch_day_label, data_dir, part_, station_, since_, until_, definition_
            )
            day_label_cache["key"] = key
        return day_label_cache["value"]

    async def _load_yield() -> None:
        if summary_container is None:
            return
        render_skeleton(summary_container, "h-24")
        render_skeleton(sequence_table_container, "h-32")
        render_skeleton(trend_chart_container, "h-64")
        render_skeleton(time_stats_container, "h-32")
        phase_, part_, station_, since_, until_, lot_, profile_, sequence_, definition_ = (
            _filter_args()
        )
        try:
            data = await run.io_bound(
                _fetch_yield_data,
                data_dir,
                phase_,
                part_,
                station_,
                since_,
                until_,
                lot_,
                profile_,
                sequence_,
                "first",
                definition_,
            )
        except (OSError, ValueError, RuntimeError) as exc:
            summary_container.clear()
            sequence_table_container.clear()
            with summary_container:
                ui.label(f"Error loading data: {exc}").classes("text-fail")
                with ui.expansion("Stack trace", icon="bug_report").classes("w-full"):
                    ui.code(traceback.format_exc()).classes("text-xs")
            return

        if data is None:
            outcomes = await run.io_bound(
                _fetch_run_level_counts,
                data_dir,
                phase_,
                part_,
                station_,
                since_,
                until_,
                lot_,
                profile_,
                sequence_,
                definition_,
            )
            if phase_ is None or _PHASE_ALL in phase_:
                scope_msg = "No runs in the selected window. Widen the date range."
            else:
                scope_msg = (
                    f"No {', '.join(phase_)} runs in the selected window. Change the "
                    "Phase filter or widen the date range."
                )
            summary_container.clear()
            if sum(outcomes.values()) == 0 and any(
                (
                    phase_,
                    part_,
                    station_,
                    definition_,
                    since_,
                    until_,
                    lot_,
                    profile_,
                    sequence_,
                )
            ):
                render_empty_card(summary_container, "Run summary", scope_msg)
            else:
                _render_run_level_fallback_body(summary_container, outcomes)
            # The skeletons must go: render_empty_card appends, it does not clear.
            sequence_table_container.clear()
            trend_chart_container.clear()
            time_stats_container.clear()
            render_empty_card(trend_chart_container, "Yield trend", scope_msg)
            render_empty_card(time_stats_container, "Test time statistics", scope_msg)
            return

        _render_summary_cards(
            summary_container,
            data["fpy"],
            data["final_yield"],
            data["total_runs"],
            data["total_failed"],
            data["rty"],
            data["dpmo"],
            data["units_without_attempt"],
            len(data["by_sequence"]),
        )
        _render_sequence_table(sequence_table_container, data["by_sequence"])
        _render_trend_chart(trend_chart_container, data["trend_data"], await _day_label())
        _render_time_stats(time_stats_container, data["time_stats"])

    async def _load_ppk() -> None:
        if ppk_table_container is None or ppk_readings_select is None:
            return
        render_skeleton(ppk_table_container, "h-48")
        phase_, part_, station_, since_, until_, lot_, profile_, sequence_, definition_ = (
            _filter_args()
        )
        which = ppk_readings_select.value or "first"
        data = await run.io_bound(
            _fetch_yield_data,
            data_dir,
            phase_,
            part_,
            station_,
            since_,
            until_,
            lot_,
            profile_,
            sequence_,
            which,
            definition_,
        )
        if data is None:
            ppk_table_container.clear()
            render_empty_card(
                ppk_table_container,
                "Process Performance (Ppk)",
                "No measurements with limits — record values via "
                "``verify(name, value, limit=Limit(...))`` to populate.",
            )
            return
        _render_ppk_table(ppk_table_container, data["ppk_data"], which)

    async def _load_pareto() -> None:
        if pareto_chart_container is None or pareto_group_select is None:
            return
        render_skeleton(pareto_chart_container, "h-64")
        phase_, part_, station_, since_, until_, lot_, profile_, sequence_, definition_ = (
            _filter_args()
        )
        group_by = pareto_group_select.value or "part"
        rows, title, subtitle, bucket_label, nothing_to_rank = await run.io_bound(
            _fetch_pareto_data,
            data_dir,
            group_by,
            phase_,
            part_,
            station_,
            since_,
            until_,
            lot_,
            profile_,
            sequence_,
            definition_,
        )
        _render_pareto_chart(
            pareto_chart_container,
            rows,
            title=title,
            subtitle=subtitle,
            bucket_label=bucket_label,
            nothing_to_rank=nothing_to_rank,
        )

    async def _load_retest() -> None:
        if retest_container is None:
            return
        render_skeleton(retest_container, "h-48")
        phase_, part_, station_, since_, until_, lot_, profile_, sequence_, definition_ = (
            _filter_args()
        )
        rows = await run.io_bound(
            _safe_metric_query,
            data_dir,
            phase_,
            part_,
            station_,
            since_,
            until_,
            "retest",
            lot_,
            profile_,
            sequence_,
            definition_,
        )
        _render_retest_body(retest_container, rows, await _day_label())

    async def _load_time_loss() -> None:
        if time_loss_container is None:
            return
        render_skeleton(time_loss_container, "h-48")
        phase_, part_, station_, since_, until_, lot_, profile_, sequence_, definition_ = (
            _filter_args()
        )
        rows = await run.io_bound(
            _safe_metric_query,
            data_dir,
            phase_,
            part_,
            station_,
            since_,
            until_,
            "time_loss",
            lot_,
            profile_,
            sequence_,
            definition_,
        )
        _render_time_loss_body(time_loss_container, rows, await _day_label())

    async def _load_assets() -> None:
        if assets_container is None:
            return
        render_skeleton(assets_container, "h-32")
        _, _, _, since_, until_, _, _, _, _ = _filter_args()
        pairs = await run.io_bound(_compute_instrument_utilization, data_dir, since_, until_)
        _render_assets_body(assets_container, pairs)

    _TAB_LOADERS: dict[str, Any] = {}

    async def _load_active_tab() -> None:
        if any(
            f is None
            for f in (
                phase_filter,
                part_filter,
                station_filter,
                definition_filter,
                lot_filter,
                since_filter,
                until_filter,
                pareto_group_select,
                ppk_readings_select,
                tabs,
            )
        ):
            return
        sig = _current_filters()
        if sig != filters_sig["value"]:
            loaded_tabs.clear()
            filters_sig["value"] = sig
        active = str(tabs.value or "Yield")
        if active in loaded_tabs:
            return
        loaded_tabs.add(active)
        loader = _TAB_LOADERS.get(active)
        if loader:
            await loader()

    # Populated after all loaders are defined so the dict captures the
    # correct closure references. Tab name strings match ui.tab(name) calls.
    _TAB_LOADERS.update(
        {
            "Yield": _load_yield,
            "Pareto": _load_pareto,
            "Ppk": _load_ppk,
            "Retest": _load_retest,
            "Time loss": _load_time_loss,
            "Assets": _load_assets,
        }
    )

    def _apply_development_banner() -> None:
        """Show the chip or the note for the rule's state and the active tab."""
        if development_chip is None or development_note is None or tabs is None:
            return
        active = str(tabs.value or "Yield")
        by_measurement = pareto_group_select is not None and (
            pareto_group_select.value == "measurement"
        )
        counts = (
            "readings" if active == "Ppk" or (active == "Pareto" and by_measurement) else "runs"
        )
        chip, note = _development_banner_visibility(development_view[counts], active)
        development_chip.set_visibility(chip)
        development_note.set_visibility(note)

    async def _update_development_chip() -> None:
        """Read what the development rule does for the current filters, then show it."""
        phase_, part_, station_, since_, until_, lot_, profile_, sequence_, definition_ = (
            _filter_args()
        )
        for counts in ("runs", "readings"):
            development_view[counts] = await run.io_bound(
                _fetch_development_view,
                data_dir,
                phase_,
                part_,
                station_,
                since_,
                until_,
                lot_,
                profile_,
                sequence_,
                counts == "readings",
                definition_,
            )
        _apply_development_banner()

    async def _include_development_click() -> None:
        """The chip's click: include development by setting Phase to every phase (its change
        handler refreshes the URL, the chip and the tab)."""
        phase_filter.value = _include_development()

    # One load at a time per page. What is asked for while one runs is done in one more pass.
    loads = {"running": False, "wanted": False, "read_again": False}

    async def _load(*, read_again: bool) -> None:
        loads["wanted"] = True
        loads["read_again"] = loads["read_again"] or read_again
        if loads["running"]:
            return
        loads["running"] = True
        try:
            while loads["wanted"]:
                loads["wanted"] = False
                if loads["read_again"]:
                    loads["read_again"] = False
                    loaded_tabs.clear()
                    day_label_cache["key"] = None
                    await _update_development_chip()
                await _load_active_tab()
        finally:
            loads["running"] = False

    async def _do_refresh() -> None:
        update_url()
        # Read again, also with unchanged filters (the Refresh button, a finished run).
        await _load(read_again=True)

    # Event handlers — async def so NiceGUI preserves client/slot context.
    # Passing lambda-returning-coroutine to on_change causes NiceGUI to
    # schedule the coroutine as a bare Task without client context, which
    # breaks ui.run_javascript (used by push_url_state). Passing async def
    # directly makes NiceGUI wrap it with context before scheduling.
    async def _on_filter_change(_: Any = None) -> None:
        await _do_refresh()

    async def _on_tab_change(_: Any) -> None:
        update_url()
        _apply_development_banner()
        await _load(read_again=False)

    async def _first_load() -> None:
        await _update_development_chip()
        await _load(read_again=False)

    # ---------------------------------------------------------------------------
    # Build chrome. Container variables are assigned here; closures above
    # see the real values on the next call (Python closure cell semantics).
    # ---------------------------------------------------------------------------

    with page_layout():
        page_header("Metrics", icon="analytics")

        # data-testid attributes are stable selectors for the
        # screenshot-regeneration script (scripts/regenerate-ui-
        # screenshots.py). Don't drop them without updating that
        # script's MANIFEST.
        with filter_row().props('data-testid="metrics-filters"'):
            phase_filter = multi_select_filter(
                "Phase",
                phase_choices,
                initial_phase,
                on_change=_on_filter_change,
                classes="w-56",
                placeholder="Phase (development hidden when other phases exist)",
            )

            initial_part = [p for p in part if p in parts]
            part_filter = multi_select_filter(
                "Part",
                parts,
                initial_part,
                on_change=_on_filter_change,
                classes="w-64",
                placeholder="All parts",
            )

            initial_station = [s for s in station if s in stations]
            station_filter = multi_select_filter(
                "Hostname",
                stations,
                initial_station,
                on_change=_on_filter_change,
                classes="w-64",
                placeholder="All hostnames",
            )

            definition_filter = multi_select_filter(
                "Station definition",
                definitions,
                [d for d in definition if d in definitions],
                on_change=_on_filter_change,
                classes="w-64",
                placeholder="All station definitions",
            )

            initial_profile = [p for p in profile if p in profiles]
            profile_filter = multi_select_filter(
                "Profile",
                profiles,
                initial_profile,
                on_change=_on_filter_change,
                classes="w-56",
                placeholder="All profiles",
            )

            # A choice only when there are at least two sequences in the data.
            has_choice = len(sequences) >= 2
            sequence_filter = multi_select_filter(
                "Sequence",
                sequences,
                [s for s in sequence if s in sequences] if has_choice else [],
                on_change=_on_filter_change,
                classes="w-56",
                placeholder="All sequences",
            )
            sequence_filter.set_visibility(has_choice)

            lot_filter = (
                ui.input(
                    label="Lot (optional)",
                    value=lot,
                    placeholder="Leave blank for all",
                    on_change=_on_filter_change,
                )
                .classes("w-40")
                .props("debounce=500")
            )

            since_filter = station_date_input(
                "Since (optional)",
                value=since or None,
                on_change=_on_filter_change,
                classes="w-40",
            )

            until_filter = station_date_input(
                "Until (optional)",
                value=until or None,
                on_change=_on_filter_change,
                classes="w-40",
            )

            refresh_button(_on_filter_change)

            development_chip = ui.chip(
                _DEVELOPMENT_HIDDEN_LABEL,
                icon="visibility_off",
                on_click=_include_development_click,
            ).props('data-testid="metrics-development-hidden"')
            development_chip.tooltip("Click to include development runs")
            development_chip.set_visibility(False)
            development_note = (
                ui.label(_DEVELOPMENT_ONLY_NOTE)
                .props('data-testid="metrics-development-only"')
                .classes("text-sm text-muted")
            )
            development_note.set_visibility(False)

        with ui.tabs(on_change=_on_tab_change).classes("w-full") as tabs:
            yield_tab = ui.tab("Yield", icon="check_circle")
            pareto_tab = ui.tab("Pareto", icon="bar_chart")
            ppk_tab = ui.tab("Ppk", icon="show_chart")
            retest_tab = ui.tab("Retest", icon="loop")
            time_loss_tab = ui.tab("Time loss", icon="timer_off")
            assets_tab = ui.tab("Assets", icon="memory")

        valid_tab_names = {"Yield", "Pareto", "Ppk", "Retest", "Time loss", "Assets"}
        initial_tab_name = tab if tab in valid_tab_names else "Yield"
        tabs.set_value(initial_tab_name)

        with ui.tab_panels(tabs, value=initial_tab_name).classes("w-full"):
            with ui.tab_panel(yield_tab).props('data-testid="metrics-yield"'):
                summary_container = ui.row().classes("w-full gap-4")
                sequence_table_container = ui.column().classes("w-full")
                trend_chart_container = ui.column().classes("w-full")
                time_stats_container = ui.column().classes("w-full")
            with ui.tab_panel(pareto_tab).props('data-testid="metrics-pareto"'):
                pareto_group_select = ui.select(
                    options={
                        "part": "Part (most-failing uut_part_number)",
                        "step": "Step (most-failing step_path)",
                        "measurement": "Measurement (historical: limit-bearing measures)",
                    },
                    value=initial_pareto_group,
                    label="Group by",
                    on_change=_on_filter_change,
                ).classes("w-96")
                pareto_chart_container = ui.column().classes("w-full")
            with ui.tab_panel(ppk_tab).props('data-testid="metrics-ppk"'):
                ppk_readings_select = ui.select(
                    options=_READINGS_LABELS,
                    value=initial_readings,
                    label="Readings of each unit",
                    on_change=_on_filter_change,
                ).classes("w-64")
                ppk_table_container = ui.column().classes("w-full")
            with ui.tab_panel(retest_tab).props('data-testid="metrics-retest"'):
                retest_container = ui.column().classes("w-full")
            with ui.tab_panel(time_loss_tab).props('data-testid="metrics-time-loss"'):
                time_loss_container = ui.column().classes("w-full")
            with ui.tab_panel(assets_tab).props('data-testid="metrics-assets"'):
                assets_container = ui.column().classes("w-full")

    # Render skeleton only for the ACTIVE tab's containers. Non-active tab
    # panels are hidden by CSS — rendering skeletons in them would add
    # invisible height that causes spurious scrollbars.
    _skeleton_map = {
        "Yield": [
            (summary_container, "h-16"),
            (trend_chart_container, "h-48"),
            (time_stats_container, "h-20"),
        ],
        "Pareto": [(pareto_chart_container, "h-48")],
        "Ppk": [(ppk_table_container, "h-48")],
        "Retest": [(retest_container, "h-48")],
        "Time loss": [(time_loss_container, "h-48")],
        "Assets": [(assets_container, "h-32")],
    }
    for container, height in _skeleton_map.get(initial_tab_name, _skeleton_map["Yield"]):
        render_skeleton(container, height)

    # First data load fires after the page renders.
    drawn_at = datetime.now(UTC)  # before the first load, for the subscribe below
    ui.timer(0.0, _first_load, once=True)

    # Live updates: ``run.materialized`` says the index holds a finished run. ``run.ended`` comes
    # before that, so a reload on it can miss the run.
    try:
        event_store = EventStore.get_shared(resolve_data_dir())
        subscribe_with_refresh(event_store, ["run.materialized"], _do_refresh, drawn_at=drawn_at)
    except (ConfigError, FlightQueryError, OSError, RuntimeError) as exc:
        logger.warning("Live updates unavailable: %s", exc)


# ---------------------------------------------------------------------------
# Pure data-fetch functions — no UI; safe to call via run.io_bound
# ---------------------------------------------------------------------------


# The Phase filter's "every phase" value: what the chip sets, and what the URL carries as
# ``phase=all``. The queries read it as no phase filter.
_PHASE_ALL = "all"
_DEVELOPMENT_HIDDEN_LABEL = "development hidden"
_DEVELOPMENT_ONLY_NOTE = "Showing development runs. None are production or validation yet."


def _phase_options(found: list[str], asked: list[str] | None = None) -> list[str]:
    """The Phase filter's choices: every phase, then :func:`phase_options`."""
    return list(dict.fromkeys((_PHASE_ALL, *phase_options(found, asked or ()))))


def _initial_filter_state(
    phases: list[str], since: str, now: datetime | None = None
) -> tuple[list[str], str]:
    """The Phase and Since the page opens with: the URL's phases (none is forced, so the
    development rule decides) and its Since, defaulting to 30 days ago."""
    if not since:
        since = ((now or datetime.now(UTC)) - timedelta(days=30)).date().isoformat()
    return list(phases), since


def _include_development() -> list[str]:
    """The Phase the chip's click sets: every phase, development included."""
    return [_PHASE_ALL]


def _development_banner_visibility(view: DevelopmentView, active_tab: str) -> tuple[bool, bool]:
    """(chip shown, note shown) for the rule's state and the active tab. The Assets tab does
    not use the Phase filter, so it shows neither."""
    if active_tab == "Assets":
        return False, False
    return view == "hidden", view == "only"


def _fetch_development_view(
    data_dir: str,
    phase: str | list[str] | None,
    part: str | list[str] | None,
    station: str | list[str] | None,
    since: str | None,
    until: str | None,
    lot: str | list[str] | None = None,
    profile: str | list[str] | None = None,
    sequence: str | list[str] | None = None,
    readings_only: bool = False,
    definition: str | list[str] | None = None,
) -> DevelopmentView:
    """What the development rule does for these filters (the chip's and the note's state)."""
    try:
        with MeasurementsQuery(_data_dir=data_dir) as q:
            filters = {
                "uut_part_number": part,
                "station_hostname": station,
                "station_definition": definition,
                "test_phase": phase,
                "since": since,
                "until": until,
                "uut_lot_number": lot,
                "profile_id": profile,
                "sequence_id": sequence,
            }
            if q.development_hidden(**filters, readings_only=readings_only):
                return "hidden"
            only = q.only_development_in_view(**filters, readings_only=readings_only)
            return "only" if only else "none"
    except (OSError, ValueError, RuntimeError):
        return "none"


def _phase_query_arg(selected: list[str]) -> list[str] | None:
    """The phase argument of a metrics query: the picked phases, or ``None`` when none are
    picked so the query's own rule applies (development hidden only when other phases exist)."""
    return selected or None


def _fetch_yield_data(
    data_dir: str,
    phase: str | list[str] | None,
    part: str | list[str] | None,
    station: str | list[str] | None,
    since: str | None,
    until: str | None,
    lot: str | list[str] | None = None,
    profile: str | list[str] | None = None,
    sequence: str | list[str] | None = None,
    readings: ReadingChoice = "first",
    definition: str | list[str] | None = None,
) -> MetricsDashboardData | None:
    """Compute all yield dashboard data. Returns None when filters match no data."""
    with MeasurementsQuery(_data_dir=data_dir) as store:
        overall = store.yield_overall(
            uut_part_number=part,
            station_hostname=station,
            station_definition=definition,
            test_phase=phase,
            since=since,
            until=until,
            uut_lot_number=lot,
            profile_id=profile,
            sequence_id=sequence,
        )
        if overall is None:
            return None

        fpy_num = overall.first_pass_passed
        fpy_den = overall.first_pass_total
        fpy = fpy_num / fpy_den if fpy_den else None

        final_yield = overall.final_passed / fpy_den if fpy_den else None

        by_sequence = store.yield_by_sequence(
            uut_part_number=part,
            station_hostname=station,
            station_definition=definition,
            test_phase=phase,
            since=since,
            until=until,
            uut_lot_number=lot,
            profile_id=profile,
            sequence_id=sequence,
        )

        ppk_data = store.ppk(
            uut_part_number=part,
            station_hostname=station,
            station_definition=definition,
            test_phase=phase,
            since=since,
            until=until,
            uut_lot_number=lot,
            profile_id=profile,
            sequence_id=sequence,
            readings=readings,
        )

        trend_data = store.trend(
            uut_part_number=part,
            station_hostname=station,
            station_definition=definition,
            test_phase=phase,
            since=since,
            until=until,
            period="day",
            uut_lot_number=lot,
            profile_id=profile,
            sequence_id=sequence,
        )

    time_stats = {
        "avg_seconds": overall.avg_duration_seconds,
        "min_seconds": overall.min_duration_seconds,
        "max_seconds": overall.max_duration_seconds,
        "p95_seconds": overall.p95_duration_seconds,
        "count": overall.total_runs,
    }

    return {
        "fpy": fpy,
        "final_yield": final_yield,
        "total_runs": overall.total_runs,
        "total_failed": overall.failed,
        "units_without_attempt": overall.units_without_attempt,
        "rty": overall.rty,
        "dpmo": overall.dpmo,
        "by_sequence": by_sequence,
        "ppk_data": ppk_data,
        "trend_data": trend_data,
        "time_stats": time_stats,
    }


def _fetch_run_level_counts(
    data_dir: str,
    phase: str | list[str] | None,
    part: str | list[str] | None,
    station: str | list[str] | None,
    since: str | None,
    until: str | None,
    lot: str | list[str] | None = None,
    profile: str | list[str] | None = None,
    sequence: str | list[str] | None = None,
    definition: str | list[str] | None = None,
) -> dict[str, int]:
    """Return outcome → count over the page's filters from RunsQuery. Empty dict on error."""
    phases = [p for p in (phase if isinstance(phase, list) else [phase]) if p]
    filters: dict[str, Any] = {
        "test_phase": None if _PHASE_ALL in phases else (phases or None),
        "uut_part_number": part,
        "station_hostname": station,
        "station_definition": definition,
        "uut_lot_number": lot,
        "profile_id": profile,
        "sequence_id": sequence,
        "since": since or None,
        "until": until or None,
    }
    try:
        with RunsQuery(_data_dir=data_dir) as q:
            counts = {
                outcome: q.count(outcome=outcome, **filters)
                for outcome in ("passed", "failed", "errored")
            }
            counts["other"] = q.count(**filters) - sum(counts.values())
            return counts
    except (OSError, ValueError, RuntimeError):
        return {}


def _fetch_pareto_data(
    data_dir: str,
    group_by: str,
    phase: str | list[str] | None,
    part: str | list[str] | None,
    station: str | list[str] | None,
    since: str | None,
    until: str | None,
    lot: str | list[str] | None = None,
    profile: str | list[str] | None = None,
    sequence: str | list[str] | None = None,
    definition: str | list[str] | None = None,
) -> tuple[list[dict[str, Any]], str, str, str, str | None]:
    """Fetch pareto rows for the selected lens. Returns (rows, title, subtitle, bucket_label,
    nothing_to_rank); the last says why there are no rows although something failed.

    All three lenses return rows in the shared shape expected by
    ``_render_pareto_chart``: ``{bucket, failed_count, total,
    fail_rate_pct}``. Measurement rows are normalized here.
    """
    nothing_to_rank = None
    if group_by == "step":
        try:
            with StepsQuery(_data_dir=data_dir) as q:
                rows = q.pareto(
                    top_n=15,
                    test_phase=phase,
                    uut_part_number=part,
                    station_hostname=station,
                    station_definition=definition,
                    uut_lot_number=lot,
                    profile_id=profile,
                    sequence_id=sequence,
                    since=since,
                    until=until,
                )
                if not rows and q._failures_lack_value(
                    test_phase=phase,
                    uut_part_number=part,
                    station_hostname=station,
                    station_definition=definition,
                    uut_lot_number=lot,
                    profile_id=profile,
                    sequence_id=sequence,
                    since=since,
                    until=until,
                ):
                    nothing_to_rank = (
                        "The failed steps have no step path, so there is no step to rank. "
                        "Set Group by to Measurement."
                    )
        except (OSError, ValueError, RuntimeError):
            rows = []
        return (
            rows,
            "Failing steps",
            "Top 15 step_path buckets with the most failed/errored steps.",
            "step",
            nothing_to_rank,
        )
    elif group_by == "measurement":
        try:
            with MeasurementsQuery(_data_dir=data_dir) as q:
                raw = q.pareto(
                    uut_part_number=part,
                    station_hostname=station,
                    station_definition=definition,
                    test_phase=phase,
                    since=since,
                    until=until,
                    top_n=15,
                    uut_lot_number=lot,
                    profile_id=profile,
                    sequence_id=sequence,
                )
        except (OSError, ValueError, RuntimeError):
            raw = []
        return (
            _normalize_measurement_pareto_rows(raw),
            "Failing measurements",
            "Top 15 limit-bearing measurements with the most failures.",
            "measurement",
            None,
        )
    else:  # part (default)
        try:
            with RunsQuery(_data_dir=data_dir) as q:
                rows = q.pareto(
                    group_by="uut_part_number",
                    top_n=15,
                    test_phase=phase,
                    uut_part_number=part,
                    station_hostname=station,
                    station_definition=definition,
                    uut_lot_number=lot,
                    profile_id=profile,
                    sequence_id=sequence,
                    since=since,
                    until=until,
                )
                if not rows and q._failures_lack_value(
                    "uut_part_number",
                    test_phase=phase,
                    uut_part_number=part,
                    station_hostname=station,
                    station_definition=definition,
                    uut_lot_number=lot,
                    profile_id=profile,
                    sequence_id=sequence,
                    since=since,
                    until=until,
                ):
                    nothing_to_rank = (
                        "The failed runs have no part number, so there is no part to rank. "
                        "Set Group by to Step."
                    )
        except (OSError, ValueError, RuntimeError):
            rows = []
        return (
            rows,
            "Failing parts",
            "Top 15 uut_part_number buckets with the most failed/errored runs.",
            "part",
            nothing_to_rank,
        )


def _safe_metric_query(
    data_dir: str,
    phase: str | list[str] | None,
    part: str | list[str] | None,
    station: str | list[str] | None,
    since: str | None,
    until: str | None,
    method: str,
    lot: str | list[str] | None = None,
    profile: str | list[str] | None = None,
    sequence: str | list[str] | None = None,
    definition: str | list[str] | None = None,
) -> list[Any]:
    """Run a MeasurementsQuery method, returning [] on any failure."""
    try:
        with MeasurementsQuery(_data_dir=data_dir) as store:
            fn = getattr(store, method)
            return fn(
                uut_part_number=part,
                station_hostname=station,
                station_definition=definition,
                test_phase=phase,
                since=since,
                until=until,
                period="day",
                uut_lot_number=lot,
                profile_id=profile,
                sequence_id=sequence,
            )
    except (OSError, ValueError, RuntimeError):
        return []


def _local_midnight(day: str, *, days_later: int = 0) -> datetime:
    """The instant ``day`` (``YYYY-MM-DD``) starts in this computer's time zone, in UTC."""
    start = datetime.fromisoformat(day) + timedelta(days=days_later)
    return start.astimezone(UTC)  # a naive time is read as local time


def _compute_instrument_utilization(
    data_dir: str,
    since: str | None,
    until: str | None,
) -> list[dict]:
    """Pair connect/disconnect events into per-instrument utilization rows.

    ``since`` and ``until`` are days of this computer's time zone, both included: a connection
    still open when ``until``'s day ends counts up to then.
    """
    from datetime import datetime as _dt

    base = resolve_data_dir(data_dir)
    if not (events_folder(base)).exists():
        return []
    since_dt = _local_midnight(since) if since else None
    until_end = _local_midnight(until, days_later=1) if until else None
    store = EventStore.get_shared(base)
    connects = store.events(event_type="instrument.connected", since=since_dt)
    disconnects = store.events(event_type="instrument.disconnected", since=since_dt)

    disconnect_idx: dict[tuple[str, str], list[_dt]] = {}
    for ev in disconnects:
        sid = str(ev.get("session_id") or "")
        role = str(ev.get("role") or ev.get("instrument_role") or "")
        key = (sid, role)
        ts = ev.get("occurred_at")
        if isinstance(ts, str):
            ts = ensure_utc(_dt.fromisoformat(ts))
        if isinstance(ts, _dt):
            disconnect_idx.setdefault(key, []).append(ts)

    # One connection can be reported more than once (when it connects, and again as a run
    # starts): reports that end at the same disconnect are one, from the earliest of them.
    started: dict[tuple[str, str, str, _dt | None], _dt] = {}
    for ev in connects:
        if not ev.get("connected"):
            continue  # named for the run but not connected
        role = str(ev.get("role") or ev.get("instrument_role") or "")
        resource = str(ev.get("resource_name") or "")
        sid = str(ev.get("session_id") or "")
        ts = ev.get("occurred_at")
        if isinstance(ts, str):
            ts = ensure_utc(_dt.fromisoformat(ts))
        if not isinstance(ts, _dt):
            continue
        matches = disconnect_idx.get((sid, role)) or []
        connection = (sid, role, resource, min((d for d in matches if d > ts), default=None))
        started[connection] = min(ts, started.get(connection, ts))

    accum: dict[tuple[str, str], dict[str, Any]] = {}
    for (sid, role, resource, end), ts in started.items():
        if until_end is not None and ts >= until_end:
            continue
        end = end or _dt.now(tz=UTC)
        if until_end is not None:
            end = min(end, until_end)
        duration = max(0.0, (end - ts).total_seconds())
        key = (role, resource)
        bucket = accum.setdefault(
            key,
            {"role": role, "resource_name": resource, "sessions": set(), "connected_s": 0.0},
        )
        bucket["sessions"].add(sid)
        bucket["connected_s"] += duration

    rows = [
        {
            "role": v["role"],
            "resource_name": v["resource_name"],
            "sessions": len(v["sessions"]),
            "connected_s": v["connected_s"],
        }
        for v in accum.values()
    ]
    rows.sort(key=lambda r: r["connected_s"], reverse=True)
    return rows


# ---------------------------------------------------------------------------
# Pure render functions — UI only; no data fetches; all run on event loop
# ---------------------------------------------------------------------------


def _render_run_level_fallback_body(
    container: Any,
    outcomes: dict[str, int],
) -> None:
    """Render run-level outcome cards from pre-fetched outcome counts."""
    container.clear()
    total = sum(outcomes.values())
    if total == 0:
        with container:
            ui.label("No runs recorded yet.").classes("text-muted italic")
            ui.label(
                "Once a test runs (via ``testerkit serve``, ``pytest`` directly, "
                "or any test runner that loads the testerkit plugin) it will "
                "appear here."
            ).classes("text-xs text-muted")
        return

    passed = outcomes.get("passed", 0)
    failed = outcomes.get("failed", 0)
    errored = outcomes.get("errored", 0)
    pass_rate = (passed / total) * 100 if total else 0.0

    with container:
        _metric_card("Total Runs", str(total), "list_alt", "muted")
        _metric_card("Pass Rate", f"{pass_rate:.1f}%", "check_circle", "pass")
        _metric_card("Failed", str(failed), "error", "fail")
        _metric_card("Errored", str(errored), "warning", "warn")


def _render_summary_cards(
    container: Any,
    fpy: float | None,
    final_yield: float | None,
    total_runs: int,
    total_failures: int,
    rty: float | None,
    dpmo: float | None,
    units_without_attempt: int,
    sequences: int,
) -> None:
    """Render summary metric cards."""
    container.clear()
    dpmo_str = format_number(int(dpmo)) if dpmo is not None else "—"
    # One width for every card: six in a row, or four and three when the seventh shows.
    columns = "xl:grid-cols-4" if units_without_attempt else "xl:grid-cols-6"
    with (
        container,
        ui.element("div").classes(f"w-full grid grid-cols-2 md:grid-cols-3 {columns} gap-4"),
    ):
        _metric_card("First Pass Yield", _percent(fpy), "check_circle", "pass")
        _metric_card("Final Yield", _percent(final_yield), "verified", "accent")
        _metric_card("RTY", _percent(rty), "playlist_add_check", "chart-6")
        _metric_card("Total Runs", str(total_runs), "list_alt", "muted")
        _metric_card("Total Failures", str(total_failures), "error", "fail")
        _metric_card("DPMO", dpmo_str, "pest_control", "warn")
        if units_without_attempt:
            _metric_card(
                "Units without an attempt", str(units_without_attempt), "device_unknown", "warn"
            )
    with container:
        ui.label(_yield_note(sequences)).classes("w-full text-sm text-muted")


_READINGS_LABELS = {"first": "First per unit", "last": "Last per unit", "all": "All"}

_YIELD_COUNTS_NOTE = (
    "First pass and final yield count the units whose first test is in this view (dates, "
    "hostname, station definition, lot, profile). "
)
_PPK_SHOWN = 15


def _yield_note(sequences: int) -> str:
    """What the yields count; runs per unit is only in the table for two or more sequences."""
    runs = "Total yield and runs per unit count" if sequences >= 2 else "Total yield counts"
    return f"{_YIELD_COUNTS_NOTE}{runs} the runs in it."


def _ppk_caption(rows: list[Any], readings: str) -> str:
    """Which readings the Ppk table counts, and how many its rows leave out."""
    left_out = sum(row.readings_left_out for row in rows[:_PPK_SHOWN])
    return (
        f"Readings of each unit: {_READINGS_LABELS[readings].lower()}. "
        f"{left_out} left out of the rows shown."
    )


def _percent(fraction: float | None) -> str:
    return f"{fraction * 100:.1f}%" if fraction is not None else "—"


_STATION_COLUMNS = [
    {"name": "hostname", "label": "Hostname", "field": "hostname", "align": "left"},
    {
        "name": "definition",
        "label": "Station definition",
        "field": "definition",
        "align": "left",
    },
]


def _station_fields(row: Any) -> dict[str, str]:
    """A row's values under ``_STATION_COLUMNS``."""
    return {"hostname": row.station_hostname, "definition": row.station_definition or "—"}


def _period_labels(rows: list[Any]) -> list[str]:
    """A bar chart's labels: the period, with the hostname and station definition where two of
    them share a period."""
    named = [" · ".join(v for v in (r.station_hostname, r.station_definition) if v) for r in rows]
    stations: dict[str, set[str]] = {}
    for row, station in zip(rows, named, strict=True):
        stations.setdefault(str(row.period), set()).add(station)
    return [
        f"{row.period} ({station})" if len(stations[str(row.period)]) > 1 else str(row.period)
        for row, station in zip(rows, named, strict=True)
    ]


def _render_sequence_table(container: Any, rows: list[Any]) -> None:
    """One row of yield per sequence (runs without one form their own group), when there
    are two or more."""
    container.clear()
    if len(rows) < 2:
        return
    labels = [
        ("sequence", "Sequence"),
        ("units", "Units first tested"),
        ("fpy", "First pass yield"),
        ("final", "Final yield"),
        ("runs", "Runs"),
        ("total", "Total yield"),
        ("per_unit", "Runs per unit"),
        ("no_attempt", "Units without an attempt"),
    ]
    with container, ui.card().classes("w-full"):
        ui.label("Yield by sequence").classes("text-lg font-semibold")
        data_table(
            columns=[
                {
                    "name": name,
                    "label": label,
                    "field": name,
                    "align": "left" if name == "sequence" else "right",
                }
                for name, label in labels
            ],
            rows=[
                {
                    "sequence": r.sequence_id,
                    "units": r.first_pass_total,
                    "fpy": _percent(
                        r.first_pass_passed / r.first_pass_total if r.first_pass_total else None
                    ),
                    "final": _percent(
                        r.final_passed / r.first_pass_total if r.first_pass_total else None
                    ),
                    "runs": r.attempts,
                    "total": _percent(r.total_yield),
                    "per_unit": (f"{r.runs_per_unit:.2f}" if r.runs_per_unit is not None else "—"),
                    "no_attempt": r.units_without_attempt,
                }
                for r in rows
            ],
            row_key="sequence",
        )


def _metric_card(label: str, value: str, icon: str, color: str) -> None:
    with ui.card().classes("flex-1 min-w-40"):
        with ui.column().classes("gap-2"):
            with ui.row().classes("items-center gap-2"):
                ui.icon(icon).classes(f"text-{color}")
                ui.label(label).classes("text-sm text-muted")
            ui.label(value).classes("text-3xl font-bold text-text")


def _normalize_measurement_pareto_rows(raw: list[Any]) -> list[dict[str, Any]]:
    """Normalize MeasurementsQuery.pareto rows to the shared failure-pareto shape."""
    return pareto_buckets(raw)


def _render_pareto_chart(
    container: Any,
    rows: list[dict[str, Any]],
    *,
    title: str,
    subtitle: str,
    bucket_label: str,
    nothing_to_rank: str | None = None,
) -> None:
    """Shared bar+cumulative chart for all failure-pareto lenses."""
    container.clear()
    if not rows:
        render_empty_card(
            container,
            title,
            nothing_to_rank
            or f"No failed runs/steps recorded — once a {bucket_label} starts "
            "failing it'll show up here.",
        )
        return

    counts = [int(r.get("failed_count") or 0) for r in rows]
    total = sum(counts) or 1
    cumulative: list[float] = []
    running = 0.0
    for c in counts:
        running += c
        cumulative.append(round(running / total * 100, 1))

    with container, ui.card().classes("w-full"):
        with ui.card_section():
            ui.label(title).classes("font-semibold")
            ui.label(subtitle).classes("text-xs text-muted")
        ui.echart(
            {
                "tooltip": {"trigger": "axis", "axisPointer": {"type": "cross"}},
                "legend": {"data": ["Failures", "Cumulative %"], "top": 0},
                "grid": {"left": 60, "right": 60, "top": 40, "bottom": 110},
                "xAxis": [
                    {
                        "type": "category",
                        "data": [str(r.get("bucket") or "(none)") for r in rows],
                        "axisPointer": {"type": "shadow"},
                        "axisLabel": {"rotate": 30, "interval": 0, "fontSize": 10},
                    }
                ],
                "yAxis": [
                    {"type": "value", "name": "Failures"},
                    {
                        "type": "value",
                        "name": "Cumulative %",
                        "min": 0,
                        "max": 100,
                        "axisLabel": {"formatter": "{value}%"},
                    },
                ],
                "series": [
                    {
                        "name": "Failures",
                        "type": "bar",
                        "data": counts,
                        "itemStyle": {"color": colour("fail")},
                    },
                    {
                        "name": "Cumulative %",
                        "type": "line",
                        "yAxisIndex": 1,
                        "data": cumulative,
                        "itemStyle": {"color": colour("text")},
                        "lineStyle": {"width": 2},
                        "symbol": "circle",
                        "symbolSize": 6,
                    },
                ],
            }
        ).classes("w-full h-96")


def _render_ppk_table(container: Any, ppk_data: list[Any], readings: str) -> None:
    """Render Ppk table with color coding."""
    container.clear()

    if not ppk_data:
        render_empty_card(
            container,
            "Process Performance (Ppk)",
            "No row has 10 readings. A row is one step at one set of conditions: run more "
            "units, or choose All under Readings of each unit.",
        )
        return

    with container:
        with ui.card().classes("w-full h-fit"):
            ui.label("Process Performance (Ppk)").classes("text-lg font-semibold")
            ui.label(_ppk_caption(ppk_data, readings)).classes("text-sm text-muted mb-4")

            columns = [
                {
                    "name": "measurement",
                    "label": "Measurement",
                    "field": "measurement",
                    "align": "left",
                },
                {"name": "step", "label": "Step", "field": "step", "align": "left"},
                {
                    "name": "conditions",
                    "label": "Conditions",
                    "field": "conditions",
                    "align": "left",
                },
                *_STATION_COLUMNS,
                {
                    "name": "characteristic",
                    "label": "Characteristic",
                    "field": "characteristic",
                    "align": "left",
                },
                {"name": "pin", "label": "Pin", "field": "pin", "align": "left"},
                {"name": "unit", "label": "Unit", "field": "unit", "align": "left"},
                {"name": "ppk", "label": "Ppk", "field": "ppk", "align": "center"},
                {"name": "mean", "label": "Mean", "field": "mean", "align": "center"},
                {"name": "sigma", "label": "σ", "field": "sigma", "align": "center"},
                {"name": "n", "label": "n", "field": "n", "align": "center"},
                {"name": "left_out", "label": "Left out", "field": "left_out", "align": "center"},
            ]

            rows = []
            shown = ppk_data[:_PPK_SHOWN]
            steps = with_files([(i.step_path or "—", i.step_target) for i in shown])
            for item, step in zip(shown, steps, strict=True):
                ppk_val = item.ppk
                # Composite key: rows can share a measurement name across
                # characteristics / pins (the Ppk grain), so name alone is not unique.
                key = "|".join(
                    str(part)
                    for part in (
                        item.uut_part_number,
                        item.station_hostname,
                        item.station_definition,
                        item.step_path,
                        item.step_target,
                        item.input_set_code,
                        item.measurement_name,
                        item.characteristic,
                        item.uut_pin,
                        item.measurement_unit,
                        item.lsl,
                        item.usl,
                    )
                )
                row = {
                    "_key": key,
                    "measurement": item.measurement_name,
                    "step": step,
                    "conditions": item.conditions,
                    **_station_fields(item),
                    "characteristic": item.characteristic or "—",
                    "pin": item.uut_pin or "—",
                    "unit": item.measurement_unit or "—",
                    "ppk": f"{ppk_val:.2f}" if ppk_val is not None else "N/A",
                    "mean": statistic_text(item.mean, 3),
                    "sigma": statistic_text(item.sigma, 3),
                    "n": str(item.n),
                    "left_out": str(item.readings_left_out),
                }
                rows.append(row)

            table = data_table(columns=columns, rows=rows, row_key="_key")
            table.add_slot(
                "body-cell-ppk",
                r"""
                <q-td :props="props">
                    <q-badge :class="
                        props.value === 'N/A' ? 'bg-skip-soft text-text' :
                        parseFloat(props.value) >= 1.33 ? 'bg-pass-soft text-pass' :
                        parseFloat(props.value) >= 1.0 ? 'bg-warn-soft text-warn' :
                        'bg-fail-soft text-fail'
                    ">
                        {{ props.value }}
                    </q-badge>
                </q-td>
                """,
            )


def _fetch_day_label(
    data_dir: str,
    part: list[str] | None,
    station: list[str] | None,
    since: str | None,
    until: str | None,
    definition: str | list[str] | None = None,
) -> str:
    """The station-day label for the page's filters: the picked parts, hostnames and station
    definitions narrow it."""
    with MeasurementsQuery(_data_dir=data_dir) as q:
        return q.station_day_label(
            uut_part_number=part,
            station_hostname=station,
            station_definition=definition,
            since=since or None,
            until=until or None,
        ).label


def _render_trend_chart(container: Any, trend_data: list[Any], day_label: str) -> None:
    """Render yield trend over time."""
    container.clear()

    if not trend_data:
        render_empty_card(container, "Total yield over time", "No trend data available")
        return

    with container:
        with ui.card().classes("w-full"):
            ui.label("Total yield over time").classes("text-lg font-semibold mb-4")

            dates, lines = _trend_series(trend_data)

            ui.echart(
                {
                    "tooltip": {"trigger": "axis"},
                    "legend": {"data": list(lines), "top": 0},
                    "xAxis": {
                        "type": "category",
                        "data": dates,
                        "name": day_label,
                        "nameLocation": "middle",
                        "nameGap": 28,
                    },
                    "yAxis": {
                        "type": "value",
                        "min": 0,
                        "max": 100,
                        "axisLabel": {"formatter": "{value}%"},
                    },
                    "series": [
                        {
                            "name": sequence,
                            "type": "line",
                            "data": yields,
                            "smooth": True,
                            "connectNulls": True,
                        }
                        for sequence, yields in lines.items()
                    ],
                }
            ).classes("w-full h-64")


def _trend_series(trend_data: list[Any]) -> tuple[list[str], dict[str, list[float | None]]]:
    """The chart's periods, and one yield line per sequence: passed runs per attempt,
    over every part, station and phase in view."""
    counts: dict[tuple[str, str], list[int]] = {}
    for row in trend_data:
        cell = counts.setdefault((row.sequence_id, str(row.period)), [0, 0])
        cell[0] += row.passed
        cell[1] += row.total
    dates = sorted({period for _, period in counts})
    lines: dict[str, list[float | None]] = {}
    for sequence in sorted({sequence for sequence, _ in counts}):
        cells = [counts.get((sequence, period)) for period in dates]
        lines[sequence] = [round(c[0] * 100 / c[1], 1) if c else None for c in cells]
    return dates, lines


def _render_time_stats(container: Any, time_stats: dict[str, Any]) -> None:
    """Render test time statistics."""
    container.clear()

    if not time_stats:
        render_empty_card(container, "Test Time Statistics", "No timing data available")
        return

    with container:
        with ui.card().classes("w-full"):
            ui.label("Test Time Statistics").classes("text-lg font-semibold mb-4")
            with ui.row().classes("gap-6 flex-wrap"):
                avg_seconds = time_stats.get("avg_seconds")
                min_seconds = time_stats.get("min_seconds")
                max_seconds = time_stats.get("max_seconds")
                p95_seconds = time_stats.get("p95_seconds")
                _time_stat_card(
                    "Average", f"{avg_seconds:.1f}s" if avg_seconds is not None else "N/A"
                )
                _time_stat_card(
                    "Minimum", f"{min_seconds:.1f}s" if min_seconds is not None else "N/A"
                )
                _time_stat_card(
                    "Maximum", f"{max_seconds:.1f}s" if max_seconds is not None else "N/A"
                )
                _time_stat_card("P95", f"{p95_seconds:.1f}s" if p95_seconds is not None else "N/A")


def _time_stat_card(label: str, value: str) -> None:
    with ui.card().classes("px-6 py-4"):
        ui.label(label).classes("text-sm text-muted")
        ui.label(value).classes("text-xl font-bold text-text mt-1")


def _render_retest_body(container: Any, rows: list[Any], day_label: str) -> None:
    """Render the Retest tab from pre-fetched rows."""
    container.clear()
    if not rows:
        render_empty_card(
            container,
            "Retest rates",
            "No retest data — once a run has passed, failed or errored, this populates.",
        )
        return

    with container, ui.card().classes("w-full"):
        with ui.card_section():
            ui.label("Retest rates").classes("font-semibold")
            ui.label(
                "How many units were run more than once with the same sequence, on any day "
                "and any computer. Each unit counts on the day, hostname and station "
                "definition of its first run."
            ).classes("text-xs text-muted")
        ui.echart(
            {
                "tooltip": {"trigger": "axis"},
                "grid": {"left": 50, "right": 30, "top": 30, "bottom": 50},
                "xAxis": {
                    "type": "category",
                    "data": _period_labels(rows),
                    "name": day_label,
                    "nameLocation": "middle",
                    "nameGap": 28,
                },
                "yAxis": {
                    "type": "value",
                    "name": "retest %",
                    "axisLabel": {"formatter": "{value}%"},
                },
                "series": [
                    {
                        "type": "bar",
                        "data": [r.retest_rate or 0 for r in rows],
                        "itemStyle": {"color": colour("warn")},
                    }
                ],
            }
        ).classes("w-full h-72")
        columns = [
            {"name": "period", "label": day_label, "field": "period", "align": "left"},
            *_STATION_COLUMNS,
            {"name": "units", "label": "Units", "field": "units", "align": "right"},
            {"name": "retested", "label": "Retested", "field": "retested", "align": "right"},
            {"name": "rate", "label": "Rate", "field": "rate", "align": "right"},
            {
                "name": "avg_retries",
                "label": "Avg retests",
                "field": "avg_retries",
                "align": "right",
            },
        ]
        data_table(
            columns=columns,
            rows=[
                {
                    "id": str(idx),
                    "period": str(r.period),
                    **_station_fields(r),
                    "units": r.total_serials,
                    "retested": r.retested_count,
                    "rate": f"{r.retest_rate or 0:.1f}%",
                    "avg_retries": f"{r.avg_retries or 0:.2f}",
                }
                for idx, r in enumerate(rows)
            ],
            row_key="id",
        )


def _render_time_loss_body(container: Any, rows: list[Any], day_label: str) -> None:
    """Render the Time-loss tab from pre-fetched rows."""
    container.clear()
    if not rows:
        render_empty_card(
            container,
            "Time loss",
            "No timing data yet — once a run has ended, this populates.",
        )
        return

    with container, ui.card().classes("w-full"):
        with ui.card_section():
            ui.label("Time loss").classes("font-semibold")
            ui.label(
                "Wall-clock time spent on failed and errored runs per period — "
                "where the rig was busy but produced no good data."
            ).classes("text-xs text-muted")
        ui.echart(
            {
                "tooltip": {"trigger": "axis"},
                "legend": {"data": ["pass", "fail", "error"], "top": 0},
                "grid": {"left": 60, "right": 30, "top": 40, "bottom": 50},
                "xAxis": {
                    "type": "category",
                    "data": _period_labels(rows),
                    "name": day_label,
                    "nameLocation": "middle",
                    "nameGap": 28,
                },
                "yAxis": {"type": "value", "name": "seconds"},
                "series": [
                    {
                        "name": "pass",
                        "type": "bar",
                        "stack": "time",
                        "itemStyle": {"color": colour("pass")},
                        "data": [r.pass_time_seconds or 0 for r in rows],
                    },
                    {
                        "name": "fail",
                        "type": "bar",
                        "stack": "time",
                        "itemStyle": {"color": colour("fail")},
                        "data": [r.fail_time_seconds or 0 for r in rows],
                    },
                    {
                        "name": "error",
                        "type": "bar",
                        "stack": "time",
                        "itemStyle": {"color": colour("warn")},
                        "data": [r.error_time_seconds or 0 for r in rows],
                    },
                ],
            }
        ).classes("w-full h-72")
        columns = [
            {"name": "period", "label": day_label, "field": "period", "align": "left"},
            *_STATION_COLUMNS,
            {"name": "total", "label": "Total (s)", "field": "total", "align": "right"},
            {"name": "pass", "label": "Pass (s)", "field": "pass_s", "align": "right"},
            {"name": "fail", "label": "Fail (s)", "field": "fail_s", "align": "right"},
            {"name": "error", "label": "Error (s)", "field": "error_s", "align": "right"},
        ]
        data_table(
            columns=columns,
            rows=[
                {
                    "id": str(idx),
                    "period": str(r.period),
                    **_station_fields(r),
                    "total": f"{(r.total_time_seconds or 0):.1f}",
                    "pass_s": f"{(r.pass_time_seconds or 0):.1f}",
                    "fail_s": f"{(r.fail_time_seconds or 0):.1f}",
                    "error_s": f"{(r.error_time_seconds or 0):.1f}",
                }
                for idx, r in enumerate(rows)
            ],
            row_key="id",
        )


def _render_assets_body(container: Any, pairs: list[dict[str, Any]]) -> None:
    """Render the Assets tab from pre-fetched instrument utilization pairs."""
    container.clear()
    if not pairs:
        render_empty_card(
            container,
            "Asset utilization",
            "No instrument was connected between Since and Until. Choose a wider range, or run "
            "a test on a station with instruments. On this tab Since and Until are days in the "
            "time zone of the computer that serves this page.",
        )
        return

    with container, ui.card().classes("w-full"):
        with ui.card_section():
            ui.label("Asset utilization").classes("font-semibold")
            ui.label(
                "Instrument time-connected over the selected window. "
                "On this tab Since and Until are days in the time zone of the computer that serves "
                "this page. "
                "Filters Phase / Part / Hostname / Station definition / Lot don't apply here — "
                "instruments are keyed by role + resource name, not by run context."
            ).classes("text-xs text-muted")
        columns = [
            {"name": "role", "label": "Role", "field": "role", "align": "left"},
            {
                "name": "resource_name",
                "label": "Resource name",
                "field": "resource_name",
                "align": "left",
            },
            {"name": "sessions", "label": "Sessions", "field": "sessions", "align": "right"},
            {
                "name": "connected_s",
                "label": "Connected (s)",
                "field": "connected_s",
                "align": "right",
            },
            {"name": "share", "label": "Share", "field": "share", "align": "right"},
        ]
        total = sum(p["connected_s"] for p in pairs) or 1
        data_table(
            columns=columns,
            rows=[
                {
                    "id": f"{p['role']}|{p['resource_name']}",
                    "role": p["role"],
                    "resource_name": p["resource_name"],
                    "sessions": p["sessions"],
                    "connected_s": f"{p['connected_s']:.1f}",
                    "share": f"{p['connected_s'] / total * 100:.1f}%",
                }
                for p in pairs
            ],
            row_key="id",
        )
