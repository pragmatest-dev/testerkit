"""The versions of a sequence, beside its editor."""

from functools import partial
from urllib.parse import quote

from nicegui import ui

from testerkit.store import find_sequence_file
from testerkit.ui.pages.versions import observed_or, versions_view
from testerkit.ui.shared.components import page_header, page_layout
from testerkit.ui.shared.layout import create_layout


@ui.page("/sequences/{sequence_id}/versions")
def sequence_versions_page(sequence_id: str) -> None:
    create_layout(f"Sequence · {sequence_id}")
    with page_layout():
        if find_sequence_file(sequence_id) is None:
            observed_or("sequence", sequence_id, "/sequences", _render_not_found)
            return
        edit = f"/sequences/{quote(sequence_id, safe='')}/edit"

        def buttons() -> None:
            ui.button("Edit", icon="edit", on_click=partial(ui.navigate.to, edit)).classes(
                "testerkit-button"
            ).props("color=primary dense")
            ui.button(
                "Back", icon="arrow_back", on_click=partial(ui.navigate.to, "/sequences")
            ).classes("testerkit-button").props("flat")

        page_header(f"Versions of {sequence_id}", icon="difference", buttons=buttons)
        versions_view("sequence", sequence_id)


def _render_not_found() -> None:
    with ui.card().classes("w-full p-6 text-center"):
        ui.label("Sequence not found.").classes("text-xl text-muted")
        ui.link("← Back to Sequences", "/sequences").classes("text-accent hover:underline")
