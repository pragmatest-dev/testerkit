"""NiceGUI simulation entry point for the pages of one thing during an index build."""

import importlib
import sys

from nicegui import ui

from testerkit.ui.shared.components import session_filter_banner

for _page in ("testerkit.ui.pages.results.detail", "testerkit.ui.pages.channels.detail"):
    sys.modules.pop(_page, None)  # run the page module again, so it registers its routes
    importlib.import_module(_page)


@ui.page("/banner")
def banner_page() -> None:
    session_filter_banner("11111111-1111-1111-1111-111111111111", clear_path="/banner")


ui.run(storage_secret="simulated secret")
