"""What the editor pages of one browser tab share: the unsaved changes, checking them,
and saving them."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from nicegui import app, background_tasks, context, run, ui

from testerkit.editing import Workspace
from testerkit.ui.shared import branch

logger = logging.getLogger(__name__)


LOST = "The unsaved changes of this tab are gone: the server no longer has them."


def workspace(root: Path) -> Workspace:
    """The unsaved changes of this browser tab, kept in the server's memory. Call it once
    connected. A duplicated tab starts from a copy of them."""
    key = f"tk_workspace:{root.resolve()}"
    tab = context.client.tab_id
    owner, found = app.storage.tab.get(key) or (tab, None)
    if found is None:
        found = Workspace(root)
    elif owner != tab:  # the browser copied the tab, and NiceGUI its storage
        found = found.copy()
    app.storage.tab[key] = (tab, found)
    return found


def say_next(text: str, *, undo: bool = False) -> None:
    """Keep what was done for the page the tab goes to next; ``undo`` when the last step of
    the history is what it says."""
    app.storage.tab["tk_said"] = (text, undo)


def said_before() -> tuple[str, bool]:
    """What the page before said it did, and whether it can be taken back; asked once."""
    text, undo = app.storage.tab.pop("tk_said", ("", False))
    return str(text), bool(undo)


async def lost_changes() -> bool:
    """Whether the browser still counts unsaved changes that the server does not have. Asked
    once: it is forgotten with the answer."""
    try:
        had = await ui.run_javascript("return sessionStorage.getItem('tkUnsaved')", timeout=5)
    except TimeoutError:
        return False
    if had:
        mark_unsaved(False)
    return bool(had)


def mark_unsaved(unsaved: bool) -> None:
    """Tell the browser whether closing the tab would lose changes, and remember the branch
    they were started on."""
    branch.note_unsaved(unsaved)
    change = "setItem('tkUnsaved','1')" if unsaved else "removeItem('tkUnsaved')"
    ui.run_javascript(f"sessionStorage.{change}")


class Problems:
    """Runs ``Workspace.problems``, or ``ask``, in a worker thread after changes.

    One check runs at a time; an answer that a newer change has passed is dropped.
    ``found`` is called with the latest answer, ``failed`` when the check itself broke.
    """

    def __init__(
        self,
        workspace: Workspace,
        parent: ui.element,
        found: Callable[[Any], None],
        failed: Callable[[str], None],
        ask: Callable[[], Any] | None = None,
    ) -> None:
        self._parent = parent
        self._ask = ask or workspace.problems
        self._found, self._failed = found, failed
        self._asked = 0
        self._running = False

    def check(self) -> None:
        self._asked += 1
        if not self._running:
            self._running = True
            background_tasks.create(self._run(), name="editor-problems")

    async def _run(self) -> None:
        try:
            while True:
                asked = self._asked
                try:
                    problems = await run.io_bound(self._ask)
                except Exception as exc:  # a broken project must not stop the editor
                    logger.exception("checking the unsaved changes failed")
                    problems, error = None, str(exc)
                else:
                    error = ""
                if asked == self._asked:
                    break
            if self._parent.is_deleted:
                return
            with self._parent:
                if problems is not None:
                    self._found(problems)
                elif error:
                    self._failed(error)
        finally:
            self._running = False
