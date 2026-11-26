"""Profiles list page — one row per configured profile."""

from nicegui import ui

from testerkit.store import scan_profiles
from testerkit.ui.shared.components import (
    data_table,
    page_layout,
    problem_table_rows,
    problems_chip,
    problems_filter_active,
    problems_toggle_url,
    status_cell_slot,
    with_problem_columns,
    with_row_keys,
)
from testerkit.ui.shared.layout import create_layout
from testerkit.ui.shared.services import discover_profiles


@ui.page("/profiles")
def profiles_page(status: str = ""):
    """Profiles list — every profile declared in ``testerkit.yaml`` or under
    ``profiles/*.yaml``. Click a row for the detail view.

    Profiles are config-only today — the runs parquet doesn't carry the
    profile that was active for a given run, so the merged-with-badge
    pattern doesn't apply here yet.
    """
    create_layout("Profiles")

    scan = scan_profiles()
    rows_data = discover_profiles(scan)
    problems_only = problems_filter_active(status)

    with page_layout():
        with (
            ui.row()
            .classes("items-center justify-between w-full")
            .props('data-testid="profiles-header"')
        ):
            with ui.row().classes("items-center gap-2"):
                ui.icon("layers").classes("text-slate-600")
                ui.label("Profiles").classes("text-lg font-semibold text-slate-700")
                ui.badge(f"{len(rows_data)} profiles").props("outline")
            problems_chip(
                len(scan.problems),
                active=problems_only,
                on_click=lambda: ui.navigate.to(
                    problems_toggle_url("/profiles", problems_only=problems_only)
                ),
            )

        if not rows_data and not scan.problems:
            with ui.card().classes("w-full p-6 text-center"):
                ui.icon("layers").classes("text-4xl text-slate-300")
                ui.label("No profiles configured.").classes("text-slate-500 mt-2")
                ui.label(
                    "Add profile YAML files under profiles/ or declare them inline "
                    "in testerkit.yaml. See the profiles reference for the schema."
                ).classes("text-sm text-slate-400")
            return

        columns = [
            {"name": "name", "label": "Name", "field": "name", "align": "left", "sortable": True},
            {
                "name": "extends",
                "label": "Extends",
                "field": "extends",
                "align": "left",
                "sortable": True,
            },
            {
                "name": "station_type",
                "label": "Station Type",
                "field": "station_type",
                "align": "left",
                "sortable": True,
            },
            {"name": "fixture", "label": "Fixture", "field": "fixture", "align": "left"},
            {"name": "facets", "label": "Facets", "field": "facets", "align": "left"},
            {
                "name": "tests_count",
                "label": "Tests",
                "field": "tests_count",
                "align": "right",
                "sortable": True,
            },
        ]
        columns = with_problem_columns(
            columns, status_field="status", has_problems=bool(scan.problems)
        )
        problem_rows = problem_table_rows(
            scan.problems, columns, status_field="status", id_field="name"
        )
        rows = [
            {
                "status": "ok",
                "name": r.name,
                "extends": r.extends or "—",
                "station_type": r.station_type or "—",
                "fixture": r.fixture or "—",
                "facets": r.facets or "—",
                "tests_count": r.tests_count,
            }
            for r in rows_data
        ]
        table = data_table(
            columns=columns,
            rows=with_row_keys(problem_rows if problems_only else problem_rows + rows, "name"),
            row_key="row_key",
            on_row_click=lambda r: ui.navigate.to(f"/profiles/{r['name']}"),
        )
        table.props('data-testid="profiles-table"')
        status_cell_slot(table, "status")
