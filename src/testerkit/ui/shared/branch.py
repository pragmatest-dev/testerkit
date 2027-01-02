"""The git branch in the header, and whether the tab's unsaved changes were started on another."""

from __future__ import annotations

from collections.abc import Callable, MutableMapping
from typing import Any
from weakref import WeakKeyDictionary

from nicegui import Client, app, context, run, ui

from testerkit.api.runner import served_project_root
from testerkit.execution._git import get_git_checkout

_STARTED = "tk_started_on"
_ICON = (
    '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" '
    'stroke-width="1.5" aria-hidden="true"><circle cx="4.5" cy="3.5" r="1.8"/>'
    '<circle cx="4.5" cy="12.5" r="1.8"/><circle cx="11.5" cy="5" r="1.8"/>'
    '<path d="M4.5 5.3v5.4M11.5 6.8c0 2.7-3.5 2.4-6.4 4"/></svg>'
)


def checked_out() -> str | None:
    """What git has checked out in the served project; ``None`` without git."""
    return get_git_checkout(served_project_root())


class BranchLabel:
    """The branch's name in the header: shown only, switching stays with git."""

    _last: str | None = None  # what the page before showed, so the name does not pop in

    def __init__(self) -> None:
        self.now = BranchLabel._last
        self.on_change: list[Callable[[], None]] = []
        with ui.element("div").classes("testerkit-branch") as self.element:
            ui.html(_ICON, sanitize=False)
            self._name = ui.label().classes("testerkit-branch-name")
        _labels[context.client] = self
        self._show(None)

    async def look(self) -> None:
        """Ask git again; tell the page when the branch is another one."""
        now = await run.io_bound(checked_out) or self.now  # git gave no answer: as it was
        if self.element.is_deleted:
            return
        changed = now != self.now
        self.now = BranchLabel._last = now
        self.draw()
        if changed:
            for tell in self.on_change:
                tell()

    def draw(self) -> None:
        """Show the branch, amber when the unsaved changes were started on another."""
        kept = _tab()
        if kept.get(_STARTED) == "" and self.now:  # not known yet when they were started
            kept[_STARTED] = self.now
        self._show(self.moved())

    def moved(self) -> tuple[str, str] | None:
        """The branch the tab's unsaved changes were started on and the one there is now;
        ``None`` when they are the same, or git cannot say."""
        started = _tab().get(_STARTED)
        return (started, self.now) if started and self.now and started != self.now else None

    def _show(self, other: tuple[str, str] | None) -> None:
        self._name.set_text(self.now or "")
        self.element.set_visibility(bool(self.now))
        if other:
            self.element.classes(add="testerkit-branch-moved")
        else:
            self.element.classes(remove="testerkit-branch-moved")
        said = f"{self.now}: your unsaved changes were started on {other[0]}" if other else self.now
        if self.element.props.get("title") != said:
            self.element.props["title"] = said or ""


_labels: WeakKeyDictionary[Client, BranchLabel] = WeakKeyDictionary()


def label() -> BranchLabel | None:
    """The branch label of the page being built or answered."""
    return _labels.get(context.client)


def _tab() -> MutableMapping[str, Any]:
    """What is kept for the browser tab; nothing once its connection is gone."""
    return app.storage.tab if context.client.has_socket_connection else {}


def note_unsaved(unsaved: bool) -> None:
    """Remember the branch the page showed when the tab's unsaved changes were started; forget
    it once there are none."""
    kept, here = _tab(), label()
    if unsaved:
        kept.setdefault(_STARTED, (here and here.now) or "")
    else:
        kept.pop(_STARTED, None)
    if here:
        here.draw()
