"""Host the project's own NiceGUI pages: ``testerkit serve`` loads ``<project>/ui/*.py``.

A page there is served beside the built-in ones, on the same address, and gets the live
channel data of every process. Files starting with ``_`` are skipped. A page that fails to
load is reported and left out; the others, and the server, still start.
"""

from __future__ import annotations

import importlib.util
import logging
import sys
from pathlib import Path

from testerkit.utils.paths import make_importable

logger = logging.getLogger("testerkit.ui.custom")

CUSTOM_UI_DIRNAME = "ui"


def load_project_pages(project_root: Path) -> list[str]:
    """Import every ``ui/*.py`` of the project, which registers its ``@ui.page`` routes.

    Returns the file names loaded. The project folder is importable, so a page can use the
    project's own ``drivers``.
    """
    files = sorted((project_root / CUSTOM_UI_DIRNAME).glob("[!_]*.py"))
    if files:
        make_importable(project_root)

    loaded: list[str] = []
    for file in files:
        name = f"testerkit_project_ui.{file.stem}"
        spec = importlib.util.spec_from_file_location(name, file)
        assert spec is not None and spec.loader is not None  # a .py file always has both
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        try:
            spec.loader.exec_module(module)
        except Exception:  # noqa: BLE001 — a page's own bug must not stop the server
            del sys.modules[name]
            logger.exception("%s/%s did not load and is left out", CUSTOM_UI_DIRNAME, file.name)
        else:
            loaded.append(file.name)
    return loaded
