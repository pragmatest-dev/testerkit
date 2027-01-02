"""SCPI observer for RsInstrument and easy-scpi typed SCPI wrappers.

These libraries wrap SCPI with typed methods like ``query_float()``,
``write_int()``, carrying type information the raw VisaObserver doesn't have.
"""

from __future__ import annotations

from typing import Any

from testerkit.instruments.observer import DriverObserver, InstrumentEventBuilder
from testerkit.instruments.observers.generic import GenericObserver
from testerkit.instruments.observers.visa import parse_scpi

_QUERY_METHODS = frozenset(
    {
        "query_str",
        "query_float",
        "query_int",
        "query_bool",
        "query_str_with_opc",
        "query_float_with_opc",
        "query_int_with_opc",
        "query_bool_with_opc",
        "query_bin_block",
        "query_bin_or_ascii_float_list",
        "query",
    }
)


class ScpiObserver(DriverObserver):
    """Typed SCPI wrapper classification for RsInstrument / easy-scpi."""

    driver_libraries = ["rsinstrument", "easy_scpi"]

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

        if name in _QUERY_METHODS:
            if args:
                stem, _ = parse_scpi(str(args[0]))
                self.emit.read(f"{self.role}.{stem}", result, method=name)
            return

        self._generic.on_call(name, args, kwargs, result)
