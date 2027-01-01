"""Tests for InstrumentProxy."""

from __future__ import annotations

from typing import cast
from uuid import uuid4

from testerkit.data.event_log import EventLog
from testerkit.instruments.observer import InstrumentEventBuilder
from testerkit.instruments.observers.generic import GenericObserver
from testerkit.instruments.observers.pymeasure import PyMeasureObserver
from testerkit.instruments.proxy import InstrumentProxy


class FakeDriver:
    """Minimal driver for proxy tests."""

    def __init__(self) -> None:
        self.voltage = 0.0
        self._connected = False

    def connect(self) -> None:
        self._connected = True

    def disconnect(self) -> None:
        self._connected = False

    def measure_dc_voltage(self) -> float:
        return 3.3

    def set_voltage(self, value: float) -> None:
        self.voltage = value

    def configure_range(self, *, auto: bool = True) -> None:
        pass

    def enable_output(self) -> None:
        pass


class CollectingLog:
    """Minimal stand-in for EventLog that collects emitted events."""

    def __init__(self) -> None:
        self.events: list = []

    def emit(self, event) -> None:  # noqa: ANN001
        self.events.append(event)


def _make_proxy(driver=None) -> tuple[InstrumentProxy, CollectingLog]:  # noqa: ANN001
    log = CollectingLog()
    session_id = uuid4()
    run_id = uuid4()
    d = driver or FakeDriver()
    emitter = InstrumentEventBuilder(
        event_log=cast(EventLog, log),
        session_id=session_id,
        role="dmm",  # type: ignore[arg-type]
        run_id=run_id,
    )
    observer = GenericObserver(type(d), "dmm", emitter)
    proxy = InstrumentProxy(d, "dmm", observer)
    return proxy, log


class TestACallRecordsNothing:
    """A driver call or property is passed through and recorded nowhere (Y438)."""

    def test_methods(self):
        driver = FakeDriver()
        proxy, log = _make_proxy(driver)

        assert proxy.measure_dc_voltage() == 3.3
        proxy.set_voltage(5.0)
        proxy.configure_range(auto=True)
        proxy.enable_output()
        proxy.connect()

        assert (driver.voltage, driver._connected, log.events) == (5.0, True, [])

    def test_properties(self):
        proxy, log = _make_property_proxy()

        assert (proxy.voltage, proxy.current) == (3.3, 0.001)
        proxy.voltage = 5.0

        assert (proxy.voltage, log.events) == (5.0, [])


# --- Property/descriptor-based proxy tests (PyMeasureObserver) ---


class PropertyDriver:
    """Driver with properties instead of prefixed methods."""

    _voltage: float = 3.3
    _current: float = 0.001

    @property
    def voltage(self) -> float:
        return self._voltage

    @voltage.setter
    def voltage(self, v: float) -> None:
        self._voltage = v

    @property
    def current(self) -> float:
        return self._current


def _make_property_proxy() -> tuple[InstrumentProxy, CollectingLog]:
    log = CollectingLog()
    session_id = uuid4()
    emitter = InstrumentEventBuilder(
        event_log=cast(EventLog, log),
        session_id=session_id,
        role="dmm",  # type: ignore[arg-type]
    )
    observer = PyMeasureObserver(PropertyDriver, "dmm", emitter)
    proxy = InstrumentProxy(PropertyDriver(), "dmm", observer)
    return proxy, log
