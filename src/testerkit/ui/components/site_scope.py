"""Which site's activity a live panel shows, for a launch that has several sites."""

from __future__ import annotations

from collections.abc import Callable


class SiteScope:
    """Maps each event to its site and filters by the site chosen on the page.

    Every site of a launch runs under its own run, so an event's run says which site it
    belongs to; an event with no run (the session's own) has no site. The live panels ask
    :meth:`site_of` for their Site column and :meth:`shows` for the filter, and redraw when
    :meth:`changed` fires (the filter moved, or a run's site became known).
    """

    def __init__(self, site_of_run: Callable[[str | None], str]) -> None:
        self._site_of_run = site_of_run
        self.selected = ""  # "" shows every site
        self._listeners: list[Callable[[], None]] = []

    def site_of(self, evt: dict) -> str:
        """The site of *evt*: its run's site, or ``""`` for a session-level event."""
        return self._site_of_run(evt.get("run_id"))

    def shows(self, evt: dict) -> bool:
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
