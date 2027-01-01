"""Results list page — wide scannable table with all run-level columns."""

import logging
from datetime import UTC, datetime
from typing import Any

from nicegui import run, ui

from testerkit.analysis.measurements_query import ATTEMPT_OUTCOMES
from testerkit.analysis.runs_query import RefusedRun, RefusedRunFiles
from testerkit.config_errors import ConfigError
from testerkit.data._flight_errors import FlightQueryError
from testerkit.data.data_dir import display_data_dir, resolve_data_dir
from testerkit.data.refused_runs import TryAddingAgainResult
from testerkit.execution.phase_policy import phase_label
from testerkit.ui.shared.components import (
    TableSort,
    attach_status_chip,
    data_table,
    display_status,
    format_datetime,
    format_percent,
    page_header,
    page_layout,
    push_url_state,
    render_definition_error,
    render_no_data_card,
    sort_from_url,
    sort_url_params,
    stat_card,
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
async def results_page(sort: str = "", dir: str = "") -> None:  # noqa: A002 — the URL's name
    """Results listing — every run-level column the detail page shows."""
    create_layout("Test Results")

    with page_layout():
        page_header("Test Results", icon="history")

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
        state: dict[str, Any] = {"table": None, "notice": None, "show_runs": False, "refused": []}

        def _fetch_notice() -> list[str]:
            return _old_data_banner_lines(
                get_refused_run_files(), display_data_dir(resolve_data_dir())
            )

        def _draw_notice(*, lines: bool) -> None:
            _render_notice(
                notice_holder,
                state["notice"],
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
            rows = get_recent_runs(
                limit=per_page,
                offset=offset,
                include_incomplete=True,
                sort=(_SORT_KEYS[sort[0]], sort[1]) if sort else None,
            )
            total = count_recent_runs(include_incomplete=True)
            prompts = get_prompt_counts_by_run()
            steps = step_counts([r.run_id for r in rows if r.run_id])
            return [_row_for_run(r, prompts, steps) for r in rows], total

        def _asked(table: ui.table | None) -> tuple[int, int, TableSort | None]:
            """The page, rows per page and sort the viewer is looking at."""
            if table is None:
                return 1, _DEFAULT_RPP, sort_from_url(sort, dir, _SORT_KEYS)
            page = int(table.pagination.get("page", 1) or 1)
            rpp = int(table.pagination.get("rowsPerPage", _DEFAULT_RPP) or _DEFAULT_RPP)
            return page, rpp, table_sort(table)

        async def refresh() -> None:
            table = state["table"]
            try:
                page, rpp, order = _asked(table)
                # Run the blocking Flight queries off the event loop so
                # the page handler stays responsive (otherwise NiceGUI's
                # WebSocket heartbeat times out at 3s).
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

            if table is not None and _asked(table) != (page, rpp, order):
                await refresh()  # clicked during the query: these rows are of the old view
                return

            if not new_rows:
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
            empty_holder.clear()

            if table is None:
                with table_holder:
                    state["table"] = _build_table(new_rows, total, _fetch_page, order)
                return

            table.pagination.update({"rowsNumber": total})
            table.update_rows(new_rows)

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
                rid = row.get("full_run_id") or ""
                new_count = counts.get(rid, 0)
                if row.get("prompt_count") != new_count:
                    row["prompt_count"] = new_count
                    changed = True
            if changed:
                table.update()

        ui.timer(1.0, _patch_prompt_counts)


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
            "station": r.station_name or "",
            "started": format_datetime(r.started_at) if r.started_at else "",
            "reason": r.reason_label,
        }
        for r in refused
    ]


def _try_again_message(result: TryAddingAgainResult) -> str:
    """One sentence for the toast after "Try adding again"."""
    if not result.runs:
        return "No refused runs to add."
    parts = [f"{result.added} added"]
    if result.still_not_added:
        parts.append(f"{result.still_not_added} still not added")
    if result.no_longer_on_disk:
        parts.append(f"{result.no_longer_on_disk} no longer on disk")
    return ", ".join(parts) + "."


def _render_notice(
    slot: ui.column,
    notice: list[str],
    *,
    refused: list[RefusedRun],
    expanded: bool,
    on_toggle: Any,
    on_try_again: Any,
    show_lines: bool = True,
) -> None:
    """Banner above the table; nothing when there is no notice.

    One sentence per reason, a "Show runs" link that expands the refused runs in place, and
    a "Try adding again" button beside the expanded table.
    """
    slot.clear()
    if not notice:
        return
    with slot, ui.card().classes("w-full bg-warn-soft border border-warn"):
        if show_lines:
            for line in notice:
                ui.label(line).classes("text-sm text-warn")
        ui.button("Hide runs" if expanded else "Show runs", on_click=on_toggle).classes(
            "testerkit-button"
        ).props("flat dense no-caps").classes("text-warn self-start").props(
            'data-testid="results-show-refused"'
        )
        if expanded:
            ui.button("Try adding again", icon="refresh", on_click=on_try_again).classes(
                "testerkit-button"
            ).props("dense no-caps").props('data-testid="results-try-adding-again"')
            data_table(
                columns=[
                    {"name": "serial", "label": "Serial", "field": "serial", "align": "left"},
                    {"name": "project", "label": "Project", "field": "project", "align": "left"},
                    {"name": "station", "label": "Station", "field": "station", "align": "left"},
                    {"name": "started", "label": "Started", "field": "started", "align": "left"},
                    {"name": "reason", "label": "Reason", "field": "reason", "align": "left"},
                ],
                rows=_refused_rows(refused),
                row_key="key",
                time_columns=["started"],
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
    sort: TableSort | None = None,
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
        on_row_click=lambda r: ui.navigate.to(f"/results/{r['full_run_id']}"),
        time_columns=["started", "ended"],
        total_rows=total,
        fetch_page=fetch_page,
        sort=sort,
        on_sort=lambda s: push_url_state("/results", sort_url_params(s)),
    )
    attach_status_chip(table, "outcome", with_prompt_badge=True)
    return table
