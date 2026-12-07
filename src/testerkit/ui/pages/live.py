"""Live page of a launch: every site's status and prompts, and the launch's streaming activity.

``/live/<launch id>`` follows the launch session, which every site of the launch shares. A
sites table leads the page (one row per site, like the Results list); the Events, Channels
and Streams tabs cover every site with a Site column and a Site filter.
"""

import logging
from typing import Any
from uuid import UUID

from nicegui import run, ui

from testerkit.api.dialogs import get_dialog_manager
from testerkit.api.runner import get_runner
from testerkit.data.event_store import EventStore
from testerkit.ui.components.channel_values import create_channel_values_panel
from testerkit.ui.components.event_timeline import create_event_timeline
from testerkit.ui.components.file_streams import create_file_streams_panel
from testerkit.ui.components.site_scope import SiteScope
from testerkit.ui.shared.components import (
    attach_status_chip,
    data_table,
    display_status,
    format_datetime,
    page_header,
    page_layout,
    push_url_state,
    render_no_data_card,
    status_chip_classes,
)
from testerkit.ui.shared.dialogs import create_dialog_container
from testerkit.ui.shared.layout import create_layout
from testerkit.ui.shared.services import LaunchSite, get_launch_sites, resolve_launch_id

logger = logging.getLogger(__name__)

_ALL_SITES = "All sites"

_SITE_COLUMNS: list[dict[str, Any]] = [
    {"name": "site", "label": "Site", "field": "site", "align": "left", "sortable": True},
    {"name": "serial", "label": "UUT serial", "field": "serial", "align": "left"},
    {"name": "status", "label": "Status", "field": "status", "align": "center"},
    {"name": "progress", "label": "Step", "field": "progress", "align": "left"},
    {"name": "question", "label": "Waiting for", "field": "question", "align": "left"},
    {"name": "started", "label": "Started", "field": "started", "align": "left"},
    {"name": "run", "label": "Run", "field": "run_id", "align": "left"},
]

# The question cell: the pending question and the button that opens it to answer.
_QUESTION_CELL = (
    '<q-td :props="props">'
    '<span v-if="props.row.question" class="text-amber-700">{{ props.row.question }}</span>'
    '<q-btn v-if="props.row.dialog_id" dense flat color="primary" label="Answer" '
    'class="ml-2" @click="() => $parent.$emit(\'answer\', props.row)" />'
    "</q-td>"
)
_RUN_CELL = (
    '<q-td :props="props"><a :href="`/results/${props.row.full_run_id}`" '
    'class="text-blue-600 hover:underline">Results</a></q-td>'
)


def site_rows(sites: list[LaunchSite]) -> list[dict[str, Any]]:
    """The sites table's rows: each site's status, step and the question it waits on."""
    pending = {d.run_id: d for d in get_dialog_manager().get_pending_dialogs()}
    rows: list[dict[str, Any]] = []
    for s in sites:
        status = display_status(started_at=s.started_at, ended_at=s.ended_at, outcome=s.outcome)
        dialog = pending.get(s.run_id)
        if s.steps_total:
            progress = f"{s.current_step or '—'} ({s.steps_done}/{s.steps_total})"
        else:
            progress = s.current_step
        rows.append(
            {
                "full_run_id": s.run_id,
                "site": s.site,
                "serial": s.uut_serial,
                "status": status,
                "status_class": status_chip_classes(status),
                "progress": progress,
                "question": dialog.message if dialog else "",
                "dialog_id": str(dialog.id) if dialog else "",
                "dialog_count": 1 if dialog else 0,
                "started": format_datetime(s.started_at),
            }
        )
    return rows


