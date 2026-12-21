"""NiceGUI simulation entry point for the fixture detail page test."""

import importlib
import sys

from nicegui import ui

_PAGE = "testerkit.ui.pages.fixtures.detail"
sys.modules.pop(_PAGE, None)  # run the page module again, so it registers its routes
importlib.import_module(_PAGE)

ui.run(storage_secret="simulated secret")
