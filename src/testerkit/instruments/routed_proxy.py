"""The instrument of a connection that has a route through a switch.

It never moves a relay. Before each call reaches the instrument it asks the RouteManager
whether the connection's route is closed, which ``routes`` does, and refuses otherwise.
"""

from __future__ import annotations

import functools
import inspect
from typing import Any

_METHODS = (staticmethod, classmethod)


class RoutedProxy:
    """An instrument that is called only while its connection's route is closed.

    Args:
        instrument: The real instrument instance to proxy (or None for shared).
        point_name: Fixture connection name of the route.
        route_manager: RouteManager that says whether the route is closed.
        resolver: Optional callable that returns the instrument instance.
    """

    __slots__ = ("_instrument", "_resolver", "_point_name", "_route_manager")

    def __init__(
        self,
        instrument: Any,
        point_name: str,
        route_manager: Any,
        resolver: Any = None,
    ) -> None:
        object.__setattr__(self, "_instrument", instrument)
        object.__setattr__(self, "_resolver", resolver)
        object.__setattr__(self, "_point_name", point_name)
        object.__setattr__(self, "_route_manager", route_manager)

    def _resolve(self) -> Any:
        """Return the instrument, using resolver if set."""
        resolver = object.__getattribute__(self, "_resolver")
        if resolver is not None:
            return resolver()
        return object.__getattribute__(self, "_instrument")

    def _require_closed(self) -> None:
        rm = object.__getattribute__(self, "_route_manager")
        pn = object.__getattribute__(self, "_point_name")
        if rm is None:
            raise ValueError(f"RoutedProxy for '{pn}' has no route_manager — cannot check route")
        rm.require_closed(pn)

    def _instrument_or_raise(self) -> Any:
        resolved = self._resolve()
        if resolved is None:
            pn = object.__getattribute__(self, "_point_name")
            raise ValueError(
                f"RoutedProxy for '{pn}' could not resolve instrument — "
                f"shared instrument may not be connected"
            )
        return resolved

    def __getattr__(self, name: str) -> Any:
        resolved = self._instrument_or_raise()
        # Looking up a plain method does nothing to the instrument, and it may be kept and
        # called later. Anything else, a property above all, can talk to it at the lookup.
        harmless = _lookup_is_harmless(resolved, name)
        if not harmless:
            self._require_closed()
        attr = getattr(resolved, name)
        if not inspect.isroutine(attr):
            if harmless:
                self._require_closed()
            return attr

        @functools.wraps(attr)
        def call(*args: Any, **kwargs: Any) -> Any:
            self._require_closed()
            return attr(*args, **kwargs)

        return call

    def __setattr__(self, name: str, value: Any) -> None:
        resolved = self._instrument_or_raise()
        self._require_closed()
        setattr(resolved, name, value)

    def __repr__(self) -> str:
        pn = object.__getattribute__(self, "_point_name")
        try:
            inst = self._resolve()
        except (AttributeError, TypeError, RuntimeError, ValueError):
            inst = "<unresolved>"
        return f"<RoutedProxy({pn}) → {inst!r}>"


def _lookup_is_harmless(instrument: Any, name: str) -> bool:
    """True when looking *name* up reaches no instrument: a plain method of the driver under
    TesterKit's own wrappers, or anything of a mock."""
    from testerkit.instruments.proxy import InstrumentProxy  # cycle
    from testerkit.instruments.switch import SwitchGuard

    if type(instrument) is SwitchGuard:
        instrument = instrument._switch
    if type(instrument) is InstrumentProxy:
        signatures = object.__getattribute__(instrument, "_signatures")
        driver = object.__getattribute__(instrument, "_driver")
        if inspect.getattr_static(driver, "_testerkit_stand_in", False):
            return True
        instrument = signatures or driver
    if inspect.getattr_static(instrument, "_testerkit_stand_in", False):
        return True
    found = inspect.getattr_static(instrument, name, None)
    return inspect.isroutine(found) or isinstance(found, _METHODS)
