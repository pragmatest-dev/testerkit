"""NI modular instrument observer for niscope, nidcpower, nidmm, nifgen, etc.

Session-based API: ``session.read()``, ``session.measure()``,
``session.configure_*()``, ``session.commit()``.
"""

from __future__ import annotations

from typing import Any

from testerkit.instruments.observer import DriverObserver, InstrumentEventBuilder
from testerkit.instruments.observers.generic import GenericObserver

_READ_METHODS = frozenset(
    {
        "read",
        "read_waveform",
        "fetch",
        "fetch_waveform",
        "fetch_multiple_waveform",
        "measure",
    }
)


class NiModularObserver(DriverObserver):
    """Session-based classification for NI modular instruments."""

    driver_libraries = ["ni_modular"]

    _silent_methods = frozenset({"initiate", "close", "reset"})

    def __init__(
        self,
        driver_class: type,
        role: str,
        emit: InstrumentEventBuilder,
        driver_instance: Any = None,
    ) -> None:
        super().__init__(driver_class, role, emit, driver_instance)
        self._generic = GenericObserver(driver_class, role, emit)

    def on_call(
        self,
        name: str,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        result: Any,
    ) -> None:
        if self._should_skip(name):
            return

        if name in _READ_METHODS:
            self.emit.read(f"{self.role}.{name}", result, method=name)
            return

        self._generic.on_call(name, args, kwargs, result)
