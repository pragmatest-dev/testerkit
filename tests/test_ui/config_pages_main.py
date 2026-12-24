"""NiceGUI simulation entry point for the config view pages."""

import importlib
import sys

from nicegui import ui

for _page in (
    "testerkit.ui.pages.stations.detail",
    "testerkit.ui.pages.parts.detail",
    "testerkit.ui.pages.fixtures.detail",
    "testerkit.ui.pages.instruments.list",
    "testerkit.ui.pages.instruments.detail",
    "testerkit.ui.pages.launch",
):
    sys.modules.pop(_page, None)  # run the page module again, so it registers its routes
    importlib.import_module(_page)

ui.run(storage_secret="simulated secret")
