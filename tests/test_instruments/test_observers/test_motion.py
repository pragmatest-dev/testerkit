"""Tests for MotionObserver."""

from __future__ import annotations

from testerkit.data.events import ChannelStarted
from testerkit.instruments.observers.motion import MotionObserver

from .conftest import make_observer


class PositionDriver:
    @property
    def position(self) -> float:
        return 0.0

    @position.setter
    def position(self, v: float) -> None:
        pass


class TestMotionMove:
    def test_get_position(self):
        obs, log = make_observer(MotionObserver, role="stage")
        obs.on_call("get_position", (), {}, 5.0)
        assert len(log.events) == 1
        assert isinstance(log.events[0], ChannelStarted)
        assert log.events[0].channel_id == "stage.position"


class TestMotionSilent:
    def test_wait_move(self):
        obs, log = make_observer(MotionObserver, role="stage")
        obs.on_call("wait_move", (), {}, None)
        assert len(log.events) == 0

    def test_stop(self):
        obs, log = make_observer(MotionObserver, role="stage")
        obs.on_call("stop", (), {}, None)
        assert len(log.events) == 0


class TestMotionDescriptors:
    def test_position_getattr(self):
        obs, log = make_observer(MotionObserver, driver_class=PositionDriver, role="stage")
        obs.on_getattr("position", 5.0)
        assert len(log.events) == 1
        assert isinstance(log.events[0], ChannelStarted)
        assert log.events[0].channel_id == "stage.position"
