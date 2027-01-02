"""NiceGUI simulation entry point for the live file streams on the Files and results pages."""

import importlib
import sys
from uuid import UUID

from nicegui import ui

from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.event_store import EventStore
from testerkit.ui.components.file_streams import create_file_streams_panel

sys.modules.pop("testerkit.ui.pages.files.list", None)  # run it again: it registers its routes
importlib.import_module("testerkit.ui.pages.files.list")


@ui.page("/panel")
def panel_page(session: str) -> None:
    create_file_streams_panel(EventStore.get_shared(resolve_data_dir()), session_id=UUID(session))


ui.run(storage_secret="simulated secret")
