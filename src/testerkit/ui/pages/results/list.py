"""Results list page — wide scannable table with all run-level columns."""

import logging
from datetime import UTC, datetime
from typing import Any

from fastapi import Request
from nicegui import run, ui

from testerkit.analysis.measurements_query import ATTEMPT_OUTCOMES
from testerkit.analysis.runs_query import (
    NO_MATCH,
    RefusedRun,
    RefusedRunFiles,
    no_match_hint,
)
from testerkit.config_errors import ConfigError
from testerkit.data._flight_errors import FlightQueryError
from testerkit.data._run_refusals import (
    REAL_END_NOT_SAVED,
    only_its_end_is_missing,
    plain_cause,
)
from testerkit.data.data_dir import display_data_dir, resolve_data_dir
from testerkit.data.refused_runs import TryAddingAgainResult
from testerkit.execution.phase_policy import phase_label
from testerkit.ui.pages.results.launch_lines import LaunchLines, site_fields
from testerkit.ui.shared.components import (
    TableSort,
    attach_status_chip,
    data_table,
    display_status,
    filter_row,
    format_datetime,
    format_percent,
    multi_select_filter,
    page_header,
    page_layout,
    push_url_state,
    render_definition_error,
    render_no_data_card,
    sort_from_url,
    sort_url_params,
    stat_card,
    station_date_input,
    status_chip_classes,
    subscribe_with_refresh,
    table_sort,
)
from testerkit.ui.shared.layout import create_layout, get_prompt_counts_by_run
from testerkit.ui.shared.services import (
    count_recent_runs,
    get_recent_runs,
    get_refused_run_files,
    get_refused_runs,
    get_runs_filter_options,
    step_counts,
    try_refused_runs_again,
)

logger = logging.getLogger(__name__)

_DEFAULT_RPP = 50
# The columns that sort, each with its name in the query. Steps is counted for the page's own
# rows, so it cannot order the whole list.
_SORT_KEYS = {
    "outcome": "outcome",
    "serial": "uut_serial_number",
    "part_number": "uut_part_number",
    "station": "station_label",
    "hostname": "station_hostname",
    "project": "project_name",
    "phase": "test_phase",
    "started": "started_at",
    "measurements": "num_measurements",
    "ended": "ended_at",
}


