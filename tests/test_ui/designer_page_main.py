"""NiceGUI simulation entry point for the System Designer page tests."""

import importlib
import sys

from nicegui import ui

_PAGE = "testerkit.ui.pages.designer.page"
if _PAGE in sys.modules:
    importlib.reload(sys.modules[_PAGE])
else:
    importlib.import_module(_PAGE)

ui.run(storage_secret="simulated secret")
