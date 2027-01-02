"""NI-DAQmx observer for task-based data acquisition.

nidaqmx uses a Task-based API: configure channels, start, read/write, stop.
"""

from __future__ import annotations

from typing import Any

from testerkit.instruments.observer import DriverObserver, InstrumentEventBuilder
from testerkit.instruments.observers.generic import GenericObserver


class DaqmxObserver(DriverObserver):
    """Task-based DAQ classification for nidaqmx."""

    driver_libraries = ["nidaqmx"]

    _silent_methods = frozenset({"start", "stop", "close", "wait_until_done"})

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

        if name == "read":
            self.emit.read(f"{self.role}.data", result, method=name)
            return

        self._generic.on_call(name, args, kwargs, result)
