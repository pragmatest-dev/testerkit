"""Motion controller observer for thorlabs_apt, zaber-motion, pipython, pylablib.

Motion controllers share a common vocabulary: position, velocity, move, home.
"""

from __future__ import annotations

from typing import Any

from testerkit.instruments.observer import InstrumentEventBuilder
from testerkit.instruments.observers.descriptor import DescriptorObserver

_SILENT_METHODS = frozenset({"wait_move", "is_in_motion", "stop"})


class MotionObserver(DescriptorObserver):
    """Motion controller observer with position/velocity awareness."""

    driver_libraries = ["motion"]

    _silent_methods = _SILENT_METHODS

    def __init__(
        self,
        driver_class: type,
        role: str,
        emit: InstrumentEventBuilder,
        driver_instance: Any = None,
    ) -> None:
        super().__init__(driver_class, role, emit, driver_instance)

    def on_call(
        self,
        name: str,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        result: Any,
    ) -> None:
        if self._should_skip(name):
            return

        if name == "get_position":
            self.emit.read(f"{self.role}.position", result, method=name)
            return

        self._fallback_call(name, args, kwargs, result)
