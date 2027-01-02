"""A list page that follows the project's files while it is open."""

from __future__ import annotations

import logging
from collections.abc import Callable
from math import ceil
from typing import Any
from urllib.parse import parse_qs

from nicegui import run, ui

from testerkit.api.runner import served_project_root
from testerkit.editing import project_stamps
from testerkit.ui.shared.layout import PageTimer

logger = logging.getLogger(__name__)

_SCROLLED = "[...document.querySelectorAll('.testerkit-page, .testerkit-page .q-table__middle')]"
# A question that is open belongs to the page as it is: it is not taken away.
_STATE = (
    "return {asked: !!document.querySelector('.q-dialog, .q-menu'), search: location.search,"
    f" scrolled: {_SCROLLED}.map((e) => e.scrollTop)}}"
)


def _views(shell: ui.element) -> tuple[list[Any], dict[str, dict[str, Any]]]:
    """The open tab of each tab strip, and each table's sorting and page."""
    parts = list(shell.descendants())
    return (
        [part.value for part in parts if isinstance(part, ui.tabs)],
        {str(t.props.get("data-testid")): t.pagination for t in parts if isinstance(t, ui.table)},
    )


def _restore(shell: ui.element, kept: tuple[list[Any], dict[str, dict[str, Any]]]) -> None:
    tabs, tables = kept
    parts = list(shell.descendants())
    strips = [part for part in parts if isinstance(part, ui.tabs)]
    for strip, value in zip(strips, tabs, strict=False):
        strip.set_value(value)
    for part in parts:
        if isinstance(part, ui.table) and (
            before := tables.get(str(part.props.get("data-testid")))
        ):
            size = before.get("rowsPerPage") or len(part.rows) or 1
            last = max(1, ceil(len(part.rows) / size))  # the list can be shorter now
            part.pagination = {**before, "page": min(before.get("page") or 1, last)}


def follow_files(shell: ui.element, draw: Callable[..., None], **filters: str) -> None:
    """Draw a list into *shell*, and again each time a file of the project changes.

    ``draw`` reads the files and takes the page's URL filters by name, each with a default.
    Drawn again, the page keeps its filters, tab, sorting, table page and scroll position.
    """
    root = served_project_root()
    seen = last = project_stamps(root)
    kept: tuple[list[Any], dict[str, dict[str, Any]]] = ([], {})
    with shell:
        draw(**filters)

    async def look() -> None:
        nonlocal seen, last, kept
        found = await run.io_bound(project_stamps, root)
        if found is None:  # while shutting down
            return
        settled, last = found == last, found
        if found == seen or not settled:  # git is still writing: once it is done
            return
        try:
            state = await ui.run_javascript(_STATE, timeout=5)
        except TimeoutError:
            return
        if state["asked"] or shell.is_deleted:
            return
        seen = found
        asked = parse_qs(state["search"].lstrip("?"))
        tabs, tables = _views(shell)  # none while an error or an empty list is shown
        kept = (tabs or kept[0], {**kept[1], **tables})
        try:
            with shell:
                shell.clear()
                draw(**{name: asked[name][0] for name in filters if name in asked})
                _restore(shell, kept)
        except Exception:  # the page opened anew says what is wrong
            logger.exception("drawing the list again failed")
            ui.navigate.reload()
            return
        ui.run_javascript(
            f"setTimeout(() => {_SCROLLED}.forEach((e, i) =>"
            f" (e.scrollTop = {state['scrolled']}[i] ?? 0)), 100)"
        )

    PageTimer(1.0, look)
