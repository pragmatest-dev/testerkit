"""Which site's activity a live panel shows, for a launch that has several sites."""

from collections.abc import Callable
from typing import Any


class SiteScope:
    """Maps each event to its site and filters by the site chosen on the page.

    A stream's events name their site (a multi-site launch's channels carry it); any other
    event belongs to its run, and every site of a launch runs under its own run, so the run
    says which site it is; an event with no run (the session's own) has no site. The live panels ask
    :meth:`site_of` for their Site column and :meth:`shows` for the filter, and redraw when
    :meth:`changed` fires (the filter moved, or a run's site became known).
    """

    def __init__(self, site_of_run: Callable[[str | None], str]) -> None:
        self._site_of_run = site_of_run
        self.selected = ""  # "" shows every site
        self._listeners: list[Callable[[], None]] = []

    def site_of(self, evt: dict[str, Any]) -> str:
        """The site of *evt*: the one it names, else its run's site, else ``""`` (a
        session-level event)."""
        return evt.get("site") or self._site_of_run(evt.get("run_id"))

    def shows(self, evt: dict[str, Any]) -> bool:
        """Whether *evt* passes the site filter."""
        return not self.selected or self.site_of(evt) == self.selected

    def on_change(self, listener: Callable[[], None]) -> None:
        """Call *listener* when the filter or the run → site map changes."""
        self._listeners.append(listener)

    def select(self, site: str) -> None:
        """Show only *site* (``""`` shows every site)."""
        self.selected = site
        self.changed()

    def changed(self) -> None:
        """Tell the panels to redraw."""
        for listener in self._listeners:
            listener()
