"""NiceGUI simulation entry point for the channel pages test."""

import importlib
import sys

from nicegui import ui

for _page in ("testerkit.ui.pages.channels.detail", "testerkit.ui.pages.channels.list"):
    if _page in sys.modules:
        importlib.reload(sys.modules[_page])
    else:
        importlib.import_module(_page)

ui.run(storage_secret="simulated secret")