@ui.page("/live/{launch_id}")
async def live_page(launch_id: str, site: str = ""):
    """Live progress of a launch: its sites, then the streaming activity of all of them."""
    create_layout("Live Run")
    launch_id = await run.io_bound(resolve_launch_id, launch_id)

    runner = get_runner()
    state: dict[str, Any] = {"table": None, "done": False, "known": ()}
    site_by_run: dict[str, str] = {}
    scope = SiteScope(lambda run_id: site_by_run.get(run_id or "", ""))
    scope.selected = "" if site == _ALL_SITES else site

    # Operator prompts of every site; the sites table's Answer button opens one again.
    reopen = create_dialog_container(lambda: {launch_id, *site_by_run})

    with page_layout():
        page_header("Live Run", icon="play_circle")

        with ui.row().classes("items-center gap-4 w-full"):
            ui.label("Launch:").classes("font-semibold")
            status_label = ui.label("Starting...").classes(
                "px-3 py-1 rounded bg-blue-100 text-blue-800 text-sm font-medium"
            )
            step_label = ui.label("").classes("text-sm text-slate-600")
            # The launch id is kept on the page so the URL is copyable / bookmarkable, but
            # rendered small and muted — operators identify runs by UUT serial + start time.
            ui.label(launch_id).classes("text-xs font-mono text-slate-400 select-all")
        progress = ui.linear_progress(value=0).classes("w-full")

        sites_holder = ui.column().classes("w-full gap-2").props('data-testid="live-sites"')
        results_row = ui.row().classes("items-center gap-4")

        # The site filter renders above the tabs it filters; its state lives in the URL.
        filter_row = ui.row().classes("items-center gap-3 w-full")
        with filter_row:
            site_select = ui.select(
                [_ALL_SITES], value=scope.selected or _ALL_SITES, label="Site"
            ).classes("w-48")

        def _on_site_change(e: Any) -> None:
            scope.select("" if e.value == _ALL_SITES else e.value)
            push_url_state(f"/live/{launch_id}", {"site": scope.selected})

        site_select.on_value_change(_on_site_change)

        # Tabbed content — EventStore provides push-based subscriptions
        event_store = EventStore(_data_dir=runner.data_dir)

        with ui.tabs().classes("w-full") as tabs:
            events_tab = ui.tab("Events")
            channels_tab = ui.tab("Channels")
            streams_tab = ui.tab("Streams")
            output_tab = ui.tab("Output")

        # The launch id is the session id every site's events carry, so the Events,
        # Channels and Streams tabs cover every site of the launch.
        try:
            session_uuid: UUID | None = UUID(launch_id)
        except ValueError:
            session_uuid = None

        with ui.tab_panels(tabs, value=events_tab).classes("w-full"):
            with ui.tab_panel(events_tab):
                _timeline, unsub_timeline = create_event_timeline(
                    event_store, session_id=session_uuid, scope=scope
                )

            with ui.tab_panel(channels_tab):
                _channels, unsub_channels = create_channel_values_panel(
                    event_store, session_id=session_uuid, scope=scope
                )

            with ui.tab_panel(streams_tab):
                _streams, unsub_streams = create_file_streams_panel(
                    event_store, session_id=session_uuid, scope=scope
                )

            with ui.tab_panel(output_tab):
                log = ui.log(max_lines=100).classes(
                    "w-full h-48 bg-slate-900 text-slate-100 font-mono text-sm"
                )

        def _show_sites(sites: list[LaunchSite]) -> None:
            """Draw the sites table, or the empty state naming why there is none."""
            rows = site_rows(sites)
            if not rows:
                if state["table"] is not None:
                    return
                sites_holder.clear()
                if state["done"]:
                    title = "The launch ended before any site's run started."
                    reason = "Open the Output tab for why, fix it and launch again."
                else:
                    title = "No site has started its run yet."
                    reason = (
                        "The sites appear here as each run starts. If nothing appears, "
                        "open the Output tab to see what the launch is doing."
                    )
                render_no_data_card(
                    sites_holder, title=title, reason=reason, icon="hourglass_empty"
                )
                return
            if state["table"] is None:
                sites_holder.clear()
                with sites_holder:
                    table = data_table(
                        columns=_SITE_COLUMNS,
                        rows=rows,
                        row_key="full_run_id",
                        time_columns=["started"],
                    )
                    attach_status_chip(table, "status", with_dialog_badge=True)
                    table.add_slot("body-cell-question", _QUESTION_CELL)
                    table.add_slot("body-cell-run", _RUN_CELL)
                    table.on("answer", lambda e: reopen(e.args["dialog_id"]))
                    state["table"] = table
            else:
                state["table"].update_rows(rows)

        def _show_results(sites: list[LaunchSite]) -> None:
            """One View Full Results link per site's run (a single link for one site)."""
            known = tuple(s.run_id for s in sites)
            if not state["done"] or known == state["known"]:
                return
            state["known"] = known
            results_row.clear()
            with results_row:
                for s in sites:
                    label = "View Full Results →" if len(sites) == 1 else f"Site {s.site} results →"
                    ui.link(label, f"/results/{s.run_id}")

        def _show_filter(sites: list[LaunchSite]) -> None:
            options = [_ALL_SITES, *(s.site for s in sites)]
            if site_select.options != options:
                site_select.set_options(options)

        async def refresh_sites() -> None:
            try:
                sites = await run.io_bound(get_launch_sites, launch_id)
            except (OSError, ValueError, RuntimeError) as exc:
                logger.warning("Failed to load the sites of launch %s: %s", launch_id, exc)
                return
            fresh = {s.run_id: s.site for s in sites}
            if fresh != site_by_run:
                site_by_run.update(fresh)
                scope.changed()
            _show_sites(sites)
            _show_filter(sites)
            _show_results(sites)

        async def update_progress():
            try:
                async for event in runner.stream(launch_id):
                    if event["type"] == "output":
                        log.push(event["data"])
                    elif event["type"] == "progress":
                        progress.set_value(event["progress_pct"] / 100)
                        step_label.set_text(event.get("current_step") or "")
                        status_label.set_text(event["status"].upper())
                    elif event["type"] == "complete":
                        progress.set_value(1.0)
                        passed = event["returncode"] == 0
                        status_label.set_text("PASSED" if passed else "FAILED")
                        status_label.classes(remove="bg-blue-100 text-blue-800")
                        status_label.classes(
                            add="bg-emerald-100 text-emerald-800"
                            if passed
                            else "bg-red-100 text-red-800"
                        )
                        state["done"] = True
                        await refresh_sites()
                        break
            except (OSError, RuntimeError, ValueError) as exc:
                logger.exception("Live page stream error for launch %s", launch_id)
                status_label.set_text("ERROR")
                status_label.classes(remove="bg-blue-100 text-blue-800")
                status_label.classes(add="bg-red-100 text-red-800")
                ui.notify(
                    f"Stream error ({type(exc).__name__}): {exc}",
                    type="negative",
                    multi_line=True,
                )
            finally:
                unsub_timeline()
                unsub_channels()
                unsub_streams()
                event_store.close()

        await refresh_sites()
        ui.timer(1.0, refresh_sites)
        ui.timer(0.1, update_progress, once=True)
