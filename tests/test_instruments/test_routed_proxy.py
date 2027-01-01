"""RoutedProxy asks the route manager before a call reaches the instrument; it moves no relay."""

from unittest.mock import MagicMock

import pytest

from testerkit.instruments.routed_proxy import RoutedProxy


class _Meter:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.range = 10

    def measure_voltage(self) -> float:
        self.calls.append("measure")
        return 3.3

    @property
    def reading(self) -> float:
        self.calls.append("reading")
        return 1.0


def _make_proxy():
    instrument, route_manager = _Meter(), MagicMock()
    return RoutedProxy(instrument, "vout", route_manager), instrument, route_manager


def test_a_refused_call_does_not_reach_the_instrument():
    proxy, instrument, rm = _make_proxy()
    rm.require_closed.side_effect = RuntimeError("open")

    for use in (proxy.measure_voltage, lambda: proxy.reading, lambda: proxy.range):
        with pytest.raises(RuntimeError, match="open"):
            use()
    with pytest.raises(RuntimeError, match="open"):
        proxy.range = 1

    assert (instrument.calls, instrument.range) == ([], 10)
    assert not rm.close.called


def test_every_call_is_asked_also_of_a_method_kept_from_before():
    proxy, _, rm = _make_proxy()
    measure = proxy.measure_voltage
    assert not rm.require_closed.called  # looking a method up does nothing to the instrument

    assert (measure(), measure()) == (3.3, 3.3)
    assert rm.require_closed.call_count == 2


def test_a_property_is_written_through():
    proxy, instrument, _ = _make_proxy()
    proxy.range = 1
    assert instrument.range == 1


def test_a_shared_instrument_is_resolved_and_a_missing_one_is_said():
    instrument, rm = _Meter(), MagicMock()
    assert RoutedProxy(None, "vout", rm, resolver=lambda: instrument).measure_voltage() == 3.3
    with pytest.raises(ValueError, match="could not resolve"):
        RoutedProxy(None, "vout", rm).measure_voltage()
