"""NiceGUI simulation entry point for the pages that show a definition file."""

import importlib
import sys

from nicegui import ui

for _page in ("parts", "instruments", "fixtures"):
    sys.modules.pop(f"testerkit.ui.pages.{_page}.detail", None)  # run it again: routes
    importlib.import_module(f"testerkit.ui.pages.{_page}.detail")

ui.run(storage_secret="simulated secret")
