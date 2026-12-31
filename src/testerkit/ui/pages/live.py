"""Live page of a launch: every site's status and prompts, and the launch's streaming activity.

``/live/<launch id>`` follows the launch session, which every site of the launch shares. A
sites table leads the page (one row per site, like the Results list); the Events, Channels
and Streams tabs cover every site with a Site column and a Site filter.
"""

import logging
from typing import Any
from uuid import UUID

from nicegui import run, ui

from testerkit.api.runner import get_runner
from testerkit.data.event_store import EventStore
from testerkit.data.run_ids import AmbiguousRunIdError
from testerkit.ui.components.channel_values import create_channel_values_panel
from testerkit.ui.components.event_timeline import create_event_timeline
from testerkit.ui.components.file_streams import create_file_streams_panel
from testerkit.ui.components.site_scope import SiteScope
from testerkit.ui.shared.components import (
    attach_status_chip,
    data_table,
    display_status,
    page_header,
    page_layout,
    push_url_state,
    render_no_data_card,
    status_chip_classes,
)
from testerkit.ui.shared.dialogs import (
    PromptsUnavailableError,
    create_prompt_container,
    get_open_prompts,
)
from testerkit.ui.shared.layout import create_layout
from testerkit.ui.shared.services import (
    LaunchSite,
    get_launch_sites,
    get_run_warnings,
    resolve_launch_id,
    warnings_text,
)

logger = logging.getLogger(__name__)

_ALL_SITES = "All sites"

_SITE_COLUMNS: list[dict[str, Any]] = [
    {"name": "site", "label": "Site", "field": "site", "align": "left", "sortable": True},
    {"name": "serial", "label": "UUT serial", "field": "serial", "align": "left"},
    {"name": "status", "label": "Status", "field": "status", "align": "center"},
    {"name": "progress", "label": "Step", "field": "progress", "align": "left"},
    {"name": "question", "label": "Waiting for", "field": "question", "align": "left"},
    {"name": "run", "label": "Run", "field": "full_run_id", "align": "left"},
]

# The question cell: the pending question and the button that opens it to answer.
_QUESTION_CELL = (
    '<q-td :props="props">'
    '<span v-if="props.row.question" class="text-warn">{{ props.row.question }}</span>'
    '<q-btn v-if="props.row.prompt_id" dense flat color="primary" label="Answer" '
    'class="ml-2" @click="() => $parent.$emit(\'answer\', props.row)" />'
    "</q-td>"
)
_RUN_CELL = (
    '<q-td :props="props"><a :href="`/results/${props.row.full_run_id}`" '
    'class="text-accent hover:underline">Results</a></q-td>'
)

_RUNNING_CHIP = "bg-run-soft text-run"
_MIXED_CHIP = "bg-skip-soft text-text"


def pending_by_run(launch_id: str) -> dict[str | None, Any]:
    """The launch's pending prompts keyed by the run asking (the first of each run); a prompt
    asked before its run exists is under ``None``."""
    by_run: dict[str | None, Any] = {}
    try:
        prompts = get_open_prompts(session_id=launch_id)
    except PromptsUnavailableError:
        return by_run  # the header bell says why
    for prompt in prompts:
        by_run.setdefault(prompt.run_id, prompt)
    return by_run


def site_rows(sites: list[LaunchSite], launch_id: str) -> list[dict[str, Any]]:
    """The sites table's rows: each site's status, step and the question it waits on."""
    pending = pending_by_run(launch_id)
    rows: list[dict[str, Any]] = []
    for s in sites:
        status = display_status(started_at=s.started_at, ended_at=s.ended_at, outcome=s.outcome)
        prompt = pending.get(s.run_id)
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
                "question": prompt.message if prompt else "",
                "prompt_id": str(prompt.id) if prompt else "",
                "prompt_count": 1 if prompt else 0,
            }
        )
    return rows