@ui.page("/results")
async def results_page(
    request: Request,
    uut_serial_number: str = "",
    instrument_serial_number: str = "",
    since: str = "",
    until: str = "",
    sort: str = "",
    dir: str = "",  # noqa: A002 — the URL's name
) -> None:
    """Results listing — every run-level column the detail page shows."""
    create_layout("Test Results")
    asked_roles = request.query_params.getlist("instrument_role")
    asked_projects = request.query_params.getlist("project_name")

    with page_layout():
        page_header("Test Results", icon="history")
        filter_holder = filter_row().props('data-testid="results-filters"')

        # data-testid attributes are stable selectors for the
        # screenshot-regeneration script (scripts/regenerate-ui-
        # screenshots.py). Don't drop them without updating that
        # script's MANIFEST.
        notice_holder = (
            ui.column().classes("testerkit-holder w-full").props('data-testid="results-old-data"')
        )
        stats_holder = (
            ui.column().classes("testerkit-holder w-full").props('data-testid="results-stats"')
        )
        empty_holder = (
            ui.column().classes("testerkit-holder w-full").props('data-testid="results-empty"')
        )
        table_holder = (
            ui.column()
            .classes("testerkit-holder w-full flex-1 min-h-0 gap-0")
            .props('data-testid="results-table"')
        )

        # The refused-file set changes only when a run is ingested, so it is read once, on page
        # load, not on every live refresh.
        state: dict[str, Any] = {
            "table": None,
            "notice": None,
            "missing": 0,
            "show_runs": False,
            "refused": [],
        }

        launches = LaunchLines()

        def _fetch_notice() -> list[str]:
            refused = get_refused_run_files()
            state["missing"] = refused.total
            return _old_data_banner_lines(refused, display_data_dir(resolve_data_dir()))

        def _draw_notice(*, lines: bool) -> None:
            _render_notice(
                notice_holder,
                state["notice"],
                missing=state["missing"],
                refused=state["refused"],
                expanded=state["show_runs"],
                on_toggle=_toggle_refused,
                on_try_again=_try_again,
                show_lines=lines,
            )

        async def _toggle_refused() -> None:
            state["show_runs"] = not state["show_runs"]
            if state["show_runs"]:
                state["refused"] = await run.io_bound(get_refused_runs)
            _draw_notice(lines=state["table"] is not None)

        async def _try_again() -> None:
            result = await run.io_bound(try_refused_runs_again)
            ui.notify(
                _try_again_message(result),
                type="positive" if not result.still_not_added else "warning",
            )
            state["notice"] = None
            state["refused"] = await run.io_bound(get_refused_runs)
            await refresh()

        def _fetch_page(
            page: int, rpp: int, sort: TableSort | None
        ) -> tuple[list[dict[str, Any]], int]:
            per_page = rpp if rpp > 0 else _DEFAULT_RPP
            offset = (page - 1) * per_page
            filters = _filters()
            rows = get_recent_runs(
                limit=per_page,
                offset=offset,
                include_incomplete=True,
                sort=(_SORT_KEYS[sort[0]], sort[1]) if sort else None,
                **filters,
            )
            total = count_recent_runs(include_incomplete=True, **filters)
            prompts = get_prompt_counts_by_run()
            steps = step_counts([r.run_id for r in rows if r.run_id])
            return [_row_for_run(r, prompts, steps) for r in rows], total

        def _filters() -> dict[str, Any]:
            """The filters as set, by the names the run query takes; empty ones left out."""
            given = {
                "serial": (serial_input.value or "").strip(),
                "project_name": list(project_filter.value or []),
                "instrument_role": list(role_filter.value or []),
                "instrument_serial_number": (instrument_input.value or "").strip(),
                "since": since_filter.value,
                "until": until_filter.value,
            }
            return {name: value for name, value in given.items() if value}

        def _url(order: TableSort | None) -> None:
            filters = _filters()
            serial = filters.pop("serial", "")
            push_url_state(
                "/results", {"uut_serial_number": serial, **filters, **sort_url_params(order)}
            )

        async def _filter_changed(_: Any = None) -> None:
            table = state["table"]
            if table is not None:
                table.pagination["page"] = 1
            _url(table_sort(table) if table is not None else None)
            await refresh()

        def _asked(table: ui.table | None) -> tuple[int, int, TableSort | None]:
            """The page, rows per page and sort the viewer is looking at."""
            if table is None:
                return 1, _DEFAULT_RPP, sort_from_url(sort, dir, _SORT_KEYS)
            page = int(table.pagination.get("page", 1) or 1)
            rpp = int(table.pagination.get("rowsPerPage", _DEFAULT_RPP) or _DEFAULT_RPP)
            return page, rpp, table_sort(table)

        def _fetch_grouped(
            page: int, rpp: int, sort: TableSort | None
        ) -> tuple[list[dict[str, Any]], int]:
            rows, total = _fetch_page(page, rpp, sort)
            return launches.group(rows), total

        async def refresh() -> None:
            table = state["table"]
            try:
                page, rpp, order = _asked(table)
                # Run the blocking Flight queries off the event loop so
                # the page handler stays responsive (otherwise NiceGUI's
                # WebSocket heartbeat times out at 3s).
                filters = _filters()
                launches.filtered = bool(filters)
                new_rows, total = await run.io_bound(_fetch_page, page, rpp, order)
                if state["notice"] is None:
                    state["notice"] = await run.io_bound(_fetch_notice)
                notice = state["notice"]
            except ConfigError as exc:
                # testerkit.yaml does not load: say why instead of an empty page
                empty_holder.clear()
                with empty_holder:
                    render_definition_error(exc)
                return
            except (OSError, ValueError) as exc:
                logger.warning("Failed to load results (keeping current view): %s", exc)
                return

            if filters != _filters() or (table is not None and _asked(table) != (page, rpp, order)):
                await refresh()  # clicked during the query: these rows are of the old view
                return

            if not new_rows:
                if filters:
                    stats_holder.clear()
                    table_holder.clear()
                    state["table"] = None
                    empty_holder.clear()
                    _draw_notice(lines=True)
                    asked = dict(filters)
                    if "serial" in asked:
                        asked["uut_serial_number"] = asked.pop("serial")
                    hint = no_match_hint(asked) or NO_MATCH
                    render_no_data_card(
                        empty_holder,
                        title="No matching runs",
                        reason=f"{hint} Change or clear one." if hint == NO_MATCH else hint,
                        icon="search_off",
                    )
                    return
                if table is None:
                    _render_stats(stats_holder, [], 0)
                    empty_holder.clear()
                    # The empty card carries the notice lines; the banner adds only "Show runs".
                    _draw_notice(lines=False)
                    title, reason = _empty_state_copy(notice)
                    render_no_data_card(
                        empty_holder,
                        title=title,
                        reason=reason,
                        icon="history",
                    )
                    # Convenience action — operators on the empty page
                    # often want to launch a test next; the inline
                    # button is faster than the sidebar.
                    with empty_holder, ui.row().classes("w-full justify-center"):
                        ui.button(
                            "Launch a Test",
                            icon="play_arrow",
                            on_click=lambda: ui.navigate.to("/launch"),
                        ).classes("testerkit-button").classes("mt-2")
                return

            _draw_notice(lines=True)
            _render_stats(stats_holder, new_rows, total)
            new_rows = await run.io_bound(launches.group, new_rows)
            empty_holder.clear()

            if table is None:
                with table_holder:
                    state["table"] = _build_table(new_rows, total, _fetch_grouped, order, _url)
                    launches.attach(state["table"])
                return

            table.pagination.update({"rowsNumber": total})
            table.update_rows(new_rows)

        options = await run.io_bound(get_runs_filter_options)
        with filter_holder:
            serial_input = (
                ui.input(
                    label="Serial number",
                    value=uut_serial_number,
                    placeholder="A-1 or A-1*",
                    on_change=_filter_changed,
                )
                .classes("w-48")
                .props("debounce=500 clearable")
            )
            projects = sorted({*options.get("project_name", []), *asked_projects}, key=str.lower)
            project_filter = multi_select_filter(
                "Project",
                projects,
                asked_projects,
                on_change=_filter_changed,
                classes="w-48",
                placeholder="All projects",
            )
            roles = sorted({*options.get("instrument_role", []), *asked_roles})
            role_filter = multi_select_filter(
                "Instrument role",
                roles,
                asked_roles,
                on_change=_filter_changed,
                classes="w-48",
                placeholder="All roles",
            )
            instrument_input = (
                ui.input(
                    label="Instrument serial number",
                    value=instrument_serial_number,
                    placeholder="SN-7 or SN-*",
                    on_change=_filter_changed,
                )
                .classes("w-56")
                .props("debounce=500 clearable")
            )
            since_filter = station_date_input(
                "Since", value=since or None, on_change=_filter_changed, classes="w-40"
            )
            until_filter = station_date_input(
                "Until", value=until or None, on_change=_filter_changed, classes="w-40"
            )

        drawn_at = datetime.now(UTC)  # the snapshot instant, for the subscribe below
        await refresh()

        from testerkit.data.event_store import EventStore

        try:
            event_store = EventStore.get_shared(resolve_data_dir())
            # ``run.materialized``, not ``run.ended``: only then does the index hold the end.
            subscribe_with_refresh(
                event_store, ["run.started", "run.materialized"], refresh, drawn_at=drawn_at
            )
        except (ConfigError, FlightQueryError, OSError, RuntimeError) as exc:
            logger.warning("Live updates unavailable: %s", exc)

        def _patch_prompt_counts() -> None:
            """Update each row's ``prompt_count`` in place every 1 s.

            Matches the refresh cadence of the running tests in the header so the
            row-level bell badge stays in sync with the global tray
            without re-running the parquet query. Cheap — only the
            ``prompt_count`` field changes; q-table re-renders only
            the Outcome cell's bell span.
            """
            table = state.get("table")
            if table is None:
                return
            counts = get_prompt_counts_by_run()
            changed = False
            for row in table.rows:
                if row.get("launch_line"):
                    continue
                rid = row.get("full_run_id") or ""
                new_count = counts.get(rid, 0)
                if row.get("prompt_count") != new_count:
                    row["prompt_count"] = new_count
                    changed = True
            if changed:
                table.update()

        ui.timer(1.0, _patch_prompt_counts)


