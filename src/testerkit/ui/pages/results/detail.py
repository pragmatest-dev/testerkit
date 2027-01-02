"""Results detail page — skeleton-first, reactive bindings for in-flight runs."""

from __future__ import annotations

import asyncio
import logging
from collections import Counter
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from functools import partial
from types import MappingProxyType
from typing import Any, NamedTuple
from urllib.parse import urlencode
from uuid import UUID

from fastapi.responses import RedirectResponse
from nicegui import run, ui

from testerkit.config_errors import ConfigError
from testerkit.data._flight_errors import FlightQueryError
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.event_store import EventStore
from testerkit.data.measurement_text import (
    mock_note,
    mock_roles,
    not_started_vectors,
    shown_reason,
)
from testerkit.data.models import RunSummary
from testerkit.data.outcome_colors import outcome_number_class
from testerkit.data.run_ids import AmbiguousRunIdError, short_run_id
from testerkit.data.step_names import retry_words
from testerkit.execution.phase_policy import phase_label, rehearsal_line
from testerkit.execution.sites import site_label
from testerkit.ui.components.artifact_grid import (
    SavedBy,
    SavedGroups,
    captures_by_step,
    files_by_step,
    render_artifact_grid,
    step_labels,
    step_names,
)
from testerkit.ui.components.event_timeline import all_kinds, kind_shown, render_kind_switches
from testerkit.ui.components.file_streams import create_file_streams_panel
from testerkit.ui.components.site_scope import SiteScope
from testerkit.ui.editor.marks import reading_places
from testerkit.ui.pages.channels.list import build_channels_table, channel_row
from testerkit.ui.pages.events.list import MAX_EVENTS, event_rows, render_events_table
from testerkit.ui.pages.results.configuration import configuration_container, load_configuration
from testerkit.ui.pages.results.live_parts import (
    create_output_panel,
    is_launch,
    pending_by_run,
    reached,
    render_launching,
    render_waiting,
    step_of,
    step_rows,
)
from testerkit.ui.pages.results.prompt_pictures import render_prompt_pictures
from testerkit.ui.shared.components import (
    attach_status_chip,
    data_table,
    display_status,
    format_datetime,
    format_number,
    format_percent,
    format_values,
    info_field,
    look_up,
    nested_text,
    page_layout,
    push_url_state,
    render_index_building,
    render_no_data_card,
    render_skeleton,
    stat_card,
    status_chip_classes,
    status_row_fields,
    subscribe_with_refresh,
)
from testerkit.ui.shared.dialogs import create_prompt_container
from testerkit.ui.shared.event_binding import unsubscribe_when_page_closes
from testerkit.ui.shared.layout import create_layout
from testerkit.ui.shared.services import (
    LaunchSite,
    aggregate_run_stats,
    get_launch_runs,
    get_launch_sites,
    get_run_channels,
    get_run_detail,
    get_run_events,
    get_run_input_units,
    get_run_instruments,
    get_run_vectors,
    get_run_warnings,
    get_running_sites,
    get_session_steps,
    input_key,
    list_all_runs,
    warnings_text,
)

logger = logging.getLogger(__name__)

_LIVE_EVENT_TYPES = [
    "run.started",  # another site of the launch
    "run.ended",
    "step.started",
    "step.ended",
    "measurement.recorded",
    "instrument.connected",
    "warning.raised",
]


@ui.page("/live/{launch_id}")
def old_live_address(launch_id: str, site: str = "") -> RedirectResponse:
    """The address the Live Run page had: links and bookmarks lead to the run's page."""
    query = f"?{urlencode({'site': site})}" if site and site != "All sites" else ""
    return RedirectResponse(f"/results/{launch_id}{query}")


