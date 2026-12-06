"""NiceGUI simulation entry point for the served-app problem-handler tests (Y218 (58)(3)).

Registers the real problem handlers on NiceGUI's own app, one API route that raises and
one UI page that raises.
"""

from fastapi import APIRouter
from nicegui import core, ui

from testerkit.api.app import API_PREFIX, register_problem_handlers

router = APIRouter(prefix=API_PREFIX)


@router.get("/boom")
def boom() -> None:
    raise RuntimeError("secret detail")


@ui.page("/boom-page")
def boom_page() -> None:
    raise RuntimeError("page detail")


# The simulation drops each page function's module from ``sys.modules`` when it ends; this
# file runs as ``__main__``, so name another module to keep pytest's own ``__main__``.
boom_page.__module__ = "problem_handlers_main_pages"


core.app.include_router(router)
register_problem_handlers(core.app)

ui.run(storage_secret="simulated secret")
