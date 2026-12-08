"""NiceGUI simulation entry point for the unreadable-``testerkit.yaml`` page tests.

Registers the pages that read the project's data folder; see ``definition_error_pages_main.py``
for why each page module is imported fresh or reloaded.
"""

import importlib
import sys

from nicegui import ui

for _page in (
    "testerkit.ui.pages.explore",
    "testerkit.ui.pages.metrics_page",
    "testerkit.ui.pages.results.list",
    "testerkit.ui.pages.files.list",
):
    if _page in sys.modules:
        importlib.reload(sys.modules[_page])
    else:
        importlib.import_module(_page)

ui.run(storage_secret="simulated secret")
