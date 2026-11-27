"""NiceGUI simulation entry point for the station detail page test."""

import importlib
import sys

from nicegui import ui

_PAGE = "testerkit.ui.pages.stations.detail"
if _PAGE in sys.modules:
    importlib.reload(sys.modules[_PAGE])
else:
    importlib.import_module(_PAGE)

ui.run(storage_secret="simulated secret")