# Left out on a phone, so that the serial number and the reason fit.
_NOT_PHONE = {"classes": "gt-xs", "headerClasses": "gt-xs"}


def _old_data_banner_lines(refused: RefusedRunFiles, where: str) -> list[str]:
    """The old-data notice lines; empty when the index refused nothing."""
    return refused.notice_lines(where)


def _empty_state_copy(notice: list[str]) -> tuple[str, str]:
    """Title and reason for the empty list; names the refused runs when there are any."""
    if not notice:
        return "No test results found.", "Launch a test to populate this list."
    return "No runs to show.", " ".join(notice) + " Launch a test to write a new run."


def _refused_rows(refused: list[RefusedRun]) -> list[dict[str, Any]]:
    """Table rows for the refused runs: who, when, and why. No file or data-directory path."""
    return [
        {
            "key": r.file or f"{r.run_id}",
            "serial": r.uut_serial_number or "",
            "project": r.project_name or "—",
            "station": r.station_label,
            "hostname": r.station_hostname or "",
            "started": format_datetime(r.started_at) if r.started_at else "",
            "reason": _reason_words(r),
        }
        for r in refused
    ]


def _reason_words(run: RefusedRun) -> str:
    """The Reason column: the cause itself where the code alone says nothing."""
    cause = run.error or ""
    if only_its_end_is_missing(cause):
        rest = cause.removeprefix(REAL_END_NOT_SAVED).lstrip(": ")
        return f"{REAL_END_NOT_SAVED}: {plain_cause(rest, writing=True)}"
    if cause and str(run.reason) == "not_saved":
        return f"Could not be saved: {plain_cause(cause, writing=True)}"
    if cause and str(run.reason) == "other":
        return plain_cause(cause, writing=False)
    return run.reason_label


