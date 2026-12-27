"""Sequences list page — one row per sequence file."""

from urllib.parse import quote

from nicegui import ui

from testerkit.api.config_lists import list_sequences_response
from testerkit.ui.editor.values import count_text
from testerkit.ui.pages.sequences.editor import open_new_sequence
from testerkit.ui.shared.components import (
    HeaderProblems,
    data_table,
    page_header,
    page_layout,
    problem_table_rows,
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
        page_header(
            "Sequences",
            icon="account_tree",
            badge=count_text(len(response.sequences), "sequence"),
            problems=HeaderProblems(
                total=len(response.problems),
                active=problems_only,
                on_click=lambda: ui.navigate.to(
                    problems_toggle_url("/sequences", problems_only=problems_only)
                ),
            ),
            testid="sequences-header",
            actions=[("New", "add", open_new_sequence)],
        )

        if not response.sequences and not response.problems:
            with ui.card().classes("w-full p-6 text-center"):
                ui.icon("account_tree").classes("text-4xl text-slate-300")
                ui.label("No sequences configured.").classes("text-slate-500 mt-2")
                ui.label("Press New, or add sequences/<name>.yaml.").classes(
                    "text-sm text-slate-400"
                )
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
            on_row_click=lambda r: ui.navigate.to(f"/sequences/{quote(str(r['id']))}/edit"),
        )
        table.props('data-testid="sequences-table"')
        status_cell_slot(table, "status")
