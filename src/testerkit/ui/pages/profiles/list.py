"""Profiles list page — one row per configured profile."""

from nicegui import ui

from testerkit.api.config_lists import list_sequences_response
from testerkit.store import scan_profiles
from testerkit.ui.editor.values import count_text
from testerkit.ui.pages.sequences.editor import open_new_profile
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
from testerkit.ui.shared.services import discover_profiles


def _ask_the_sequence(sequences: list[str]) -> None:
    """A new profile is for one sequence: ask which, and open the profile on its page."""

    def create() -> None:
        dialog.close()
        open_new_profile(str(sequence.value))

    with ui.dialog(value=True) as dialog, ui.card().classes("p-4 w-80"):
        ui.label("New profile").classes("text-lg font-semibold text-text")
        only = sequences[0] if len(sequences) == 1 else None
        sequence = ui.select(sequences, label="Sequence", value=only).classes("w-full")
        with ui.row().classes("justify-end w-full"):
            ui.button("Cancel", on_click=dialog.close).classes("testerkit-button").props("flat")
            button = (
                ui.button("Create", on_click=create)
                .classes("testerkit-button")
                .props("color=primary")
            )
            button.bind_enabled_from(sequence, "value", backward=bool)
    dialog.on("hide", dialog.delete)


_NO_SEQUENCE = (
    "A profile changes a sequence, and the project has none. Make one on the Sequences page."
)


@ui.page("/profiles")
def profiles_page(status: str = ""):
    """Profiles list — every profile file under ``profiles/``. Click a row for the detail view.

    Profiles are config-only today — the runs parquet doesn't carry the
    profile that was active for a given run, so the merged-with-badge
    pattern doesn't apply here yet.
    """
    create_layout("Profiles")

    scan = scan_profiles()
    rows_data = discover_profiles(scan)
    problems_only = problems_filter_active(status)

    with page_layout():
        sequences = [s.id for s in list_sequences_response().sequences]
        page_header(
            "Profiles",
            icon="layers",
            badge=count_text(len(rows_data), "profile"),
            problems=HeaderProblems(
                total=len(scan.problems),
                active=problems_only,
                on_click=lambda: ui.navigate.to(
                    problems_toggle_url("/profiles", problems_only=problems_only)
                ),
            ),
            testid="profiles-header",
            actions=[("New", "add", lambda: _ask_the_sequence(sequences))],
            unusable="" if sequences else _NO_SEQUENCE,
        )

        if not rows_data and not scan.problems:
            with ui.card().classes("w-full p-6 text-center"):
                ui.icon("layers").classes("text-4xl text-line-strong")
                ui.label("No profiles configured.").classes("text-muted mt-2")
                ui.label("Press New, or add profiles/<name>.yaml.").classes("text-sm text-muted")
            return

        columns = [
            {"name": "name", "label": "Name", "field": "name", "align": "left", "sortable": True},
            {
                "name": "test_phase",
                "label": "Phase",
                "field": "test_phase",
                "align": "left",
                "sortable": True,
            },
            {
                "name": "sequence",
                "label": "Sequence",
                "field": "sequence",
                "align": "left",
                "sortable": True,
            },
            {
                "name": "stations",
                "label": "Stations",
                "field": "stations",
                "align": "left",
                "sortable": True,
            },
            {"name": "fixture", "label": "Fixture", "field": "fixture", "align": "left"},
            {
                "name": "steps_count",
                "label": "Steps",
                "field": "steps_count",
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
                "test_phase": r.test_phase or "—",
                "sequence": r.sequence or "—",
                "stations": r.stations or "—",
                "fixture": r.fixture or "—",
                "steps_count": r.steps_count,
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
