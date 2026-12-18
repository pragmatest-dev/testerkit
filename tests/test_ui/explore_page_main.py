"""NiceGUI simulation entry point for the Measurements page tests.

The simulation clears every page route before it runs this file, and drops the page modules
from ``sys.modules`` when it ends. So the page module is imported fresh when the simulation
removed it, or reloaded when it is still loaded, to register ``/explore`` again.
"""

import importlib
import sys

from nicegui import ui

_PAGE = "testerkit.ui.pages.explore"

sys.modules.pop(_PAGE, None)  # run the page module again, so it registers its routes
importlib.import_module(_PAGE)

ui.run(storage_secret="simulated secret")
