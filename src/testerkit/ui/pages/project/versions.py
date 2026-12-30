"""The versions of ``testerkit.yaml``, beside the project editor."""

from functools import partial

from nicegui import ui

from testerkit.ui.pages.versions import versions_view
from testerkit.ui.shared.components import page_header, page_layout
from testerkit.ui.shared.layout import create_layout


@ui.page("/project/versions")
def project_versions_page() -> None:
    create_layout("Project")
    with page_layout():

        def buttons() -> None:
            ui.button(
                "Edit", icon="edit", on_click=partial(ui.navigate.to, "/project/edit")
            ).classes("testerkit-button").props("color=primary dense")

        page_header("Versions of testerkit.yaml", icon="difference", buttons=buttons)
        versions_view("project", "testerkit")
