"""Tests for SwitchRoute model and FixtureConnection.route field."""

import pytest
from pydantic import ValidationError

from testerkit.models.test_config import FixtureConnection, SwitchRoute


class TestSwitchRoute:
    def test_minimal(self):
        route = SwitchRoute(switch_role="matrix", channels=["r0c0"])
        assert route.switch_role == "matrix"
        assert route.channels == ["r0c0"]
        assert route.settling_seconds == 0

    def test_with_settling(self):
        route = SwitchRoute(switch_role="matrix", channels=["r0c0"], settling_seconds=0.0105)
        assert route.settling_seconds == 0.0105

    def test_multiple_channels(self):
        route = SwitchRoute(switch_role="relay_board", channels=["ch1", "ch2", "ch3"])
        assert len(route.channels) == 3

    def test_empty_channels_refused(self):
        with pytest.raises(ValidationError, match="closes no channel"):
            SwitchRoute(switch_role="matrix", channels=[])

    def test_missing_switch_role_raises(self):
        with pytest.raises(ValidationError):
            SwitchRoute(channels=["r0c0"])  # type: ignore[call-arg]

    def test_missing_channels_raises(self):
        with pytest.raises(ValidationError):
            SwitchRoute(switch_role="matrix")  # type: ignore[call-arg]

    def test_old_switch_key_errors_with_the_new_name(self):
        with pytest.raises(ValidationError, match="`switch` is no longer a key here") as info:
            SwitchRoute.model_validate({"switch": "matrix", "channels": ["r0c0"]})
        assert "`switch_role:`" in str(info.value)


class TestFixtureConnectionWithRoute:
    def test_no_route_default(self):
        conn = FixtureConnection(instrument_role="dmm")
        assert conn.route is None

    def test_with_route(self):
        conn = FixtureConnection(
            instrument_role="dmm",
            instrument_channel="1",
            uut_pin="VOUT",
            route=SwitchRoute(switch_role="matrix", channels=["r0c0"], settling_seconds=0.005),
        )
        assert conn.route is not None
        assert conn.route.switch_role == "matrix"
        assert conn.route.channels == ["r0c0"]
        assert conn.route.settling_seconds == 0.005

    def test_round_trip_dict(self):
        conn = FixtureConnection(
            instrument_role="dmm",
            uut_pin="VOUT",
            route=SwitchRoute(switch_role="matrix", channels=["r0c0"]),
        )
        data = conn.model_dump()
        restored = FixtureConnection.model_validate(data)
        assert restored.route is not None
        assert restored.route.switch_role == "matrix"
        assert restored.route.channels == ["r0c0"]

    def test_from_dict_with_route(self):
        data = {
            "instrument_role": "dmm",
            "uut_pin": "VOUT",
            "route": {
                "switch_role": "matrix",
                "channels": ["r0c0", "r0c1"],
                "settling_seconds": 0.01,
            },
        }
        conn = FixtureConnection.model_validate(data)
        assert conn.route is not None
        assert conn.route.settling_seconds == 0.01