@ui.page("/live/{launch_id}")
async def live_page(launch_id: str, site: str = ""):
    """Live progress of a launch: its sites, then the streaming activity of all of them."""
    create_layout("Live Run")
    try:
        launch_id = await run.io_bound(resolve_launch_id, launch_id)
    except AmbiguousRunIdError as exc:
        with page_layout(), ui.card().classes("w-full p-6 text-center"):
            ui.label(str(exc)).classes("text-xl text-muted")
            ui.link("← Back to Results", "/results").classes("text-accent hover:underline")
        return

    runner = get_runner()
    state: dict[str, Any] = {
        "table": None,
        "done": False,
        "known": (),
        "multi": False,
        "capped": False,  # the stream gave up waiting for the run's end; the sites table decides
        "elsewhere": False,  # started outside this server: there is no stream, the sites decide
        "over": False,  # the header shows the end
        "message": "",  # why it ended early
    }
    site_by_run: dict[str, str] = {}
    scope = SiteScope(lambda run_id: site_by_run.get(run_id or "", ""))
    scope.selected = "" if site == _ALL_SITES else site

    # Operator prompts of every site of the launch (found by the launch's session, so a
    # prompt asked before its run exists shows); the Answer button opens one again.
    reopen = create_prompt_container(launch_id)

    with page_layout():
        page_header("Live Run", icon="play_circle")

        with ui.row().classes("items-center gap-4 w-full"):
            ui.label("Launch:").classes("font-semibold")
            status_label = ui.label("Starting...").classes(
                "px-3 py-1 rounded bg-run-soft text-run text-sm font-medium"
            )
            step_label = ui.label("").classes("text-sm text-muted")
            # The launch id is kept on the page so the URL is copyable / bookmarkable, but
            # rendered small and muted — operators identify runs by UUT serial + start time.
            ui.label(launch_id).classes("text-xs font-mono text-muted select-all")
        progress = ui.linear_progress(value=0).classes("w-full")

        # A prompt asked before its run exists has no row yet; it is named here.
        unplaced_label = ui.label("").classes("text-warn")
        sites_holder = (
            ui.column().classes("testerkit-holder w-full gap-2").props('data-testid="live-sites"')
        )
        results_row = ui.row().classes("items-center gap-4")
        warnings_link = ui.link("", "").classes("text-warn font-medium")
        warnings_link.props('data-testid="live-warnings"').set_visibility(False)

        # The site filter renders above the tabs it filters; its state lives in the URL.
        filter_row = ui.row().classes("items-center gap-3 w-full")
        with filter_row:
            # A deep link names its site before the sites load: it is an option from the start.
            initial = [_ALL_SITES, *([scope.selected] if scope.selected else [])]
            site_select = ui.select(initial, value=scope.selected or _ALL_SITES, label="Site")
            site_select.classes("w-48")

        def _on_site_change(event: Any) -> None:
            scope.select("" if event.value == _ALL_SITES else event.value)
            push_url_state(f"/live/{launch_id}", {"site": scope.selected})

        site_select.on_value_change(_on_site_change)

        # Tabbed content — EventStore provides push-based subscriptions
        event_store = EventStore(_data_dir=runner.data_dir)

        with ui.tabs().classes("w-full") as tabs:
            events_tab = ui.tab("Events", icon="notifications")
            channels_tab = ui.tab("Channels", icon="signal_cellular_alt")
            streams_tab = ui.tab("Streams", icon="stream")
            output_tab = ui.tab("Output", icon="terminal")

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
                    "w-full h-48 bg-menu text-menu-text font-mono text-sm"
                )

        def _show_sites(sites: list[LaunchSite]) -> None:
            """Draw the sites table, or the empty state naming why there is none."""
            rows = site_rows(sites, launch_id)
            waiting = pending_by_run(launch_id).get(None)
            unplaced_label.set_text(f"Waiting for an answer: {waiting.message}" if waiting else "")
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
            multi = len(sites) > 1
            if state["table"] is not None and multi != state["multi"]:
                state["table"] = None  # the Site column appears with the second site
            if state["table"] is None:
                state["multi"] = multi
                sites_holder.clear()
                columns = [c for c in _SITE_COLUMNS if multi or c["name"] != "site"]
                with sites_holder:
                    table = data_table(
                        columns=columns,
                        rows=rows,
                        row_key="full_run_id",
                    )
                    attach_status_chip(table, "status", with_prompt_badge=True)
                    table.add_slot("body-cell-question", _QUESTION_CELL)
                    table.add_slot("body-cell-run", _RUN_CELL)
                    table.on("answer", lambda e: reopen(e.args["prompt_id"]))
                    state["table"] = table
            else:
                state["table"].update_rows(rows)

        def _show_results(sites: list[LaunchSite]) -> None:
            """One View Full Results link per site's run (a single link for one site)."""
            known = tuple(s.run_id for s in sites)
            # The launch is over when its runner said so, or when every site's run has ended
            # (a page opened from a run id has no runner stream to say it).
            over = state["done"] or (bool(sites) and all(s.ended_at for s in sites))
            if not over or known == state["known"]:
                return
            state["known"] = known
            results_row.clear()
            with results_row:
                for s in sites:
                    label = "View Full Results →" if len(sites) == 1 else f"Site {s.site} results →"
                    ui.link(label, f"/results/{s.run_id}")

        def _show_filter(sites: list[LaunchSite]) -> None:
            names = [s.site for s in sites]
            if scope.selected and scope.selected not in names:
                names.append(scope.selected)  # a link's site that has no run yet stays chosen
            options = [_ALL_SITES, *names]
            if site_select.options != options:
                site_select.set_options(options)
            filter_row.set_visibility(len(names) > 1)

        def _show_reached(sites: list[LaunchSite]) -> None:
            """After the end, the bar stands at the steps that ran, and the header counts them
            when that is not all of them. Waits for every site's end to be in the table."""
            if not state["over"] or not sites or not all(s.ended_at for s in sites):
                return
            done = sum(s.steps_done for s in sites)
            planned = sum(s.steps_total for s in sites)
            if not planned:
                return
            progress.set_value(done / planned)
            count = f"{done} of {planned} steps" if done < planned else ""
            step_label.set_text(" · ".join(filter(None, [count, state["message"]])))

        def _follow_sites(sites: list[LaunchSite]) -> None:
            """The header of a launch with no stream (started outside this server, or its stream
            gave up waiting for the run's end) follows the sites table, kept fresh every second,
            until every site has ended."""
            if not (state["capped"] or state["elsewhere"]) or not sites:
                return
            if not all(s.ended_at for s in sites):
                if state["elsewhere"]:
                    status_label.set_text("RUNNING")
                    planned = sum(s.steps_total for s in sites)
                    progress.set_value(sum(s.steps_done for s in sites) / planned if planned else 0)
                    step_label.set_text(sites[0].current_step if len(sites) == 1 else "")
                return
            statuses = list(
                dict.fromkeys(
                    display_status(started_at=s.started_at, ended_at=s.ended_at, outcome=s.outcome)
                    for s in sites
                )
            )
            status_label.set_text(" / ".join(statuses).upper())
            status_label.classes(remove=_RUNNING_CHIP)
            status_label.classes(
                add=status_chip_classes(statuses[0]) if len(statuses) == 1 else _MIXED_CHIP
            )
            step_label.set_text("")
            state["over"] = True
            state["capped"] = state["elsewhere"] = False

        async def refresh_sites() -> None:
            try:
                sites = await run.io_bound(get_launch_sites, launch_id)
            except (OSError, ValueError, RuntimeError) as exc:
                logger.warning("Failed to load the sites of launch %s: %s", launch_id, exc)
                return
            fresh = {s.run_id: s.site for s in sites}
            if fresh != site_by_run:
                site_by_run.clear()
                site_by_run.update(fresh)
                scope.changed()
            _show_sites(sites)
            _show_filter(sites)
            _show_results(sites)
            _follow_sites(sites)
            _show_reached(sites)
            run_ids = [s.run_id for s in sites]
            if count := len(await run.io_bound(get_run_warnings, run_ids)):
                warnings_link.set_text(warnings_text(count))
                warnings_link.props(
                    f'href="/results/{run_ids[0]}?tab=Events&events=warnings&site=all"'
                )
            warnings_link.set_visibility(bool(count))

        closed = False

        def _close_streams() -> None:
            nonlocal closed
            if closed:
                return
            closed = True
            unsub_timeline()
            unsub_channels()
            unsub_streams()
            event_store.close()

        # A page that is left stops listening, also while its run goes on.
        ui.context.client.on_delete(_close_streams)

        async def update_progress():
            try:
                async for event in runner.stream(launch_id):
                    if event["type"] == "error":
                        # Not launched by this server (a terminal, an editor, a nohup run): no
                        # process here to stream. The events still arrive, so keep listening.
                        state["elsewhere"] = True
                        log.push(
                            "This run was started outside this server. "
                            "Its output is where it was started."
                        )
                        await refresh_sites()
                    elif event["type"] == "output":
                        log.push(event["data"])
                    elif event["type"] == "progress":
                        progress.set_value(event["progress_pct"] / 100)
                        step_label.set_text(event.get("current_step") or "")
                        status_label.set_text(event["status"].upper())
                    elif event["type"] == "complete":
                        if event["status"] != "ended":
                            # The run's record never ended (the stream gave up waiting): say
                            # so honestly, still running, not as a failure. The header then
                            # follows the sites table.
                            status_label.set_text(event["status"].upper())
                            step_label.set_text(event.get("message") or "")
                            state["capped"] = True
                        else:
                            # The run's own outcome (Y218 (123)); a launch that ended before
                            # any run started has none and says why.
                            outcome = event.get("outcome")
                            status_label.set_text((outcome or event["status"]).upper())
                            why = None if outcome else runner.refusal(launch_id)
                            state["message"] = why or event.get("message") or ""
                            step_label.set_text(state["message"])
                            state["over"] = True
                            status_label.classes(remove=_RUNNING_CHIP)
                            # The shared outcome badge colours; a launch with no run reads as
                            # one that could not finish.
                            status_label.classes(add=status_chip_classes(outcome or "errored"))
                        state["done"] = True
                        await refresh_sites()
                        break
            except (OSError, RuntimeError, ValueError) as exc:
                logger.exception("Live page stream error for launch %s", launch_id)
                status_label.set_text("ERROR")
                status_label.classes(remove=_RUNNING_CHIP)
                status_label.classes(add="bg-fail-soft text-fail")
                ui.notify(
                    f"Stream error ({type(exc).__name__}): {exc}",
                    type="negative",
                    multi_line=True,
                )
            finally:
                if not state["elsewhere"]:
                    _close_streams()

        await refresh_sites()
        ui.timer(1.0, refresh_sites)
        ui.timer(0.1, update_progress, once=True)
