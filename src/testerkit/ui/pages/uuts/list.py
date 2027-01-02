"""UUTs list page — every row is a device observed in run history.

UUTs are never declared in YAML (the unit-under-test is identified at
runtime by serial). Unlike the other entity-observed-view pages, this
one has no provenance chip and no filter — every row is observed-only
by definition.
"""

from typing import Any

from nicegui import run, ui

from testerkit.ui.shared.components import (
    TableSort,
    data_table,
    format_datetime,
    page_header,
    page_layout,
    push_url_state,
    render_no_data_card,
    sort_from_url,
    sort_url_params,
)
from testerkit.ui.shared.layout import create_layout
from testerkit.ui.shared.services import UUT_SORTS, count_uuts, uuts_from_runs

_DEFAULT_RPP = 50


def _fetch_page(
    page: int, rpp: int, sort: TableSort | None = None
) -> tuple[list[dict[str, Any]], int]:
    """One page of UUT rows (newest-tested first unless sorted) and the total UUT count."""
    per_page = rpp if rpp > 0 else _DEFAULT_RPP
    rows = uuts_from_runs(limit=per_page, offset=(page - 1) * per_page, sort=sort)
    return [
        {
            "serial": r.serial,
            "part_number": r.part_number,
            "lot_number": r.lot_number,
            "runs": r.runs,
            "passed": r.passed,
            "failed": r.failed,
            "last_run": format_datetime(r.last_run) if r.last_run else "—",
        }
        for r in rows
    ], count_uuts()


@ui.page("/uuts")
async def uuts_page(sort: str = "", dir: str = ""):  # noqa: A002 — the URL's name
    """UUTs list — one row per distinct ``uut_serial_number`` in run history."""
    create_layout("UUTs")

    # Blocking queries run off the event loop (as the Results page does).
    order = sort_from_url(sort, dir, UUT_SORTS)
    rows, total = await run.io_bound(_fetch_page, 1, _DEFAULT_RPP, order)

    with page_layout():
        page_header("UUTs", icon="memory", badge=f"{total} observed")

        if not rows:
            render_no_data_card(
                ui.column().classes("w-full"),
                title="No UUTs observed yet.",
                reason=(
                    "Run a test against a station to populate this list. "
                    "Every distinct UUT serial that appears in run history "
                    "shows up here."
                ),
                icon="memory",
            )
            return

        columns = [
            {
                "name": "serial",
                "label": "Serial",
                "field": "serial",
                "align": "left",
                "sortable": True,
            },
            {
                "name": "part_number",
                "label": "Part Number",
                "field": "part_number",
                "align": "left",
                "sortable": True,
            },
            {
                "name": "lot_number",
                "label": "Lot",
                "field": "lot_number",
                "align": "left",
                "sortable": True,
            },
            {"name": "runs", "label": "Runs", "field": "runs", "align": "right", "sortable": True},
            {"name": "passed", "label": "Passed", "field": "passed", "align": "right"},
            {"name": "failed", "label": "Failed", "field": "failed", "align": "right"},
            {
                "name": "last_run",
                "label": "Last Run",
                "field": "last_run",
                "align": "left",
                "sortable": True,
            },
        ]

        data_table(
            columns=columns,
            rows=rows,
            row_key="serial",
            time_columns=["last_run"],
            total_rows=total,
            fetch_page=_fetch_page,
            sort=order,
            on_sort=lambda s: push_url_state("/uuts", sort_url_params(s)),
        ).props('data-testid="uuts-table"')