def _try_again_message(result: TryAddingAgainResult) -> str:
    """One sentence for the toast after "Try again"."""
    if not result.runs:
        return "No missing runs to try again."
    parts = [f"{result.added} now listed"]
    if result.still_not_added:
        parts.append(f"{result.still_not_added} still missing")
    if result.end_not_saved:
        parts.append(f"{result.end_not_saved} end not saved")
    if result.no_longer_on_disk:
        parts.append(f"{result.no_longer_on_disk} no longer on disk")
    return ", ".join(parts) + "."


def _render_notice(
    slot: ui.column,
    notice: list[str],
    *,
    missing: int,
    refused: list[RefusedRun],
    expanded: bool,
    on_toggle: Any,
    on_try_again: Any,
    show_lines: bool = True,
) -> None:
    """Banner above the table; nothing when there is no notice.

    One sentence per reason, a "Show runs" link that expands the refused runs in place, and
    a "Try again" button beside the expanded table.
    """
    slot.clear()
    if not notice:
        return
    with slot, ui.card().classes("w-full bg-warn-soft border border-warn"):
        if missing:
            runs = "1 run is" if missing == 1 else f"{missing} runs are"
            ui.label(f"{runs} missing from this list").classes("font-semibold text-warn")
        if show_lines:
            for line in notice:
                ui.label(line).classes("text-sm text-warn")
        ui.button("Hide runs" if expanded else "Show runs", on_click=on_toggle).classes(
            "testerkit-button"
        ).props("flat dense no-caps").classes("text-warn self-start").props(
            'data-testid="results-show-refused"'
        )
        if expanded:
            ui.button("Try again", icon="refresh", on_click=on_try_again).classes(
                "testerkit-button"
            ).props("dense no-caps").props('data-testid="results-try-adding-again"')
            data_table(
                columns=[
                    {"name": "serial", "label": "Serial", "field": "serial", "align": "left"},
                    {
                        "name": "project",
                        "label": "Project",
                        "field": "project",
                        "align": "left",
                        **_NOT_PHONE,
                    },
                    {
                        "name": "station",
                        "label": "Station",
                        "field": "station",
                        "align": "left",
                        **_NOT_PHONE,
                    },
                    {
                        "name": "hostname",
                        "label": "Hostname",
                        "field": "hostname",
                        "align": "left",
                        **_NOT_PHONE,
                    },
                    {
                        "name": "started",
                        "label": "Started",
                        "field": "started",
                        "align": "left",
                        **_NOT_PHONE,
                    },
                    {"name": "reason", "label": "Reason", "field": "reason", "align": "left"},
                ],
                rows=_refused_rows(refused),
                row_key="key",
                time_columns=["started"],
            ).add_slot(
                "body-cell-reason",
                '<q-td :props="props" :title="props.value" class="ellipsis" '
                'style="max-width: 420px">{{ props.value }}</q-td>',
            )


