"""NiceGUI simulation entry point for the station list and edit page tests."""

import importlib
import sys

from nicegui import ui

for _page in ("testerkit.ui.pages.stations.list", "testerkit.ui.pages.stations.edit"):
    sys.modules.pop(_page, None)  # run the page module again, so it registers its routes
    importlib.import_module(_page)

ui.run(storage_secret="simulated secret")
