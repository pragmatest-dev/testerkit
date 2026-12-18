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
    "testerkit.ui.pages.channels.detail",
):
    sys.modules.pop(_page, None)  # run the page module again, so it registers its routes
    importlib.import_module(_page)


@ui.page("/shell-error")
def _shell_error_page() -> None:
    """A page that finds the unreadable project while it is being built inside the shell."""
    from testerkit.config_errors import ConfigError
    from testerkit.ui.shared.components import page_layout

    after_the_block = []
    with page_layout():
        ui.label("built before the error")
        raise ConfigError(field="name", problem="not a key", fix="fix testerkit.yaml")
    after_the_block.append(ui.label("the code after the shell still runs"))


ui.run(storage_secret="simulated secret")
