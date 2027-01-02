"""Tests for DaqmxObserver."""

from __future__ import annotations

from testerkit.data.events import ChannelStarted
from testerkit.instruments.observers.daqmx import DaqmxObserver

from .conftest import make_observer


class TestDaqmxRead:
    def test_read_emits(self):
        obs, log = make_observer(DaqmxObserver, role="daq")
        obs.on_call("read", (), {}, [3.3, 3.4])
        assert len(log.events) == 1
        e = log.events[0]
        assert isinstance(e, ChannelStarted)
        assert e.channel_id == "daq.data"


class TestDaqmxSilent:
    def test_start_silent(self):
        obs, log = make_observer(DaqmxObserver, role="daq")
        obs.on_call("start", (), {}, None)
        assert len(log.events) == 0

    def test_stop_silent(self):
        obs, log = make_observer(DaqmxObserver, role="daq")
        obs.on_call("stop", (), {}, None)
        assert len(log.events) == 0
