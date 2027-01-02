"""Tests for TektronixObserver."""

from __future__ import annotations

from testerkit.data.events import ChannelStarted
from testerkit.instruments.observers.tektronix import TektronixObserver

from .conftest import make_observer


class DescriptorDriver:
    @property
    def bandwidth(self) -> float:
        return 100e6

    @bandwidth.setter
    def bandwidth(self, v: float) -> None:
        pass


class TestTektronixDescriptors:
    def test_getattr_emits_read(self):
        obs, log = make_observer(TektronixObserver, driver_class=DescriptorDriver, role="scope")
        obs.on_getattr("bandwidth", 100e6)
        assert len(log.events) == 1
        assert isinstance(log.events[0], ChannelStarted)
        assert log.events[0].channel_id == "scope.bandwidth"


class TestTektronixScpi:
    def test_query_parses_scpi(self):
        obs, log = make_observer(TektronixObserver, role="scope")
        obs.on_call("query", ("MEAS:FREQ?",), {}, "1000")
        assert len(log.events) == 1
        assert isinstance(log.events[0], ChannelStarted)
        assert log.events[0].channel_id == "scope.meas_freq"


class TestTektronixFallback:
    def test_prefix_fallback(self):
        obs, log = make_observer(TektronixObserver, role="scope")
        obs.on_call("measure_frequency", (), {}, 1000)
        assert len(log.events) == 1
        assert isinstance(log.events[0], ChannelStarted)
