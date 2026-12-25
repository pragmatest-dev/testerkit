"""What the editor pages of one browser tab share: the unsaved changes, checking them,
and saving them."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from nicegui import app, background_tasks, run, ui

from testerkit.editing import EditorProblem, Workspace

logger = logging.getLogger(__name__)


def workspace(root: Path) -> Workspace:
    """The unsaved changes of this browser tab, kept in memory. Call it once connected."""
    key = f"tk_workspace:{root.resolve()}"
    found = app.storage.tab.get(key)
    if found is None:
        found = app.storage.tab[key] = Workspace(root)
    return found


def mark_unsaved(unsaved: bool) -> None:
    """Tell the browser whether closing the tab would lose changes."""
    change = "setItem('tkUnsaved','1')" if unsaved else "removeItem('tkUnsaved')"
    ui.run_javascript(f"sessionStorage.{change}")


class Problems:
    """Runs ``Workspace.problems`` in a worker thread after changes.

    One check runs at a time; an answer that a newer change has passed is dropped.
    ``found`` is called with the latest answer, ``failed`` when the check itself broke.
    """

    def __init__(
        self,
        workspace: Workspace,
        parent: ui.element,
        found: Callable[[list[EditorProblem]], None],
        failed: Callable[[str], None],
    ) -> None:
        self._workspace, self._parent = workspace, parent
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
                    problems = await run.io_bound(self._workspace.problems)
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
