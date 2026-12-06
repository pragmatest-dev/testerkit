"""Sequences list page — one row per sequence file."""

from nicegui import ui

from testerkit.api.config_lists import list_sequences_response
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


@ui.page("/sequences")
def sequences_page(status: str = ""):
    """Sequences list — every sequence file under ``sequences/``.

    Rows come from the same list the HTTP and MCP surfaces return; a file that did
    not load is a row with its problem.
    """
    create_layout("Sequences")

    response = list_sequences_response()
    problems_only = problems_filter_active(status)

    with page_layout():
        with (
            ui.row()
            .classes("items-center justify-between w-full")
            .props('data-testid="sequences-header"')
        ):
            with ui.row().classes("items-center gap-2"):
                ui.label("Sequences").classes("text-lg font-semibold text-slate-700")
                ui.badge(f"{len(response.sequences)} sequences").props("outline")
            problems_chip(
                len(response.problems),
                active=problems_only,
                on_click=lambda: ui.navigate.to(
                    problems_toggle_url("/sequences", problems_only=problems_only)
                ),
            )

        if not response.sequences and not response.problems:
            with ui.card().classes("w-full p-6 text-center"):
                ui.label("No sequences configured.").classes("text-slate-500 mt-2")
                ui.label(
                    "Add a sequence file under sequences/<name>.yaml. "
                    "See the sequences reference for the schema."
                ).classes("text-sm text-slate-400")
            return

        columns = [
            {"name": "id", "label": "Name", "field": "id", "align": "left", "sortable": True},
            {
                "name": "interface",
                "label": "Interface",
                "field": "interface",
                "align": "left",
                "sortable": True,
            },
            {
                "name": "step_count",
                "label": "Steps",
                "field": "step_count",
                "align": "right",
                "sortable": True,
            },
            {
                "name": "description",
                "label": "Description",
                "field": "description",
                "align": "left",
            },
        ]
        columns = with_problem_columns(
            columns, status_field="status", has_problems=bool(response.problems)
        )
        problem_rows = problem_table_rows(
            response.problems, columns, status_field="status", id_field="id"
        )
        rows = [
            {
                "status": "ok",
                "id": s.id,
                "interface": s.interface,
                "step_count": s.step_count,
                "description": s.description or "—",
            }
            for s in response.sequences
        ]
        table = data_table(
            columns=columns,
            rows=with_row_keys(problem_rows if problems_only else problem_rows + rows, "id"),
            row_key="row_key",
        )
        table.props('data-testid="sequences-table"')
        status_cell_slot(table, "status")
