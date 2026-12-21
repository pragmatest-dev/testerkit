"""NiceGUI simulation entry point for the System Designer page tests."""

import importlib
import sys

from nicegui import ui

_PAGE = "testerkit.ui.pages.designer.page"
sys.modules.pop(_PAGE, None)  # run the page module again, so it registers its routes
importlib.import_module(_PAGE)

ui.run(storage_secret="simulated secret")