@ui.page("/results/{run_id}")
async def result_detail_page(
    run_id: str,
    tab: str = "",
    show: str = "",
    step: str = "",
    site: str = "",
    events: str = "",
):
    """Single result detail page.

    Skeleton-first: chrome appears immediately while data loads off the
    event loop. For in-flight runs three reactive strategies are used:

    * ``@ui.refreshable`` — status chip (CSS class + conditional "Live"
      indicator) and overview stats (conditional counts). Rebuilds the
      widget subtree when called; correct for sections with structural
      changes.
    * ``bind_text_from`` — "Ended" timestamp label.  NiceGUI polls the
      state dict and patches the DOM text node — no widget rebuild.
    * ``table.rows = …; table.update()`` — steps and measurements.
      Vue diffs the new row list against the rendered rows; only changed
      cells are patched.  The ``no-data`` Quasar slot handles the
      empty-state message without a separate visibility toggle.
    """
    create_layout(f"Run {short_run_id(run_id)}")

    with page_layout(gap="gap-3").classes("testerkit-run"):
        loading = ui.column().classes("w-full gap-3")
        with loading:
            ui.card().classes("w-full h-20 animate-pulse bg-sunken rounded")
            ui.card().classes("w-full h-48 animate-pulse bg-sunken rounded")

        drawn_at = datetime.now(UTC)  # before the snapshot read, for the live subscribe below
        try:
            found, building = await run.io_bound(
                look_up, "runs", partial(get_run_detail, run_id), lambda d: d[0] is not None
            )
        except AmbiguousRunIdError as exc:
            loading.delete()
            _render_not_found(str(exc))
            return
        loading.delete()
        run_obj, steps, measurements, is_multi_site = found

        if not run_obj and building is not None:
            render_index_building("runs", building)
            return
        if not run_obj:
            # A launch's address: a site's run is not its id, and there may be no run yet.
            if sites := await run.io_bound(get_launch_sites, run_id):
                params = {"tab": tab, "site": site or _ALL_SITES}
                query = urlencode({k: v for k, v in params.items() if v})
                ui.navigate.to(f"/results/{sites[0].run_id}?{query}")
            elif await run.io_bound(is_launch, run_id):
                render_launching(run_id)
            else:
                _render_not_found("Run not found.")
            return
        run_id = str(run_obj.run_id)

        launch = _sites_of(await run.io_bound(get_launch_runs, run_obj), run_obj)
        names = _run_names(launch)
        chosen = _chosen_runs(launch, names, run_id, site)
        several = len(chosen) > 1
        shown_sites = {r.run_id: names[r.run_id] for r in chosen} if several else {}
        data = await run.io_bound(_load_runs, chosen)

        is_live = any(r.ended_at is None for r in launch)
        session_id = run_obj.session_id
        launch_id = str(session_id) if session_id else ""
        progress = await run.io_bound(_progress, launch) if is_live else {}

        # Per-connection state.  All reactive bindings and closures below
        # read from this dict; there is one instance per page load.
        state: dict[str, Any] = {
            "run": data[0].run,
            "data": data,
            "launch": launch,
            # Plain string for bind_text_from on the "Ended" label.
            "ended_text": _ended_text(data),
            # Steps tab "Show" filter (mirrored in the URL) and the expanded summary rows.
            "show": _normalize_show(show),
            "expanded": frozenset(),
            # The step whose files and captures are shown; "" shows every step's.
            "step": step,
            "saved": _together(data, shown_sites),
            "warnings": len(await run.io_bound(get_run_warnings, [r.run_id for r in chosen])),
            # Events tab "Show" filter: every event, or the warnings only.
            "events_show": "warnings" if events == "warnings" else "all",
            "event_kinds": all_kinds(),  # the kinds switched on
            # While running: where each site is, and the questions waiting, by run id.
            "progress": progress,
            "waiting": pending_by_run(launch_id) if is_live and launch_id else {},
        }
        # Operator questions of the launch open here; a closed one leaves its amber line.
        reopen = create_prompt_container(launch_id) if is_live and launch_id else None

        def chosen_progress() -> list[LaunchSite]:
            return [state["progress"][r.run_id] for r in chosen if r.run_id in state["progress"]]

        def steps_rows() -> list[dict]:
            rows: list[dict] = []
            for d in state["data"]:
                own = _build_step_rows(
                    d.step_records(),
                    parent_ended_at=d.run.ended_at,
                    show=state["show"],
                    expanded=state["expanded"],
                    vector_counts=d.vector_counts,
                )
                name = shown_sites.get(d.run.run_id, "")
                rows += [{**r, "row_key": f"{name}#{r['row_key']}", "site": name} for r in own]
            return sorted(rows, key=lambda r: (r["step_index"], r["step_name"]))

        def all_steps() -> list:
            return [s for d in state["data"] for s in d.steps]

        def meas_rows() -> list[dict]:
            live = step_rows(chosen_progress(), shown_sites, state["waiting"])
            return _site_meas_rows(state["data"], shown_sites, live)

        def show_the_end() -> None:
            """Show the steps in progress when one of them changes, to a reader who is at
            the end of the measurements: on the last page, not scrolled up."""
            table = meas_table
            table.client.run_javascript(_WATCH_THE_END.replace("ID", str(table.id)))
            going = [(r["row_key"], r["step"], r["outcome"]) for r in table.rows if r.get("live")]
            page = int(table.pagination.get("page") or 1)
            per_page = int(table.pagination.get("rowsPerPage") or 0)
            last = max(1, -(-len(table.rows) // per_page)) if per_page else 1
            before, state["last_page"] = state.get("last_page"), last
            if not going or going == state.get("going"):
                return
            state["going"] = going
            if not state.get("at_end", True) or (before is not None and page < before):
                return
            if page != last:
                table.pagination = {**table.pagination, "page": last}
            table.client.run_javascript(
                "setTimeout(() => { for (const box of getElement("
                f"{table.id}).$el.querySelectorAll('.q-table__middle, .q-table__grid-content'))"
                " box.scrollTop = box.scrollHeight; }, 200)"
            )

        def step_columns() -> list[dict]:
            return _with_site(_step_columns(all_steps()), several)

        def go_to_sites(selected: str) -> None:
            """Open the page on these sites, on the same tab and step."""
            params = {
                "tab": str(tabs.value or ""),
                "show": "" if state["show"] == "all" else state["show"],
                "step": state["step"].partition(_AT_SITE)[0],
                "site": selected,
                "events": "" if state["events_show"] == "all" else state["events_show"],
            }
            ui.navigate.to(f"/results/{run_id}?{urlencode({k: v for k, v in params.items() if v})}")

        def push_page_state(active_tab: str) -> None:
            push_url_state(
                f"/results/{run_id}",
                {
                    "tab": active_tab if active_tab != _default_tab(is_live) else "",
                    "show": "" if state["show"] == "all" else state["show"],
                    "step": state["step"],
                    "site": site,
                    "events": "" if state["events_show"] == "all" else state["events_show"],
                },
            )

        def render_saved() -> None:
            # A run with files listed below has files, though none is a step's yet.
            files_kind = _Kind("files", "") if state.get("streamed") else _FILES
            _render_saved(files_slot, state["saved"].files, state["step"], on_step, files_kind)
            _render_saved(captures_slot, state["saved"].captures, state["step"], on_step, _CAPTURES)

        def on_step(selected: str) -> None:
            state["step"] = selected
            render_saved()
            push_page_state(str(tabs.value or ""))

        def show_saved(event: Any) -> None:
            """Open the files (or captures) of the step and conditions a measurement is from."""
            state["step"] = event.args["step"]
            render_saved()
            tab_panels.set_value(event.args["tab"])

        def refresh_steps_table() -> None:
            steps_table.columns = step_columns()
            steps_table.rows = steps_rows()
            _set_no_data(steps_table, state["show"])
            steps_table.update()

        def on_steps_row_click(row: dict) -> None:
            group = row.get("group_key")
            if group is None:
                return
            expanded = set(state["expanded"])
            expanded ^= {group}
            state["expanded"] = frozenset(expanded)
            refresh_steps_table()

        def on_show_change(event: Any) -> None:
            state["show"] = _normalize_show(
                next((k for k, label in _SHOW_LABELS.items() if label == event.value), "all")
            )
            state["expanded"] = frozenset()
            refresh_steps_table()
            push_page_state(str(tabs.value or ""))

        # ── @ui.refreshable (structural changes or CSS class swaps) ──────

        @ui.refreshable
        def render_status_chip() -> None:
            """Outcome chip + animated "Live" dot.

            @ui.refreshable because the chip's Tailwind colour class changes
            on finalisation, and the "Live" row is conditionally present.
            """
            counts = Counter(
                display_status(
                    started_at=d.run.started_at,
                    ended_at=d.run.ended_at,
                    outcome=d.run.outcome or None,
                )
                for d in state["data"]
            )
            if several and not counts["Running"]:
                for status, count in counts.most_common():
                    ui.label(f"{count} {status.upper()}").classes(
                        f"px-2 py-0.5 rounded text-xs font-medium {status_chip_classes(status)}"
                    )
                return
            r: RunSummary = state["run"]
            status = "Running"
            if not several:
                status = display_status(
                    started_at=r.started_at,
                    ended_at=r.ended_at,
                    outcome=r.outcome or None,
                )
            chip_cls = status_chip_classes(status)
            ui.label(status.upper()).classes(f"px-2 py-0.5 rounded text-xs font-medium {chip_cls}")
            if several or r.ended_at is None:
                with ui.row().classes("items-center gap-1"):
                    ui.element("span").classes("w-2 h-2 rounded-full bg-accent animate-pulse")
                    ui.label("Live").classes("text-xs text-accent font-medium")
                sites_now = [] if several else chosen_progress()
                if sites_now and r.ended_at is None:
                    name, count = step_of(sites_now[0])
                    with ui.element("div").classes("text-sm").props('data-testid="result-step"'):
                        ui.label(name).classes("inline font-semibold")
                        if name and count:
                            count = f", {count}"
                        ui.label(count).classes("inline text-muted")

        @ui.refreshable
        def render_progress() -> None:
            """A thin bar on the lower edge of the header card, while a run shown goes on."""
            if any(not s.ended_at for s in chosen_progress()):
                ui.linear_progress(
                    value=reached(chosen_progress()), size="3px", show_value=False
                ).classes("absolute-bottom").props('aria-label="Steps done"')

        @ui.refreshable
        def render_questions() -> None:
            if reopen is None or not state["waiting"]:
                return
            units = {
                r.run_id: ", ".join(
                    filter(None, [names[r.run_id] if len(launch) > 1 else "", r.uut_serial_number])
                )
                for r in state["launch"]
            }
            render_waiting(state["waiting"], units, reopen)

        @ui.refreshable
        def render_mocks() -> None:
            """The mock instruments the run used, each site's by its name; nothing when none."""
            named = []
            for d in state["data"]:
                if mocks := ", ".join(mock_roles(d.instruments)[0]):
                    name = shown_sites.get(d.run.run_id, "")
                    named.append(f"{name}: {mocks}" if name else mocks)
            if not named:
                return
            with ui.column().classes("gap-0").props('data-testid="result-mocks"'):
                ui.label("Mock instruments").classes("text-xs text-muted")
                ui.label("; ".join(named)).classes("font-semibold text-warn")

        @ui.refreshable
        def render_sites() -> None:
            _render_site_filter(
                state["launch"],
                names,
                [r.run_id for r in chosen],
                go_to_sites,
                progress=state["progress"],
                waiting=state["waiting"],
            )

        @ui.refreshable
        def render_overview() -> None:
            """Stats cards.

            @ui.refreshable because counts and pass-rate percentages change
            with every step/measurement event.  tab_panels / steps_tab /
            measurements_tab are captured by closure (late-binding; they
            exist by the time this is first called).
            """
            stats = aggregate_run_stats(
                all_steps(),
                [m for d in state["data"] for m in d.measurements],
                [str(d.run.run_id) for d in state["data"] if d.run.ended_at],
            )
            _render_overview_tab(
                stats["total_steps"],
                stats["steps_by_outcome"],
                stats["total_measurements"],
                stats["passed_measurements"],
                stats["failed_measurements"],
                on_show_steps=lambda: tab_panels.set_value("Steps"),
                on_show_measurements=lambda: tab_panels.set_value("Measurements"),
            )

        @ui.refreshable
        def render_warnings() -> None:
            """The number of warnings, a link to them; nothing when there are none."""
            if not state["warnings"]:
                return
            with ui.row().classes("items-center gap-1 cursor-pointer") as link:
                ui.icon("warning").classes("text-warn")
                ui.label(warnings_text(state["warnings"])).classes(
                    "text-sm font-medium text-warn underline"
                )
            link.props('data-testid="result-warnings"').on("click", show_warnings)

        async def show_warnings() -> None:
            events_select.set_value(_EVENT_LABELS["warnings"])
            tab_panels.set_value("Events")

        # ── Static header card ────────────────────────────────────────────
        # data-testid attributes are stable selectors for the
        # screenshot-regeneration script (scripts/regenerate-ui-
        # screenshots.py). Don't drop them without updating that
        # script's MANIFEST.
        with (
            ui.card()
            .classes("testerkit-run-summary w-full sticky top-0 z-10")
            .props('data-testid="result-header"')
        ):
            with ui.card_section().classes("py-1 px-0.5"):
                with ui.row().classes("items-center justify-between w-full"):
                    with ui.row().classes("items-center gap-3"):
                        ui.label("Test Run Summary").classes("testerkit-title")
                        render_status_chip()
                        render_warnings()
                    ui.button(
                        "Back",
                        icon="arrow_back",
                        on_click=lambda: ui.navigate.to("/results"),
                    ).classes("testerkit-button").props("flat dense")

            with ui.card_section().classes("py-1 px-0.5"):
                if run_obj.run_rehearsal and run_obj.test_phase:
                    ui.label(rehearsal_line(run_obj.test_phase)).classes("text-sm text-warn")
                with ui.row().classes("flex-wrap gap-x-10 gap-y-2 w-full"):
                    info_field("Part Number", run_obj.uut_part_number or "")
                    if not several:  # the site filter names each unit
                        info_field("Serial", data[0].run.uut_serial_number or "")
                    info_field("Station", run_obj.station_label)
                    render_mocks()
                    info_field("Hostname", run_obj.station_hostname or "")
                    info_field("Project", run_obj.project_name or "—")
                    info_field("Started", format_datetime(data[0].run.started_at))
                    # bind_content_from: NiceGUI patches only the HTML content
                    # when state["ended_text"] changes — no widget rebuild.
                    # ui.html (not ui.label) because format_datetime returns
                    # a <span class="testerkit-time"> wrapper for browser-local
                    # time formatting; bind_text_from would escape it as text.
                    with ui.column().classes("gap-0"):
                        ui.label("Ended").classes("text-xs text-muted")
                        ui.html(content=state["ended_text"], sanitize=False).bind_content_from(
                            state, "ended_text"
                        ).classes("font-semibold")
            render_progress()

        # Parallel-gantt gate: session→runs fan-out, not site_index
        # null-ness (site_index is always present now — 0-based,
        # default 0 — so it can no longer distinguish a single-UUT run
        # from a multi-site sibling).
        has_sites = is_multi_site

        if len(launch) > 1:
            render_sites()
        render_questions()

        timeline_tab: Any = None
        with ui.tabs().classes("w-full") as tabs:
            overview_tab = ui.tab("Overview", icon="dashboard")
            steps_tab = ui.tab("Steps", icon="list_alt")
            measurements_tab = ui.tab("Measurements", icon="science")
            configuration_tab = ui.tab("Configuration", icon="tune")
            files_tab = ui.tab("Files", icon="folder")
            channels_tab = ui.tab("Channels", icon="signal_cellular_alt")
            events_tab = ui.tab("Events", icon="notifications")
            output_tab = ui.tab("Output", icon="terminal")
            if has_sites and session_id:
                timeline_tab = ui.tab("Execution Timeline", icon="timeline")
            history_tab = ui.tab("UUT History", icon="history")

        timeline_container: Any = None
        history_container: Any = None

        # Initial tab from URL ?tab= param. By name: the address and the links carry the name.
        shown_tabs = {t._props["name"] for t in tabs.default_slot.children}
        initial_tab = tab if tab in shown_tabs else _default_tab(is_live)

        # tab_panels / steps_tab / measurements_tab are now in scope for the
        # render_overview closure (late-binding).
        with ui.tab_panels(tabs, value=initial_tab).classes("w-full flex-1 min-h-0") as tab_panels:
            with ui.tab_panel(overview_tab).props('data-testid="result-overview"'):
                render_overview()

            with ui.tab_panel(steps_tab).props('data-testid="result-steps"'):
                # table.rows + table.update() path: create the table once,
                # store the ref, update rows on live refresh.  The Quasar
                # no-data slot shows the empty-state message without a
                # separate visibility binding.
                # Filters render above the data they filter.
                with ui.row().classes("items-center gap-2 pb-2"):
                    ui.select(
                        list(_SHOW_LABELS.values()),
                        value=_SHOW_LABELS[state["show"]],
                        label="Show",
                        on_change=on_show_change,
                    ).classes("w-40").props('data-testid="steps-show"')
                steps_table = _create_steps_table(
                    steps_rows(),
                    columns=step_columns(),
                    show=state["show"],
                    on_row_click=on_steps_row_click,
                )

            with ui.tab_panel(measurements_tab).props('data-testid="result-measurements"'):
                meas_table = _create_meas_table(meas_rows(), show_saved, several=several)
                meas_table.on("tk_at_end", lambda e: state.update(at_end=bool(e.args)))

            with ui.tab_panel(configuration_tab).props('data-testid="result-configuration"'):
                configuration_slot = configuration_container()
                render_skeleton(configuration_slot, "h-64")

            with ui.tab_panel(files_tab).props('data-testid="result-files"'):
                files_slot = ui.column().classes("testerkit-holder w-full")
                streams_slot = ui.column().classes("testerkit-holder w-full pt-3")
                pictures_slot = ui.column().classes("testerkit-holder w-full pt-3")

            with ui.tab_panel(channels_tab).props('data-testid="result-channels"'):
                channels_slot = ui.column().classes("testerkit-holder w-full")
                render_skeleton(channels_slot, "h-32")
                captures_slot = ui.column().classes("testerkit-holder w-full pt-3")

            with ui.tab_panel(events_tab).props('data-testid="result-events"'):
                with ui.row().classes("items-center gap-3 pb-2"):
                    events_select = (
                        ui.select(
                            list(_EVENT_LABELS.values()),
                            value=_EVENT_LABELS[state["events_show"]],
                            label="Show",
                            on_change=lambda e: on_events_show_change(e.value),
                        )
                        .classes("w-40")
                        .props('data-testid="events-show"')
                    )
                    render_kind_switches(state["event_kinds"], lambda: show_event_rows())
                events_slot = ui.column().classes("testerkit-holder w-full h-full gap-0")
                render_skeleton(events_slot, "h-64")

            with ui.tab_panel(output_tab).props('data-testid="result-output"'):
                create_output_panel(launch_id, live=is_live)

            if has_sites and timeline_tab is not None and session_id:
                with ui.tab_panel(timeline_tab):
                    timeline_container = ui.column().classes("testerkit-holder w-full")
                    render_skeleton(timeline_container, "h-64")

            with ui.tab_panel(history_tab):
                history_container = ui.column().classes("testerkit-holder w-full")
                render_skeleton(history_container, "h-32")

        render_saved()

        def on_streamed() -> None:
            state["streamed"] = True
            render_saved()

        # The files a run writes with files.stream(), also those never passed to observe():
        # from the event log, so an open one shows before its step ends.
        try:
            with streams_slot:
                _, unsubscribe_streams = create_file_streams_panel(
                    EventStore.get_shared(resolve_data_dir()),
                    session_id=UUID(launch_id) if launch_id else None,
                    run_id=None if launch_id else UUID(run_id),
                    scope=SiteScope(lambda rid: shown_sites.get(rid or "", ""))
                    if several
                    else None,
                    only_runs={r.run_id for r in chosen},
                    on_first=on_streamed,
                )
            unsubscribe_when_page_closes(unsubscribe_streams)
        except (ConfigError, FlightQueryError, OSError, RuntimeError, ValueError) as exc:
            logger.debug("Files being written are not listed: %s", exc)

        # ── Lazy secondary tabs (static; no live refresh needed) ──────────
        timeline_loaded = {"done": False}
        history_loaded = {"done": False}

        async def _load_timeline() -> None:
            if timeline_loaded["done"] or timeline_container is None or not session_id:
                return
            timeline_loaded["done"] = True
            session_steps = await run.io_bound(get_session_steps, session_id)
            _render_timeline_tab(
                timeline_container,
                session_steps,
                current_site_index=None if several else chosen[0].site_index,
            )

        async def _load_history() -> None:
            if history_loaded["done"] or history_container is None:
                return
            history_loaded["done"] = True
            history = await run.io_bound(_load_unit_history, chosen)
            _render_history_tab(history_container, chosen, history)

        # Read when first opened, then again as a live run goes on.
        opened: dict[str, ui.table | None] = {}
        events_shown: list[dict[str, Any]] = []

        async def on_events_show_change(label: str) -> None:
            state["events_show"] = next(k for k, v in _EVENT_LABELS.items() if v == label)
            push_page_state(str(tabs.value or ""))
            if "Events" in opened:  # drawn again: the filtered list may start or end empty
                opened.pop("Events")
                await _load_events()

        async def _load_channels() -> None:
            streams = await run.io_bound(get_run_channels, chosen, multi_site=is_multi_site)
            names = {
                r.site_index: r.site_name
                for r in chosen
                if r.site_index is not None and r.site_name
            }
            rows = sorted((channel_row(s, names) for s in streams), key=lambda r: r["key"])
            if not rows and "Channels" in opened:
                return  # the card that says so is already there
            table = opened.get("Channels")
            if table is not None:
                table.rows = rows
                table.update()
                return
            channels_slot.clear()
            opened["Channels"] = None
            with channels_slot:
                if rows:
                    opened["Channels"] = build_channels_table(rows, session_id=str(session_id))
                else:
                    render_no_data_card(
                        channels_slot,
                        title="This run recorded no channels.",
                        reason=(
                            "Instrument readings, and values a test writes with stream() or "
                            "captures with observe(), appear here."
                        ),
                        icon="signal_cellular_off",
                    )

        def show_event_rows() -> None:
            """The events read, less the kinds switched off."""
            if (table := opened.get("Events")) is not None:
                table.rows = [
                    row
                    for row in event_rows(events_shown, shown_sites)
                    if kind_shown(row["event_type"], state["event_kinds"])
                ]
                table.update()

        async def _load_events() -> None:
            ids = [r.run_id for r in chosen]
            if state["events_show"] == "warnings":
                events_shown[:] = await run.io_bound(get_run_warnings, ids)
                title = "This run has no warnings."
                reason = "Set Show to All to see its other events."
            else:
                events_shown[:] = await run.io_bound(
                    get_run_events, ids, str(session_id), MAX_EVENTS
                )
                title = "This run has no events."
                reason = "Its event log is no longer kept, or it was imported without one."
            if opened.get("Events") is not None:
                show_event_rows()
                return
            opened["Events"] = render_events_table(
                events_slot,
                events_shown,
                sites=shown_sites,
                none_title=title,
                none_reason=reason,
            )
            show_event_rows()

        async def _load_configuration() -> None:
            if state.get("configured"):  # written at run start: it does not change
                return
            opened["Configuration"] = None
            state["configured"] = True
            live = any(r.ended_at is None for r in state["launch"])
            state["configured"] = await load_configuration(
                configuration_slot, chosen, shown_sites, live=live
            )

        async def _load_tab(active: str) -> None:
            if active == "Configuration":
                await _load_configuration()
            elif active == "Channels":
                await _load_channels()
            elif active == "Events":
                await _load_events()
            elif active == "Files" and session_id:
                opened["Files"] = None
                run_ids = {str(r.run_id) for r in chosen}
                shown = await render_prompt_pictures(pictures_slot, str(session_id), run_ids)
                if shown and not state["saved"].files:
                    files_slot.clear()  # "saved no files" would stand above the pictures

        async def _on_tab_change(_: Any) -> None:
            active = str(tabs.value or "")
            # Mirror tab into URL so bookmarks / back-nav land on the same view.
            push_page_state(active)
            if active == "Execution Timeline":
                await _load_timeline()
            elif active == "UUT History":
                await _load_history()
            elif active not in opened:
                await _load_tab(active)

        tabs.on_value_change(_on_tab_change)

        if not is_live:
            ui.timer(0.1, _load_history, once=True)
        if tab in ("Configuration", "Channels", "Events", "Files"):
            ui.timer(0.1, lambda: _load_tab(tab), once=True)
        elif tab == "Execution Timeline":
            ui.timer(0.1, _load_timeline, once=True)
        elif tab == "UUT History" and is_live:
            ui.timer(0.1, _load_history, once=True)

        # ── Live refresh (in-flight runs only) ────────────────────────────
        if is_live:
            unsubscribe_ref: list[Any] = []

            one_at_a_time = asyncio.Lock()

            async def _live_refresh() -> None:
                async with one_at_a_time:
                    await _redraw()

            async def _redraw() -> None:
                now = _sites_of(await run.io_bound(get_launch_runs, run_obj), run_obj)
                if len(now) != len(launch):  # another site's run has started
                    go_to_sites(site)
                    return
                new = await run.io_bound(_load_runs, chosen)
                state.update({"run": new[0].run, "data": new, "launch": now})
                state["progress"] = await run.io_bound(_progress, now)
                state["warnings"] = len(
                    await run.io_bound(get_run_warnings, [r.run_id for r in chosen])
                )
                render_warnings.refresh()
                if len(launch) > 1:
                    render_sites.refresh()

                # @ui.refreshable: structural/CSS sections.
                render_progress.refresh()
                render_status_chip.refresh()
                render_mocks.refresh()
                render_overview.refresh()

                # table.rows + update(): Vue diffs rows — no widget teardown.
                refresh_steps_table()

                saved, before = _together(new, shown_sites), state["saved"]
                state["saved"] = saved
                meas_table.rows = meas_rows()
                meas_table.columns = _meas_columns(meas_table.rows, several)
                meas_table.update()
                show_the_end()
                # Redrawn only for a new file: a card reads its file.
                if (saved.files, saved.captures) != (before.files, before.captures):
                    render_saved()
                if (active := str(tabs.value or "")) in opened:
                    await _load_tab(active)

                # bind_text_from polling picks this up automatically.
                state["ended_text"] = _ended_text(new)
                if all(r.ended_at is not None for r in now) and unsubscribe_ref:
                    unsubscribe_ref[0]()  # stop receiving events
                    question_timer.deactivate()
                    channel_timer.deactivate()
                    end_timer.deactivate()
                    state["waiting"] = {}
                    render_questions.refresh()

            async def _watch_questions() -> None:
                """A question opening or closing is no event of the run: read each second."""
                waiting = pending_by_run(launch_id) if launch_id else {}
                if {k: p.id for k, p in waiting.items()} == {
                    k: p.id for k, p in state["waiting"].items()
                }:
                    return
                state["waiting"] = waiting
                render_questions.refresh()
                if len(launch) > 1:
                    render_sites.refresh()
                meas_table.rows = meas_rows()
                meas_table.columns = _meas_columns(meas_table.rows, several)
                meas_table.update()
                show_the_end()
                if "Files" in opened:  # the new question's picture; no event of the run says it
                    async with one_at_a_time:
                        await _load_tab("Files")

            question_timer = ui.timer(0.5, _watch_questions)

            async def _watch_channels() -> None:
                """Each channel's latest value, once a second while its tab is shown."""
                if str(tabs.value or "") == "Channels" and "Channels" in opened:
                    await _load_channels()

            channel_timer = ui.timer(1.0, _watch_channels)

            async def _watch_end() -> None:
                """A run's end reaches the runs index a moment after its ``run.ended`` event,
                so a run with no end is asked for again each second."""
                shown = state["launch"]
                if all(r.ended_at is not None for r in shown):
                    return
                now = _sites_of(await run.io_bound(get_launch_runs, run_obj), run_obj)
                if {r.run_id for r in now if r.ended_at} != {r.run_id for r in shown if r.ended_at}:
                    await _live_refresh()

            end_timer = ui.timer(1.0, _watch_end)

            try:
                es = EventStore.get_shared(resolve_data_dir())
                unsub = subscribe_with_refresh(
                    es,
                    _LIVE_EVENT_TYPES,
                    _live_refresh,
                    debounce_seconds=0.5,
                    session_id=UUID(str(session_id)) if session_id else None,
                    run_id=None if session_id else UUID(run_id),
                    drawn_at=drawn_at,
                )
                unsubscribe_ref.append(unsub)
            except (ConfigError, FlightQueryError, OSError, RuntimeError) as exc:
                # Events daemon not running / Flight server unreachable —
                # page stays static (no live refresh) but otherwise renders
                # normally. Same narrow scope as channels/list.py:131-144.
                logger.debug("Live updates unavailable: %s", exc)

            ui.timer(0.5, show_the_end, once=True)

            # One immediate refresh catches anything emitted between page
            # load and subscription attachment.
            ui.timer(0, _live_refresh, once=True)

        ui.link("← Back to Results", "/results").classes("text-accent hover:underline")


# ── Table row builders (pure — no NiceGUI calls) ──────────────────────────────


# Tells the server when the reader leaves or reaches the bottom of the table with element id
# ``ID``. It listens on the document: the table is drawn anew each time its tab is opened.
_WATCH_THE_END = """
if (!window.tkEndID) {
    window.tkEndID = true;
    let atEnd = true;
    document.addEventListener('scroll', (event) => {
        const box = event.target;
        if (!box.closest || !box.closest('#cID')) return;
        const now = box.scrollHeight - box.scrollTop - box.clientHeight < 8;
        if (now !== atEnd) {
            atEnd = now;
            getElement(ID).$emit('tk_at_end', now);
        }
    }, true);
}
"""

_SHOW_LABELS = {"all": "All", "ran": "Ran", "not_run": "Didn't run"}
_EVENT_LABELS = {"all": "All", "warnings": "Warnings"}


def _default_tab(live: bool) -> str:
    """The tab the page opens on: the readings while running, the summary afterwards."""
    return "Measurements" if live else "Overview"


def _progress(launch: list[RunSummary]) -> dict[str, LaunchSite]:
    """Where each run of *launch* that has not ended is, by run id."""
    going = [r.run_id for r in launch if r.ended_at is None]
    return {s.run_id: s for s in get_running_sites(going)}


def _normalize_show(value: str) -> str:
    """The ``?show=`` URL value, or ``all`` for a missing or unknown one."""
    return value if value in _SHOW_LABELS else "all"


def _no_steps_message(show: str) -> str:
    """The empty state of the steps table: the cause and the next step."""
    if show == "all":
        return "No steps recorded yet."
    return (
        f"No steps match Show: {_SHOW_LABELS[show]}. Set Show to All to see every step and vector."
    )


def _did_not_run(step: Any) -> bool:
    """A record that never started (a not-started or skipped placeholder)."""
    return step.started_at is None


def _unrun_summary(points: list) -> str:
    """``997 vectors not started: vin 3.3…12.0`` for a group of unrun vector rows of one
    outcome."""
    names = sorted({name for p in points for name in (p.inputs or {})})
    parts = []
    for name in names:
        values = [p.inputs[name] for p in points if name in (p.inputs or {})]
        numeric = [v for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)]
        if numeric and len(numeric) == len(values):
            parts.append(f"{name} {format_number(min(numeric))}…{format_number(max(numeric))}")
        else:
            texts = {format_number(v) if isinstance(v, list | dict) else str(v) for v in values}
            parts.append(f"{name} {', '.join(sorted(texts))}")
    suffix = f": {'; '.join(parts)}" if parts else ""
    what = "skipped" if points[0].outcome == "skipped" else "not started"
    return f"{len(points)} vectors {what}{suffix}"


def _collapse_unrun(steps: list, expanded: frozenset[str]) -> list[Any]:
    """Steps with each run of consecutive unrun vector rows of one step as a group entry.

    A group is ``(group_key, points)``; a lone unrun vector row stays a plain row. An
    expanded group is followed by its points.
    """
    out: list[Any] = []
    i = 0
    while i < len(steps):
        s = steps[i]
        if s.vector_index is None or not _did_not_run(s):
            out.append(s)
            i += 1
            continue
        j = i
        while (
            j < len(steps)
            and steps[j].vector_index is not None
            and _did_not_run(steps[j])
            and steps[j].step_path == s.step_path
            and steps[j].step_target == s.step_target
            and steps[j].outcome == s.outcome  # skipped ones show apart from those not started
        ):
            j += 1
        points = steps[i:j]
        if len(points) == 1:
            out.append(s)
        else:
            key = f"{s.step_path}#{s.vector_index}#{s.step_target or ''}"
            out.append((key, points))
            if key in expanded:
                out.extend(points)
        i = j
    return out


def _build_step_rows(
    steps: list,
    *,
    parent_ended_at: Any = None,
    show: str = "all",
    expanded: frozenset[str] = frozenset(),
    vector_counts: Mapping[tuple, int] = MappingProxyType({}),
) -> list[dict]:
    names = step_names(steps)

    def name_of(s: Any) -> str:
        return names[s.step_path or s.step_name or "", s.step_target]

    if show == "ran":
        steps = [s for s in steps if not _did_not_run(s)]
    elif show == "not_run":
        steps = [s for s in steps if _did_not_run(s)]
    rows: list[dict] = []
    for ordinal, s in enumerate(_collapse_unrun(steps, expanded)):
        if isinstance(s, tuple):
            key, points = s
            first = points[0]
            display = name_of(first)
            rows.append(
                {
                    "row_key": f"group:{key}",
                    "group_key": key,
                    "step_index": first.step_index if first.step_index is not None else ordinal,
                    "step_name": (
                        f"{display}, vectors {points[0].vector_index}–{points[-1].vector_index}"
                    ),
                    "step_section": first.step_section or "",
                    "vector_index": "",
                    **status_row_fields(
                        started_at=None,
                        ended_at=None,
                        outcome=first.outcome,
                        parent_ended_at=parent_ended_at,
                        column="outcome",
                    ),
                    "duration_seconds": "—",
                    "measurement_count": 0,
                    "message": _unrun_summary(points),
                    "inputs": "",
                    "outputs": "",
                }
            )
            continue
        vectors = vector_counts.get(_step_of_vector(s)) if s.vector_index is None else None
        rows.append(_step_row(s, name_of(s), ordinal, parent_ended_at, vectors))
    return rows


def _shown_message(s: Any) -> str:
    message = getattr(s, "message", None) or ""
    not_started = s.started_at is None and not s.outcome
    return shown_reason(message, "not_started") if not_started else message


def _step_row(
    s: Any, display: str, ordinal: int, parent_ended_at: Any, vectors: int | None = None
) -> dict:
    """One steps-table row for a step or vector record. ``display`` is its step_path
    (sequence-qualified, e.g. ``TestPowerSequence/test_efficiency``; the step_name where there
    is no path), with the file where two files share it."""
    if s.step_index is None:
        # Surfaced as a warning so broken data is visible — historically
        # this fallback masked an indexing bug silently.
        logger.warning(
            "Step row missing step_index (step_path=%r); using ordinal %d",
            display,
            ordinal,
        )
        step_idx = ordinal
    else:
        step_idx = s.step_index
    return {
        # Stable per-row key (fix for class-level sweeps where multiple
        # rows share the same step_index): combine step_path with
        # vector_index so duplicates don't collapse.
        "row_key": f"{display}#{s.vector_index or 0}#{ordinal}",
        # # column = sequence-relative position (same for all sweep
        # variants of a function); a vector's number after the name distinguishes them.
        "step_index": step_idx,
        "step_name": display if s.vector_index is None else f"{display}, vector {s.vector_index}",
        "step_section": s.step_section or "",
        "vector_index": (vectors or "") if s.vector_index is None else "",
        **status_row_fields(
            started_at=s.started_at,
            ended_at=s.ended_at,
            outcome=s.outcome,
            parent_ended_at=parent_ended_at,
            column="outcome",
        ),
        "duration_seconds": f"{s.duration_seconds:.3f}" if s.duration_seconds is not None else "—",
        "measurement_count": s.measurement_count if s.measurement_count is not None else 0,
        "message": _shown_message(s),
        # Per-vector inputs / outputs — surfaced as compact "k=v"
        # strings so the table cell stays one line. Empty dict
        # renders as empty string.
        "inputs": format_values(getattr(s, "inputs", None)),
        "outputs": format_values(getattr(s, "outputs", None)),
    }


# Between a step's name and its site, where a link means one site's files: "test_load @ left".
_AT_SITE = " @ "


class _Saved(NamedTuple):
    """What the run's steps saved, by the name the page gives each step execution."""

    files: SavedGroups
    captures: SavedGroups
    labels: dict[SavedBy, str]
    names: dict[tuple[str, str | None], str] = {}


def _saved(steps: list, vectors: list) -> _Saved:
    rows = [*steps, *vectors]
    return _Saved(files_by_step(rows), captures_by_step(rows), step_labels(rows), step_names(rows))


class _RunData(NamedTuple):
    """One of the runs on the page: its summary, step rows, measurements, saved files and the
    vectors that did not start."""

    run: RunSummary
    steps: list
    measurements: list
    saved: _Saved
    unrun: list | tuple = ()
    instruments: list | tuple = ()
    vector_counts: Mapping[tuple, int] = MappingProxyType({})
    input_units: Mapping[tuple[str, str], str] = MappingProxyType({})

    def step_records(self) -> list:
        """The steps, each followed by its vectors that did not start."""
        return [r for s in self.steps for r in (s, *not_started_vectors(s, self.steps, self.unrun))]


def _load_runs(runs: list[RunSummary]) -> list[_RunData]:
    loaded = []
    for r in runs:
        summary, steps, measurements, _ = get_run_detail(r.run_id)
        vectors = get_run_vectors(r.run_id)
        saved = _saved(steps, vectors)
        unrun = [v for v in vectors if _did_not_run(v)]
        instruments = get_run_instruments(r.run_id)
        loaded.append(
            _RunData(
                summary or r,
                steps,
                measurements,
                saved,
                unrun,
                instruments,
                Counter(_step_of_vector(v) for v in vectors),
                get_run_input_units(r.run_id),
            )
        )
    return loaded


def _step_of_vector(row: Any) -> tuple:
    """What a step's row and the rows of its vectors have in common."""
    return (row.step_path, row.step_target, row.step_retry, row.vector_outer_index)


def _sites_of(launch: list[RunSummary], own: RunSummary) -> list[RunSummary]:
    """The launch's runs when each is another site's; else the page's own run (parallel
    workers share one unit and one site, so they are not sites to choose from)."""
    sites = {site_label(r.site_name, r.site_index) for r in launch}
    return launch if len(sites) == len(launch) else [own]


def _run_names(launch: list[RunSummary]) -> dict[str, str]:
    """Each run's site, by its run id."""
    return {r.run_id: site_label(r.site_name, r.site_index) for r in launch}


def _chosen_runs(
    launch: list[RunSummary], names: dict[str, str], run_id: str, site: str
) -> list[RunSummary]:
    """The runs ``?site=`` names (site names joined by commas, or ``all``); else the page's
    own."""
    wanted = set(site.split(","))
    if found := [r for r in launch if names[r.run_id] in wanted]:
        return found
    if site == _ALL_SITES:
        return launch
    return [r for r in launch if r.run_id == run_id]


_ALL_SITES = "all"


def _ended_text(data: list[_RunData]) -> str:
    """When the last of the runs ended; a dash while one is still going."""
    ends = [d.run.ended_at for d in data]
    return "—" if None in ends else format_datetime(max(e for e in ends if e))


def _together(data: list[_RunData], sites: dict[str, str]) -> _Saved:
    """What the runs saved, one group per step: the same step's files side by side, each
    named with its site when several are shown."""
    files: SavedGroups = {}
    captures: SavedGroups = {}
    for d in data:
        site = sites.get(d.run.run_id, "")
        for into, own in ((files, d.saved.files), (captures, d.saved.captures)):
            for label, found in own.items():
                into.setdefault(label, []).extend(f._replace(site=site) for f in found)
    return _Saved(files, captures, {})


def _site_meas_rows(
    data: list[_RunData], sites: dict[str, str], live: list[dict] | None = None
) -> list[dict]:
    """The measurements of every run shown, the same step's together; after them all the
    *live* rows of the steps in progress."""
    rows = []
    for d in data:
        site = sites.get(d.run.run_id, "")
        built = _build_meas_rows(
            d.measurements, d.saved, mock_roles(d.instruments)[1], d.input_units
        )
        for m, row in zip(d.measurements, built, strict=True):
            order = (m.get("step_index") or 0, row["saved_by"], row["name"])
            rows.append(
                (
                    order,
                    {
                        **row,
                        "row_key": f"{site}#{row['row_key']}",
                        "site": site,
                        "opens": f"{row['saved_by']}{_AT_SITE}{site}" if site else row["saved_by"],
                    },
                )
            )
    if sites:
        rows.sort(key=lambda found: found[0])
    shown = _with_headings(_with_inputs([row for _, row in rows]))
    return shown + [
        {**row, "under": False, "heading": "", "inputs": "", "all_inputs": "", "places": None}
        for row in live or []
    ]


def _with_inputs(rows: list[dict]) -> list[dict]:
    """The rows, with ``inputs``: the retry and the inputs that differ between the readings of
    the same step; and ``all_inputs``: the retry and every input."""
    seen: dict[str, list[dict[str, tuple[Any, str | None]]]] = {}
    for row in rows:
        seen.setdefault(row["step"], []).append(row["values"])
    differing: set[tuple[str, str]] = set()
    digits: dict[tuple[str, str], int] = {}
    for step, found in seen.items():
        for name in {n for own in found for n in own}:
            # Compared as saved, not as shown: rounding can make two values look alike.
            values = {_comparable(own.get(name)) for own in found}
            if len(values) > 1:
                differing.add((step, name))
            digits[step, name] = _digits_apart([v[0] for v in values if v is not None])
    for row in rows:
        retry = [row["retry"]] if row["retry"] else []
        step, values = row["step"], row.pop("values")
        words = {
            name: " ".join(filter(None, (format_number(value, precision=digits[step, name]), unit)))
            for name, (value, unit) in values.items()
        }
        every = [f"{name}={words[name]}" for name in sorted(words)]
        shown = [f"{name}={words[name]}" for name in sorted(words) if (step, name) in differing]
        row["all_inputs"] = ", ".join(retry + every)
        row["inputs"] = ", ".join(retry + shown)
    return rows


def _comparable(found: tuple[Any, str | None] | None) -> tuple[Any, str | None] | None:
    """One input's value and unit, able to go in a set."""
    if found is None or not isinstance(found[0], list | dict):
        return found
    return nested_text(found[0]), found[1]


def _digits_apart(values: list[Any]) -> int:
    """The significant figures, 6 or more, that show different numbers differently."""
    numbers = {v for v in values if isinstance(v, float)}
    for digits in range(6, 17):
        if len({format_number(v, precision=digits) for v in numbers}) == len(numbers):
            return digits
    return 17


def _meas_columns(rows: list[dict], several: bool) -> list[dict]:
    """The measurements table's columns: Inputs only when a reading has one."""
    columns = _with_site(_MEAS_COLUMNS, several)
    if not any("=" in row["all_inputs"] for row in rows):
        return columns
    at = next(i for i, c in enumerate(columns) if c["name"] == "name") + 1
    return [*columns[:at], _INPUTS_COLUMN, *columns[at:]]


def _with_headings(rows: list[dict]) -> list[dict]:
    """The rows, with ``heading`` on the first of a step whose measurements' names don't say
    where they are from: it has several, or another step has one of the same name."""
    names: dict[str, set[str]] = {}
    steps: dict[str, set[str]] = {}
    for row in rows:
        names.setdefault(row["step"], set()).add(row["name"])
        steps.setdefault(row["name"], set()).add(row["step"])
    before = None
    for row in rows:
        step, own = row["step"], names[row["step"]]
        unclear = own != {row["step_name"]} and (len(own) > 1 or len(steps[row["name"]]) > 1)
        row["under"] = unclear
        row["heading"] = step if unclear and step != before else ""
        before = step
    return rows


_SITE_COLUMN = {"name": "site", "label": "Site", "field": "site", "align": "left"}


def _with_site(columns: list[dict], several: bool) -> list[dict]:
    return [_SITE_COLUMN, *columns] if several else columns


def _render_site_filter(
    launch: list[RunSummary],
    names: dict[str, str],
    chosen: list[str],
    on_choose: Callable[[str], None],
    *,
    progress: Mapping[str, LaunchSite] | None = None,
    waiting: Mapping[str | None, Any] | None = None,
) -> None:
    """The launch's sites with each unit and its outcome. A click adds or removes one; All
    shows every one. The tabs below show what is chosen."""
    everything = [names[r.run_id] for r in launch]
    picked = [names[i] for i in chosen]
    on = "border-accent bg-accent-soft"
    box = "items-center gap-2 px-2 py-1 rounded border cursor-pointer text-sm no-wrap"

    def choose(name: str, _event: Any) -> None:
        left = [n for n in everything if (n in picked) != (n == name)] or [name]
        on_choose(_ALL_SITES if left == everything else ",".join(left))

    with ui.row().classes("gap-2 w-full items-center").props('data-testid="site-filter"'):
        ui.label("Sites").classes("text-xs text-muted")
        with ui.row().classes(f"{box} {on if len(picked) == len(everything) else ''}") as every:
            ui.label("All")
        every.on("click", lambda: on_choose(_ALL_SITES))
        for r in launch:
            name = names[r.run_id]
            status = display_status(
                started_at=r.started_at, ended_at=r.ended_at, outcome=r.outcome or None
            )
            asks = r.ended_at is None and r.run_id in (waiting or {})
            look = status_chip_classes(status)
            if asks:
                status, look = "Waiting", "bg-warn-soft text-warn"
            marked = "border-warn bg-warn-soft" if asks else on if name in picked else ""
            with ui.row().classes(f"{box} {marked}") as chip:
                ui.icon("check_box" if name in picked else "check_box_outline_blank", size="xs")
                ui.label(name).classes("font-medium")
                if (serial := r.uut_serial_number or "") and serial != name:
                    ui.label(serial).classes("text-muted")
                ui.label(status.upper()).classes(f"px-1 rounded text-xs {look}")
                if r.ended_at is None and (site := (progress or {}).get(r.run_id)):
                    step, count = step_of(site)
                    # With more than two sites the count would wrap the row of sites.
                    if len(launch) <= 2 and count:
                        step = f"{step}, {count.removeprefix('step ')}"
                    ui.label(step).classes("text-muted gt-xs")
            chip.on("click", partial(choose, name))


def _build_meas_rows(
    measurements: list,
    saved: _Saved,
    mocks: frozenset[str] = frozenset(),
    units: Mapping[tuple, str] = MappingProxyType({}),
) -> list[dict]:
    def beside(m: dict) -> dict:
        label = saved.labels.get(SavedBy.of(m), "")
        step = m.get("step_path") or m.get("step_name") or ""
        step = saved.names.get((step, m.get("step_target")), step)
        value = m.get("measurement_value")
        return {
            "saved_by": label,
            "step": step,
            "retry": retry_words(m.get("step_retry"), m.get("vector_retry")),
            "values": {
                name: (v, units.get(input_key(m, name)))
                for name, v in (m.get("inputs") or {}).items()
            },
            "places": reading_places(m.get("limit_low"), m.get("limit_high"), value)
            if isinstance(value, int | float) and not isinstance(value, bool)
            else None,
            "files": len(saved.files.get(label, ())),
            "captures": len(saved.captures.get(label, ())),
        }

    return [
        {
            "row_key": str(i),
            **beside(m),
            "step_name": m.get("step_name", ""),
            "name": m.get("measurement_name", ""),
            "mock": mock_note(m.get("instrument_role"), mocks),
            "value": _format_measurement_value(m),
            "limits": (
                f"{format_number(m.get('limit_low'))} – {format_number(m.get('limit_high'))}"
                if m.get("limit_low") is not None or m.get("limit_high") is not None
                else "—"
            ),
            "outcome": m.get("measurement_outcome", ""),
            "outcome_color": outcome_number_class(m.get("measurement_outcome") or ""),
        }
        for i, m in enumerate(measurements)
    ]


def _format_measurement_value(m: dict) -> str:
    """Prefer fixed-schema fields; fall back to legacy dynamic-attr expansion."""
    val = m.get("measurement_value") if m.get("measurement_value") is not None else m.get("value")
    unit = m.get("measurement_unit") or m.get("unit") or ""
    if val is None:
        return "—"
    formatted = format_number(val)
    return f"{formatted} {unit}".strip() if unit else formatted


# ── Table factory functions (create once; updated via table.rows + update()) ──


# Quasar's classes for what a narrow window leaves out: below 1024 px, and below 600 px (a phone).
_WIDE = {"classes": "gt-sm", "headerClasses": "gt-sm"}
_NOT_PHONE = {"classes": "gt-xs", "headerClasses": "gt-xs"}

_STEP_COLUMNS = [
    # # = sequence position within the parent (TestPowerSequence/test_efficiency
    # is index 1 within TestPowerSequence regardless of how many sweep variants
    # ran before it).
    {"name": "step_index", "label": "#", "field": "step_index", "align": "right", **_NOT_PHONE},
    # Step = sequence-qualified path (TestPowerSequence/test_efficiency).
    {
        "name": "step_name",
        "label": "Step",
        "field": "step_name",
        "align": "left",
        "classes": "testerkit-name",
    },
    # Vectors = how many vectors a step has (nothing without any). A row of one vector
    # names it under Step.
    {
        "name": "vector_index",
        "label": "Vectors",
        "field": "vector_index",
        "align": "right",
        **_WIDE,
    },
    {"name": "outcome", "label": "Outcome", "field": "outcome", "align": "center"},
    # Message = the stated reason the record ended as it did (skip reason, error
    # text, why a record never started).
    {"name": "message", "label": "Message", "field": "message", "align": "left", **_NOT_PHONE},
    {
        "name": "duration_seconds",
        "label": "Duration (s)",
        "field": "duration_seconds",
        "align": "right",
    },
    {
        "name": "measurement_count",
        "label": "Measurements",
        "field": "measurement_count",
        "align": "right",
        **_WIDE,
    },
    # Inputs = commanded sweep params for this (step, vector) — populated
    # by StepsQuery from the recorded inputs; empty for non-swept rows.
    {"name": "inputs", "label": "Inputs", "field": "inputs", "align": "left", **_WIDE},
    # Outputs = the vector's recorded outputs.
    {"name": "outputs", "label": "Outputs", "field": "outputs", "align": "left", **_WIDE},
]

# Section = which list of its sequence the step sat in (setup, main or cleanup). Shown only when
# the run has setup or cleanup steps; a run of the main list alone has nothing to tell apart.
_SECTION_COLUMN = {
    "name": "step_section",
    "label": "Section",
    "field": "step_section",
    "align": "left",
}


def _step_columns(steps: list) -> list[dict]:
    """The steps table's columns: ``_STEP_COLUMNS``, with Section after Step when the run has a
    setup or cleanup step."""
    if not any(getattr(s, "step_section", None) in ("setup", "cleanup") for s in steps):
        return _STEP_COLUMNS
    at = next(i for i, c in enumerate(_STEP_COLUMNS) if c["name"] == "step_name") + 1
    return [*_STEP_COLUMNS[:at], _SECTION_COLUMN, *_STEP_COLUMNS[at:]]


_INPUTS_COLUMN = {"name": "inputs", "label": "Inputs", "field": "inputs", "align": "left"}

_MEAS_COLUMNS = [
    {"name": "step", "label": "Step", "field": "step_name", "align": "left"},
    {"name": "name", "label": "Measurement", "field": "name", "align": "left"},
    {"name": "value", "label": "Value", "field": "value", "align": "right"},
    {"name": "limits", "label": "Limits", "field": "limits", "align": "center"},
    {"name": "outcome", "label": "Outcome", "field": "outcome", "align": "center"},
    # What the same step saved under the same conditions; a click opens it.
    {"name": "saved", "label": "Saved", "field": "saved_by", "align": "left"},
]

# A measurement on a phone: one line, and its limits, step and links on a second when tapped.
_MEAS_LINE = """<div class="col-12 testerkit-reading"
    :class="{'testerkit-reading-bad': ['failed', 'errored'].includes(props.row.outcome)}">
  <div v-if="props.row.heading || (props.row.under && props.pageIndex === 0)"
      class="testerkit-reading-step">{{ props.row.step }}</div>
  <div class="testerkit-reading-line" :class="{'testerkit-reading-under': props.row.under}"
      role="button" tabindex="0" :aria-expanded="props.expand ? 'true' : 'false'"
      @click="props.expand = !props.expand" @keydown.enter="props.expand = !props.expand"
      @keydown.space.prevent="props.expand = !props.expand">
    <q-icon role="img" :aria-label="props.row.outcome" :class="props.row.outcome_color"
      :name="{passed: 'check', done: 'circle', failed: 'close', errored: 'priority_high'
        }[props.row.outcome] || 'radio_button_unchecked'" />
    <span class="testerkit-reading-what">
      <span>{{ props.row.live ? props.row.step_name : props.row.name }} {{ props.row.mock }}</span>
      <i v-if="props.row.site || props.row.inputs">{{
        [props.row.site, props.row.inputs].filter(Boolean).join(' ') }}</i></span>
    <span class="testerkit-reading-band"><template v-if="props.row.places">
      <s :style="{left: props.row.places[0] + '%',
        width: (props.row.places[1] - props.row.places[0]) + '%'}"></s>
      <b :style="{left: props.row.places[2] + '%'}"></b></template></span>
    <span class="testerkit-reading-value">
      {{ props.row.live ? props.row.outcome : props.row.value }}</span>
  </div>
  <div v-if="props.expand" class="testerkit-reading-more">
    <span>{{ props.row.outcome }}</span>
    <span v-if="props.row.limits !== '—'">Limits {{ props.row.limits }}</span>
    <span>Step {{ props.row.step }}</span>
    <span v-if="props.row.all_inputs">{{ props.row.all_inputs }}</span>
    [links]
  </div>
</div>"""

# Cells of the measurements table: the step in progress is grey, "failed" is red.
_MUTED_CELL = (
    '<q-td :props="props" :class="{\'text-muted\': props.row.live}">{{ props.value }}</q-td>'
)
_OUTCOME_CELL = (
    '<q-td :props="props"><span :class="props.row.live ? props.row.outcome_color '
    ": props.row.outcome === 'failed' ? 'text-fail font-bold' : ''\">"
    "{{ props.value }}</span></q-td>"
)

_SAVED_LINKS = """<q-btn v-if="props.row.files" flat dense no-caps size="sm"
    color="primary" icon="folder"
    :label="props.row.files + (props.row.files === 1 ? ' file' : ' files')"
    @click.stop="$parent.$emit('saved', {tab: 'Files', step: props.row.opens})" />
  <q-btn v-if="props.row.captures" flat dense no-caps size="sm" color="primary" icon="show_chart"
    :label="props.row.captures + (props.row.captures === 1 ? ' capture' : ' captures')"
    @click.stop="$parent.$emit('saved', {tab: 'Channels', step: props.row.opens})" />"""


def _set_no_data(table: ui.table, show: str) -> None:
    """Put the empty-state text for the current Show value in the table's no-data slot."""
    table.add_slot(
        "no-data",
        f'<div class="text-muted italic p-4 text-sm">{_no_steps_message(show)}</div>',
    )


def _create_steps_table(
    rows: list[dict],
    *,
    columns: list[dict] = _STEP_COLUMNS,
    show: str = "all",
    on_row_click: Any = None,
) -> ui.table:
    """Create the steps table widget from built rows.  Returns the table so callers can
    update ``table.rows`` directly without rebuilding the widget tree."""
    with ui.card().classes("w-full h-full flex flex-col"):
        with ui.card_section().classes("py-2 gt-sm"):
            ui.label(
                "Steps in execution order — including skipped, not started, and setup-only steps."
            ).classes("text-sm text-muted")
        # row_key = step_path + vector_index + ordinal so sweep variants
        # sharing the same step_index don't collapse to one row.
        table = data_table(columns=columns, rows=rows, row_key="row_key", on_row_click=on_row_click)
    _set_no_data(table, show)
    attach_status_chip(table, column="outcome", unseen="Not started")
    return table


def _create_meas_table(
    rows: list[dict], on_saved: Callable[[Any], None], *, several: bool = False
) -> ui.table:
    """Create the measurements table widget.  Returns the table so callers
    can update ``table.rows`` directly without rebuilding the widget tree."""
    with ui.card().classes("w-full h-full flex flex-col"):
        table = data_table(columns=_meas_columns(rows, several), rows=rows, row_key="row_key")
    table.add_slot(
        "body-cell-inputs",
        '<q-td :props="props" :title="props.row.all_inputs" class="ellipsis" '
        'style="max-width: 220px">{{ props.value }}</q-td>',
    )
    table.add_slot("body-cell-saved", f'<q-td :props="props">{_SAVED_LINKS}</q-td>')
    table.add_slot(
        "body-cell-name",
        '<q-td :props="props">{{ props.row.name }} '
        '<span class="text-warn">{{ props.row.mock }}</span></q-td>',
    )
    table.add_slot("body-cell-step", _MUTED_CELL)
    if several:
        table.add_slot("body-cell-site", _MUTED_CELL)
    table.add_slot("body-cell-outcome", _OUTCOME_CELL)
    table.add_slot("item", _MEAS_LINE.replace("[links]", _SAVED_LINKS))
    table.props(':grid="Quasar.Screen.lt.sm"')
    table.on("saved", on_saved)
    table.add_slot(
        "no-data",
        '<div class="text-muted italic p-4 text-sm">No measurements recorded yet.</div>',
    )
    return table


class _Kind(NamedTuple):
    """The words of a grid: what it holds, and why a run may have none ("" shows nothing)."""

    noun: str
    none: str


_FILES = _Kind(
    "files",
    "A picture, log, data file or x/y capture that a test saves with observe() appears here "
    "when its step ends. Waveforms are under Channels.",
)
_CAPTURES = _Kind("captures", "")


def _render_saved(
    slot: ui.column,
    groups: SavedGroups,
    step: str,
    on_step: Callable[[str], None],
    kind: _Kind,
) -> None:
    """A grid of what the run's steps saved, under the step that saved it, with a filter to
    one step; or why there is nothing."""
    slot.clear()
    with slot:
        if not groups:
            if kind.none:
                render_no_data_card(
                    slot, title=f"This run saved no {kind.noun}.", reason=kind.none, icon="folder"
                )
            return
        with ui.card().classes("w-full"), ui.card_section().classes("flex flex-col gap-3"):
            ui.select(
                {"": "All steps", **{name: name for name in [*groups, step] if name}},
                value=step,
                label=f"{kind.noun.capitalize()} from",
                with_input=True,
                on_change=lambda e: on_step(e.value or ""),
            ).props(f'data-testid="{kind.noun}-step"').classes("w-96")
            label, _, only = step.partition(_AT_SITE)
            found = [f for f in groups.get(label, []) if not only or f.site == only]
            shown = {step: found} if step else groups
            if step and not shown[step]:
                ui.label(f"This step saved no {kind.noun}.").classes("text-sm text-muted")
                return
            render_artifact_grid(shown)


# ── Overview tab ──────────────────────────────────────────────────────────────

# The step counts beside "Steps": by outcome, with its label.
_STEP_COUNTS = (
    ("passed", "Passed"),
    ("failed", "Failed"),
    ("errored", "Errored"),
    ("not_started", "Not Started"),
    ("skipped", "Skipped"),
    ("done", "Done"),
    ("running", "Running"),
    ("terminated", "Terminated"),
    ("aborted", "Aborted"),
)
# Shown also when zero.
_ALWAYS_COUNTED = frozenset({"passed", "failed", "errored", "not_started"})


def _render_overview_tab(
    total_steps: int,
    steps_by_outcome: Mapping[str, int],
    total_meas: int,
    passed_meas: int,
    failed_meas: int,
    *,
    on_show_steps: Any,
    on_show_measurements: Any,
) -> None:
    clickable = "cursor-pointer hover:shadow-md transition-shadow"
    with ui.row().classes("w-full gap-4 items-stretch"):
        with (
            ui.card().classes(f"flex-1 min-w-72 {clickable}").on("click", lambda _: on_show_steps())
        ):
            with ui.card_section():
                with ui.row().classes("items-center justify-between"):
                    ui.label("Test Statistics").classes("font-semibold")
                    ui.icon("arrow_forward").classes("text-muted text-sm")
            with ui.card_section():
                with ui.row().classes("flex-wrap gap-x-8 gap-y-2"):
                    stat_card(str(total_steps), "Steps", "text-text")
                    for outcome, label in _STEP_COUNTS:
                        count = steps_by_outcome.get(outcome, 0)
                        if count or outcome in _ALWAYS_COUNTED:
                            stat_card(str(count), label, outcome_number_class(outcome))
                    # Only a passed or failed step has a verdict.
                    passed = steps_by_outcome.get("passed", 0)
                    if judged := passed + steps_by_outcome.get("failed", 0):
                        stat_card(format_percent(passed, judged), "Pass Rate")

        with (
            ui.card()
            .classes(f"flex-1 min-w-72 {clickable}")
            .on("click", lambda _: on_show_measurements())
        ):
            with ui.card_section():
                with ui.row().classes("items-center justify-between"):
                    ui.label("Measurement Statistics").classes("font-semibold")
                    ui.icon("arrow_forward").classes("text-muted text-sm")
            with ui.card_section():
                with ui.row().classes("gap-8"):
                    stat_card(str(total_meas), "Measurements", "text-text")
                    stat_card(str(passed_meas), "Passed", "text-pass")
                    stat_card(str(failed_meas), "Failed", "text-fail")
                    if total_meas > 0:
                        stat_card(format_percent(passed_meas, total_meas), "Pass Rate")


# ── Secondary tabs ────────────────────────────────────────────────────────────


# The most runs the UUT History tab lists for one unit.
_HISTORY_LIMIT = 100


class _UnitHistory(NamedTuple):
    """The other runs of the units on the page, and the serials of units that have more."""

    runs: list[RunSummary]
    more: list[str]


def _load_unit_history(shown: list[RunSummary], limit: int = _HISTORY_LIMIT) -> _UnitHistory:
    """The newest *limit* other runs of each unit on the page: the same serial number and the
    same part number, or none as the run has none. A run with no serial is not known to be any
    unit."""
    on_page = {r.run_id for r in shown}
    found = _UnitHistory([], [])
    for serial, part in dict.fromkeys(
        (r.uut_serial_number, r.uut_part_number) for r in shown if r.uut_serial_number
    ):
        # The runs on the page are among them, and one more tells that there are more.
        rows = list_all_runs(
            limit + len(on_page) + 1, serial=serial, part=part or None, without_part=not part
        )
        others = [r for r in rows if r.run_id not in on_page]
        found.runs.extend(others[:limit])
        if len(others) > limit:
            found.more.append(serial)
    return found


def _render_history_tab(container: Any, shown: list[RunSummary], history: _UnitHistory) -> None:
    """The other runs of the units on the page."""
    container.clear()
    uut_runs = history.runs
    # Runs with no serial are not known to be the same unit.
    serials = list(dict.fromkeys(s for r in shown if (s := r.uut_serial_number)))
    units = ", ".join(serials)

    with container:
        if not uut_runs:
            nothing = (
                f"No other runs found for UUT: {units}"
                if serials
                else "This run has no serial, so no other run is known to be the same unit."
            )
            ui.label(nothing).classes("text-muted italic")
            return
        ui.label(f"Other runs for UUT: {units}").classes("text-sm text-muted mb-2")
        for serial in history.more:
            more = f"Only the newest {_HISTORY_LIMIT} other runs of {serial} are shown."
            ui.label(more).classes("text-sm text-warn mb-2")
        columns = [
            {"name": "started", "label": "Started", "field": "started", "align": "left"},
            {"name": "outcome", "label": "Outcome", "field": "outcome", "align": "center"},
            {
                "name": "phase",
                "label": "Phase",
                "field": "phase",
                "align": "left",
                "style": "white-space: normal; min-width: 7rem",  # a rehearsal wraps on a phone
            },
            {"name": "project", "label": "Project", "field": "project", "align": "left"},
        ]
        if len(shown) > 1:
            columns.insert(
                0, {"name": "serial", "label": "Serial", "field": "serial", "align": "left"}
            )
        rows = [
            {
                "full_run_id": r.run_id or "",
                "serial": r.uut_serial_number or "",
                "project": r.project_name or "—",
                "started": format_datetime(r.started_at),
                "phase": phase_label(r.test_phase, r.run_rehearsal),
                "outcome": r.outcome or "",
            }
            for r in uut_runs
        ]
        data_table(
            columns=columns,
            rows=rows,
            row_key="full_run_id",
            on_row_click=lambda r: ui.navigate.to(f"/results/{r['full_run_id']}"),
            time_columns=["started"],
        )


def _render_timeline_tab(
    container: Any,
    steps: list,
    *,
    current_site_index: int | None = None,
) -> None:
    from testerkit.ui.components.execution_gantt import render_execution_gantt

    container.clear()
    with container, ui.card().classes("w-full"):
        with ui.card_section():
            ui.label("Execution Timeline").classes("font-semibold")
            ui.label(
                "Combined view of all sites in this parallel session."
                + ("" if current_site_index is None else " This run's site is highlighted.")
            ).classes("text-sm text-muted")
        with ui.card_section().classes("w-full"):
            render_execution_gantt(steps, current_site_index=current_site_index)


def _render_not_found(message: str) -> None:
    with ui.card().classes("w-full p-6 text-center"):
        ui.label(message).classes("text-xl text-muted")
        ui.link("← Back to Results", "/results").classes("text-accent hover:underline")
