"""Part list page — table view with merged YAML + observed-from-runs rows."""

from typing import Any

from nicegui import ui

from testerkit.store import scan_parts
from testerkit.ui.shared.components import (
    data_table,
    format_datetime,
    page_layout,
    problem_table_rows,
    problems_chip,
    problems_filter_active,
    problems_filter_state,
    problems_toggle_url,
    push_url_state,
    status_cell_slot,
    with_problem_columns,
    with_row_keys,
)
from testerkit.ui.shared.layout import create_layout
from testerkit.ui.shared.services import parts_with_provenance

# Filter chip vocabulary — keep in lockstep with PartRow.provenance.
# The Runs column already conveys "has activity", so the chip stays
# binary: Configured (YAML exists) vs Observed (orphan).
_FILTER_OPTIONS = ["All", "Configured", "Observed"]
_FILTER_TO_PROVENANCE = {
    "Configured": "configured",
    "Observed": "observed_only",
}


@ui.page("/parts")
def parts_page(filter: str = "All", status: str = ""):
    """Parts list — one row per YAML part OR observed part id.

    Each row carries a Configured / Observed status chip (Observed =
    appears in run history without a YAML file). The filter chip row
    above the table narrows the view;
    filter selection is mirrored into the URL via ``push_url_state``.
    """
    create_layout("Parts")

    scan = scan_parts()
    rows_data = parts_with_provenance(scan)
    active_filter = filter if filter in _FILTER_OPTIONS else "All"
    problems_only = problems_filter_active(status)

    with page_layout():
        with ui.row().classes("items-center justify-between w-full"):
            with ui.row().classes("items-center gap-2"):
                ui.icon("inventory_2").classes("text-slate-600")
                ui.label("Part Specifications").classes("text-lg font-semibold text-slate-700")
            problems_chip(
                len(scan.problems), active=problems_only, on_click=lambda: _toggle_problems()
            )
            ui.button(
                "New Part",
                icon="add",
                on_click=lambda: ui.navigate.to("/parts/new"),
            ).props("color=primary")

        if not rows_data and not scan.problems:
            with ui.card().classes("w-full p-6 text-center"):
                ui.label("No parts configured or observed.").classes("text-slate-500")
                ui.label("Create part folders in parts/ directory.").classes(
                    "text-sm text-slate-400"
                )
            return

        columns = [
            {
                "name": "provenance",
                "label": "Status",
                "field": "provenance",
                "align": "left",
                "sortable": True,
            },
            {"name": "id", "label": "ID", "field": "id", "align": "left", "sortable": True},
            {"name": "name", "label": "Name", "field": "name", "align": "left", "sortable": True},
            {"name": "revision", "label": "Rev", "field": "revision", "align": "left"},
            {
                "name": "characteristics",
                "label": "Chars",
                "field": "characteristics",
                "align": "right",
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

        columns = with_problem_columns(
            columns, status_field="provenance", has_problems=bool(scan.problems)
        )
        problem_rows = problem_table_rows(scan.problems, columns, status_field="provenance")

        def _to_table_row(r) -> dict:
            return {
                "id": r.id,
                "name": r.name,
                "revision": r.revision,
                "characteristics": r.characteristics if r.provenance != "observed_only" else "—",
                "runs": r.runs,
                "passed": r.passed,
                "failed": r.failed,
                "last_run": format_datetime(r.last_run) if r.last_run else "—",
                "provenance": r.provenance,
            }

        all_rows = with_row_keys([_to_table_row(r) for r in rows_data], "id")

        def _filtered(selected: str) -> list[dict]:
            if problems_only:
                return problem_rows
            if selected == "All":
                return problem_rows + all_rows
            wanted = _FILTER_TO_PROVENANCE.get(selected)
            return [row for row in all_rows if row["provenance"] == wanted]

        def _toggle_problems() -> None:
            ui.navigate.to(
                problems_toggle_url("/parts", problems_only=problems_only, filter=active_filter)
            )

        filter_buttons: dict[str, Any] = {}

        def _apply_filter(selected: str) -> None:
            for opt, btn in filter_buttons.items():
                if opt == selected:
                    btn.props(remove="outline")
                    btn.props("unelevated color=primary")
                else:
                    btn.props(remove="unelevated")
                    btn.props("outline color=primary")
            table.rows = _filtered(selected)
            table.update()
            push_url_state(
                "/parts", {"filter": selected, "status": problems_filter_state(problems_only)}
            )

        with ui.card().classes("w-full").props('data-testid="parts-filters"'):
            with ui.row().classes("items-center gap-2"):
                ui.label("Show").classes("text-sm font-medium text-slate-600 mr-2")
                for opt in _FILTER_OPTIONS:
                    btn = ui.button(opt, on_click=lambda _e, o=opt: _apply_filter(o)).props(
                        "dense no-caps"
                    )
                    if opt == active_filter:
                        btn.props("unelevated color=primary")
                    else:
                        btn.props("outline color=primary")
                    filter_buttons[opt] = btn

        table = data_table(
            columns=columns,
            rows=_filtered(active_filter),
            row_key="row_key",
            on_row_click=lambda r: (
                ui.navigate.to(f"/parts/{r['id']}")
                if r.get("provenance") != "observed_only"
                else None
            ),
            time_columns=["last_run"],
        )
        table.props('data-testid="parts-table"')

        status_cell_slot(table, "provenance")
