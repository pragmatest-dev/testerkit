"""NiceGUI simulation entry point for the header bell test."""

from nicegui import ui

from testerkit.ui.shared.layout import _create_dialogs_bell


@ui.page("/")
def index() -> None:
    _create_dialogs_bell()


ui.run(storage_secret="simulated secret")
