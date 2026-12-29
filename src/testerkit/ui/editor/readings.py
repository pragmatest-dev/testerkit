"""Past readings in an editor: what every kind of editor that shows them shares."""

from __future__ import annotations

import logging
from collections.abc import Callable

from testerkit.config_errors import ConfigError
from testerkit.data._flight_errors import FlightQueryError
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.event_store import EventStore
from testerkit.models.names_and_units import project_names_and_units, resolve_unit
from testerkit.ui.shared.components import subscribe_with_refresh
from testerkit.ui.shared.event_binding import unsubscribe_when_page_closes

logger = logging.getLogger(__name__)

ALL = 100_000  # an answer this long may have left newer readings out


def watch_runs(refresh: Callable[[], None]) -> None:
    """Call ``refresh`` on this page whenever a run has ended, while the page is open.

    The event is ``run.materialized``: ``run.ended`` comes before the index holds the run.
    """
    try:
        store = EventStore.get_shared(resolve_data_dir())
        stop = subscribe_with_refresh(store, ["run.materialized"], refresh)
    except (ConfigError, FlightQueryError, OSError, RuntimeError) as exc:
        logger.warning("Live updates unavailable: %s", exc)
        return
    unsubscribe_when_page_closes(stop)


def converted(values: list[float], unit: str, shown: str) -> list[float]:
    """``values`` in ``unit`` as numbers of ``shown``; none when the two do not compare."""
    if unit == shown or not unit:
        return values
    names = project_names_and_units()
    try:
        recorded, wanted = resolve_unit(unit, names), resolve_unit(shown, names)
    except ConfigError:
        return []
    if recorded.base != wanted.base:
        return []
    factor = 10.0 ** (recorded.exponent - wanted.exponent)
    return [float(f"{value * factor:.12g}") for value in values]