def _render_stats(slot: ui.column, runs: list, total: int) -> None:
    slot.clear()
    if not total:
        return
    passed = sum(1 for r in runs if r.get("outcome") == "Passed")
    failed = sum(1 for r in runs if r.get("outcome") == "Failed")
    errored = sum(1 for r in runs if r.get("outcome") == "Errored")
    attempts = sum(1 for r in runs if str(r.get("outcome")).lower() in ATTEMPT_OUTCOMES)
    pass_rate = format_percent(passed, attempts)
    # The newest by time: the page may be sorted by another column.
    newest = max(runs, key=lambda r: r.get("started_ts", ""), default={})
    last_started = newest.get("started")

    with slot, ui.card().classes("w-full"), ui.card_section().classes("py-2"):
        with ui.row().classes("gap-x-10 gap-y-1 items-center"):
            stat_card(str(total), "Total Runs")
            stat_card(pass_rate, "Pass Rate (page)")
            stat_card(str(passed), "Passed", "text-pass")
            stat_card(str(failed), "Failed", "text-fail")
            stat_card(str(errored), "Errored", "text-warn")
            if last_started:
                stat_card(last_started, "Latest")


def _row_for_run(
    r: Any, prompt_count_by_run: dict[str, int], steps_by_run: dict[str, int]
) -> dict[str, Any]:
    status = display_status(
        started_at=r.started_at,
        ended_at=r.ended_at,
        outcome=r.outcome,
    )
    run_id = r.run_id or ""
    return {
        "full_run_id": run_id,
        **site_fields(r),
        "outcome": status,
        "outcome_class": status_chip_classes(status),
        "serial": r.uut_serial_number or "",
        "part_number": r.uut_part_number or "",
        "station": r.station_label,
        "hostname": r.station_hostname or "",
        "project": r.project_name or "—",
        "phase": phase_label(r.test_phase, r.run_rehearsal),
        "started": format_datetime(r.started_at),
        "started_ts": r.started_at.isoformat() if r.started_at else "",
        "ended": format_datetime(r.ended_at),
        "steps": steps_by_run.get(run_id, 0),
        "measurements": r.total_measurements,
        # Bell + amber count badge render in the Outcome cell when
        # this run has 1+ pending operator prompts. ``with_prompt_
        # badge=True`` on attach_status_chip(...) below reads this.
        "prompt_count": prompt_count_by_run.get(run_id, 0),
    }


def _build_table(
    rows: list[dict[str, Any]],
    total: int,
    fetch_page: Any,
    sort: TableSort | None,
    on_sort: Any,
) -> ui.table:
    columns: list[dict[str, Any]] = [
        {"name": "outcome", "label": "Outcome", "field": "outcome", "align": "center"},
        {"name": "serial", "label": "Serial", "field": "serial", "align": "left"},
        {
            "name": "part_number",
            "label": "Part Number",
            "field": "part_number",
            "align": "left",
        },
        {"name": "station", "label": "Station", "field": "station", "align": "left"},
        {"name": "hostname", "label": "Hostname", "field": "hostname", "align": "left"},
        {"name": "project", "label": "Project", "field": "project", "align": "left"},
        {"name": "phase", "label": "Phase", "field": "phase", "align": "left"},
        {"name": "started", "label": "Started", "field": "started", "align": "left"},
        {"name": "steps", "label": "Steps", "field": "steps", "align": "right"},
        {
            "name": "measurements",
            "label": "Meas",
            "field": "measurements",
            "align": "right",
        },
        {"name": "ended", "label": "Ended", "field": "ended", "align": "left"},
    ]
    for column in columns:
        column["sortable"] = column["name"] in _SORT_KEYS
    table = data_table(
        columns=columns,
        rows=rows,
        row_key="full_run_id",
        on_row_click=lambda r: ui.navigate.to(
            f"/results/{r['open_id']}?site=all"
            if r.get("launch_line")
            else f"/results/{r['full_run_id']}"
        ),
        time_columns=["started", "ended"],
        total_rows=total,
        fetch_page=fetch_page,
        sort=sort,
        on_sort=on_sort,
    )
    attach_status_chip(table, "outcome", with_prompt_badge=True)
    return table
