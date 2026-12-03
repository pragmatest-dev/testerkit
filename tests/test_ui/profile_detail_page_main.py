"""NiceGUI simulation entry point for the profile detail page test."""

import importlib
import sys

from nicegui import ui

for _page in ("testerkit.ui.pages.profiles.detail",):
    if _page in sys.modules:
        importlib.reload(sys.modules[_page])
    else:
        importlib.import_module(_page)

ui.run(storage_secret="simulated secret")
