"""NiceGUI simulation entry point for the part stations page test."""

import importlib
import sys

from nicegui import ui

for _page in ("testerkit.ui.pages.parts.stations",):
    sys.modules.pop(_page, None)  # run the page module again, so it registers its routes
    importlib.import_module(_page)

ui.run(storage_secret="simulated secret")
