"""NiceGUI simulation entry point for the sequences list page test."""

import importlib
import sys

from nicegui import ui

for _page in ("testerkit.ui.pages.sequences.list",):
    sys.modules.pop(_page, None)  # run the page module again, so it registers its routes
    importlib.import_module(_page)

ui.run(storage_secret="simulated secret")
