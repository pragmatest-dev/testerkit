"""NiceGUI simulation entry point for the definition-error page tests.

Registers ``/`` (dashboard), ``/launch``, ``/profiles`` and the part requirements/stations
pages; see
``explore_page_main.py`` for why each page module is imported fresh or reloaded.
"""

import importlib
import sys

from nicegui import ui

for _page in (
    "testerkit.ui.pages.dashboard",
    "testerkit.ui.pages.launch",
    "testerkit.ui.pages.parts.requirements",
    "testerkit.ui.pages.parts.stations",
    "testerkit.ui.pages.profiles.list",
    "testerkit.ui.pages.parts.list",
):
    if _page in sys.modules:
        importlib.reload(sys.modules[_page])
    else:
        importlib.import_module(_page)

ui.run(storage_secret="simulated secret")
