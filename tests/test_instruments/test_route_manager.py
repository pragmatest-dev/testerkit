"""Tests for RouteManager lifecycle, conflict detection, and locking."""

import warnings

import pytest

from testerkit.config_errors import ConfigWarning
from testerkit.instruments.locks import orphaned_keys
from testerkit.instruments.route_manager import (
    RouteConflictError,
    RouteManager,
    RouteNotClosedError,
)
from testerkit.models.test_config import FixtureConnection, SwitchRoute


class FakeSwitch:
    """Minimal SwitchDriver implementation for testing."""

    def __init__(self):
        self.closed: list[list[str]] = []
        self.opened: list[list[str]] = []
        self.all_opened = False

    def close_channels(self, channels: list[str]) -> None:
        self.closed.append(channels)

    def open_channels(self, channels: list[str]) -> None:
        self.opened.append(channels)

    def open_all(self) -> None:
        self.all_opened = True


class FakeInstrument:
    """Minimal instrument for testing."""

    def __init__(self, resource: str = "GPIB::16::INSTR"):
        self.resource = resource

    def measure_voltage(self) -> float:
        return 3.3


def _make_connections(**overrides):
    """Build fixture connections with routes for testing."""
    defaults = {
        "vout_measure": FixtureConnection(
            name="vout_measure",
            instrument_role="dmm",
            instrument_channel="1",
            uut_pin="VOUT",
            route=SwitchRoute(switch_role="matrix", channels=["r0c0"]),
        ),
    }
    defaults.update(overrides)
    return defaults


def _make_manager(connections=None, instruments=None, **kwargs):
    connections = connections or _make_connections()
    instruments = instruments or {
        "dmm": FakeInstrument(),
        "matrix": FakeSwitch(),
    }
    return RouteManager(connections=connections, instruments=instruments, **kwargs)


@pytest.fixture(autouse=True)
def _use_tmp_lock_dir(tmp_path, monkeypatch):
    """Redirect lock dir to tmp_path for test isolation."""
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path / "testerkit_home"))


class TestHasRoutes:
    def test_has_routes_true(self):
        rm = _make_manager()
        assert rm.has_routes is True

    def test_has_routes_false(self):
        connections = {
            "vout": FixtureConnection(name="vout", instrument_role="dmm", uut_pin="VOUT"),
        }
        rm = _make_manager(connections=connections)
        assert rm.has_routes is False


class TestActivateDeactivate:
    def test_activate_closes_channels(self):
        switch = FakeSwitch()
        rm = _make_manager(instruments={"dmm": FakeInstrument(), "matrix": switch})
        rm.close("vout_measure")

        assert switch.closed == [["r0c0"]]
        assert "vout_measure" in rm.closed_routes

    def test_activate_noop_if_already_active(self):
        switch = FakeSwitch()
        rm = _make_manager(instruments={"dmm": FakeInstrument(), "matrix": switch})
        rm.close("vout_measure")
        rm.close("vout_measure")

        assert len(switch.closed) == 1  # Only one close call

    def test_deactivate_opens_channels(self):
        switch = FakeSwitch()
        rm = _make_manager(instruments={"dmm": FakeInstrument(), "matrix": switch})
        rm.close("vout_measure")
        rm.open("vout_measure")

        assert switch.opened == [["r0c0"]]
        assert "vout_measure" not in rm.closed_routes

    def test_deactivate_noop_if_not_active(self):
        switch = FakeSwitch()
        rm = _make_manager(instruments={"dmm": FakeInstrument(), "matrix": switch})
        rm.open("vout_measure")  # No error
        assert switch.opened == []

    def test_deactivate_all(self):
        switch = FakeSwitch()
        connections = _make_connections(
            iout_measure=FixtureConnection(
                name="iout_measure",
                instrument_role="dmm",
                instrument_channel="2",
                uut_pin="IOUT",
                route=SwitchRoute(switch_role="matrix", channels=["r1c0"]),
            ),
        )
        rm = _make_manager(
            connections=connections,
            instruments={"dmm": FakeInstrument(), "matrix": switch},
        )
        rm.close("vout_measure")
        rm.close("iout_measure")
        rm.open_all()

        assert "vout_measure" not in rm.closed_routes
        assert "iout_measure" not in rm.closed_routes
        assert len(switch.opened) == 2

    def test_activate_nonexistent_connection_raises(self):
        rm = _make_manager()
        with pytest.raises(KeyError, match="not found"):
            rm.close("nonexistent")

    def test_activate_connection_without_route_raises(self):
        connections = {
            "direct": FixtureConnection(name="direct", instrument_role="dmm", uut_pin="VIN"),
        }
        rm = _make_manager(connections=connections)
        with pytest.raises(KeyError, match="no switch route"):
            rm.close("direct")

    def test_activate_missing_switch_raises(self):
        rm = _make_manager(instruments={"dmm": FakeInstrument()})  # No matrix
        with pytest.raises(KeyError, match="not found"):
            rm.close("vout_measure")

    def test_activate_non_switch_driver_raises(self):
        rm = _make_manager(
            instruments={"dmm": FakeInstrument(), "matrix": FakeInstrument()},
        )
        with pytest.raises(TypeError, match="SwitchDriver"):
            rm.close("vout_measure")


class TestConflictDetection:
    def test_channel_overlap_raises(self):
        """Two connections sharing the same switch channel can't be simultaneous."""
        connections = {
            "conn_a": FixtureConnection(
                name="conn_a",
                instrument_role="dmm",
                instrument_channel="1",
                uut_pin="A",
                route=SwitchRoute(switch_role="matrix", channels=["r0c0"]),
            ),
            "conn_b": FixtureConnection(
                name="conn_b",
                instrument_role="psu",
                instrument_channel="1",
                uut_pin="B",
                route=SwitchRoute(switch_role="matrix", channels=["r0c0"]),
            ),
        }
        switch = FakeSwitch()
        instruments = {
            "dmm": FakeInstrument(),
            "psu": FakeInstrument(),
            "matrix": switch,
        }
        rm = _make_manager(connections=connections, instruments=instruments)

        rm.close("conn_a")
        with pytest.raises(RouteConflictError, match="r0c0"):
            rm.close("conn_b")

    def test_instrument_channel_conflict_raises(self):
        """Two connections targeting same instrument+channel can't be simultaneous."""
        connections = {
            "conn_a": FixtureConnection(
                name="conn_a",
                instrument_role="dmm",
                instrument_channel="1",
                uut_pin="A",
                route=SwitchRoute(switch_role="matrix", channels=["r0c0"]),
            ),
            "conn_b": FixtureConnection(
                name="conn_b",
                instrument_role="dmm",
                instrument_channel="1",
                uut_pin="B",
                route=SwitchRoute(switch_role="matrix", channels=["r1c0"]),
            ),
        }
        switch = FakeSwitch()
        instruments = {"dmm": FakeInstrument(), "matrix": switch}
        rm = _make_manager(connections=connections, instruments=instruments)

        rm.close("conn_a")
        with pytest.raises(RouteConflictError, match="instrument channel"):
            rm.close("conn_b")

    def test_non_conflicting_simultaneous(self):
        """Different channels on different instruments can be simultaneous."""
        connections = {
            "conn_a": FixtureConnection(
                name="conn_a",
                instrument_role="dmm",
                instrument_channel="1",
                uut_pin="A",
                route=SwitchRoute(switch_role="matrix", channels=["r0c0"]),
            ),
            "conn_b": FixtureConnection(
                name="conn_b",
                instrument_role="dmm",
                instrument_channel="2",
                uut_pin="B",
                route=SwitchRoute(switch_role="matrix", channels=["r1c0"]),
            ),
        }
        switch = FakeSwitch()
        instruments = {"dmm": FakeInstrument(), "matrix": switch}
        rm = _make_manager(connections=connections, instruments=instruments)

        rm.close("conn_a")
        rm.close("conn_b")  # Should not raise

        assert len(rm.closed_routes) == 2


class TestForPin:
    def test_context_manager_activates_and_deactivates(self):
        switch = FakeSwitch()
        rm = _make_manager(instruments={"dmm": FakeInstrument(), "matrix": switch})

        with rm.for_pin("VOUT"):
            assert "vout_measure" in rm.closed_routes

        assert "vout_measure" not in rm.closed_routes
        assert switch.closed == [["r0c0"]]
        assert switch.opened == [["r0c0"]]

    def test_unknown_pin_raises(self):
        rm = _make_manager()
        with pytest.raises(KeyError, match="No routed fixture connection"):
            with rm.for_pin("NONEXISTENT"):
                pass

    def test_context_manager_deactivates_on_exception(self):
        switch = FakeSwitch()
        rm = _make_manager(instruments={"dmm": FakeInstrument(), "matrix": switch})

        with pytest.raises(ValueError, match="test error"):
            with rm.for_pin("VOUT"):
                raise ValueError("test error")

        assert "vout_measure" not in rm.closed_routes
        assert switch.opened == [["r0c0"]]


class TestSettling:
    def test_settling_time(self, monkeypatch):
        """Verify settling delay is applied."""
        sleep_calls: list[float] = []
        monkeypatch.setattr("testerkit.instruments.route_manager.time.sleep", sleep_calls.append)

        connections = {
            "vout": FixtureConnection(
                name="vout",
                instrument_role="dmm",
                uut_pin="VOUT",
                route=SwitchRoute(switch_role="matrix", channels=["r0c0"], settling_seconds=0.05),
            ),
        }
        switch = FakeSwitch()
        rm = _make_manager(
            connections=connections,
            instruments={"dmm": FakeInstrument(), "matrix": switch},
        )
        rm.close("vout")

        assert len(sleep_calls) == 1
        assert abs(sleep_calls[0] - 0.05) < 1e-9

    def test_a_stop_during_the_settling_opens_the_relays(self, monkeypatch):
        """A run stopped in the wait left them closed: cleanup only knew routes that had settled."""

        def stop(_seconds: float) -> None:
            raise KeyboardInterrupt

        monkeypatch.setattr("time.sleep", stop)
        switch = FakeSwitch()
        route = SwitchRoute(switch_role="matrix", channels=["r0c0"], settling_seconds=0.05)
        connection = FixtureConnection(
            name="vout_measure", instrument_role="dmm", uut_pin="VOUT", route=route
        )
        rm = _make_manager(
            {"vout_measure": connection}, {"dmm": FakeInstrument(), "matrix": switch}
        )

        with pytest.raises(KeyboardInterrupt):
            rm.close("vout_measure")

        assert switch.closed == [["r0c0"]]
        assert switch.opened == [["r0c0"]]
        assert rm.closed_routes == {}
        monkeypatch.setattr("time.sleep", lambda _seconds: None)
        rm.close("vout_measure")  # its channel and its instrument are free again
        assert "vout_measure" in rm.closed_routes

    def test_no_settling_when_zero(self, monkeypatch):
        sleep_calls: list[float] = []
        monkeypatch.setattr("testerkit.instruments.route_manager.time.sleep", sleep_calls.append)

        rm = _make_manager()
        rm.close("vout_measure")

        assert len(sleep_calls) == 0


class _FailingSwitch(FakeSwitch):
    def __init__(self, *, open_fails: bool = False) -> None:
        super().__init__()
        self.open_fails = open_fails

    def close_channels(self, channels: list[str]) -> None:
        raise OSError("close fault")

    def open_channels(self, channels: list[str]) -> None:
        super().open_channels(channels)
        if self.open_fails:
            raise OSError("open fault")


@pytest.mark.parametrize("resource", [None, "SIM::fail"])
@pytest.mark.parametrize("open_fails", [False, True])
def test_a_close_that_raises_is_opened_once(resource: str | None, open_fails: bool) -> None:
    switch = _FailingSwitch(open_fails=open_fails)
    resources = {"matrix": f"{resource}-{open_fails}"} if resource else {}
    rm = _make_manager(
        instruments={"dmm": FakeInstrument(), "matrix": switch},
        switch_resource_names=resources,
    )

    with pytest.raises(OSError, match="close fault") as error:
        rm.close("vout_measure")

    assert switch.opened == [["r0c0"]]
    assert rm.closed_routes == {}
    notes = getattr(error.value, "__notes__", [])
    assert any("may still be closed" in note for note in notes) is open_fails
    if resource:  # the holder details are kept only when the relay may still be closed
        assert bool(orphaned_keys(f"{resources['matrix']}#ch#")) is open_fails


def test_a_block_inside_another_for_the_same_pin_leaves_the_route_closed() -> None:
    switch = FakeSwitch()
    rm = _make_manager(instruments={"dmm": FakeInstrument(), "matrix": switch})

    with rm.for_pin("VOUT"):
        with rm.for_pin("VOUT"):
            pass
        assert switch.opened == []
        rm.require_closed("vout_measure")

    assert switch.opened == [["r0c0"]]


class _StuckSwitch(FakeSwitch):
    """Fails to open the channels in ``stuck``."""

    def __init__(self) -> None:
        super().__init__()
        self.stuck: set[str] = set()

    def open_channels(self, channels: list[str]) -> None:
        if self.stuck & set(channels):
            raise OSError("relay stuck")
        super().open_channels(channels)


def _two_routes() -> dict:
    return _make_connections(
        vin_measure=FixtureConnection(
            name="vin_measure",
            instrument_role="dmm",
            instrument_channel="2",
            uut_pin="VIN",
            route=SwitchRoute(switch_role="matrix", channels=["r1c0"]),
        )
    )


def _two_route_manager(switch: FakeSwitch, resource: str | None) -> RouteManager:
    return _make_manager(
        connections=_two_routes(),
        instruments={"dmm": FakeInstrument(), "matrix": switch},
        switch_resource_names={"matrix": resource} if resource else {},
    )


@pytest.mark.parametrize("resource", [None, "SIM::stuck"])
def test_no_route_closes_beside_a_channel_that_could_not_be_opened(resource: str | None) -> None:
    switch = _StuckSwitch()
    rm = _two_route_manager(switch, resource)
    rm.close("vout_measure")
    switch.stuck = {"r0c0"}
    with pytest.raises(OSError, match="relay stuck"):
        rm.open("vout_measure")

    with pytest.raises(RouteConflictError, match="r0c0"):
        rm.close("vin_measure")
    assert switch.closed == [["r0c0"]]

    switch.stuck = set()
    rm.close("vin_measure")
    assert switch.opened == [["r0c0"]]
    assert switch.closed == [["r0c0"], ["r1c0"]]
    rm.open_all()


@pytest.mark.parametrize("resource", [None, "SIM::held"])
def test_a_closed_route_stays_closed_when_another_closes(resource: str | None) -> None:
    switch = _StuckSwitch()
    rm = _two_route_manager(switch, resource)
    rm.close("vout_measure")
    rm.close("vin_measure")
    assert switch.opened == []
    rm.open_all()


def test_a_failed_close_forgets_that_the_channels_were_closed() -> None:
    rm = _make_manager(instruments={"dmm": FakeInstrument(), "matrix": _FailingSwitch()})
    rm._records.closed("matrix", ["r0c0"])

    with pytest.raises(OSError):
        rm.close("vout_measure")

    with pytest.raises(RouteNotClosedError):
        rm.require_closed("vout_measure")


def test_a_route_closed_after_an_unknown_call_is_known_again() -> None:
    rm = _make_manager()
    rm._records.begin_test(["matrix"])
    rm._records.before_call("matrix", "idn")
    rm.close("vout_measure")
    with warnings.catch_warnings(record=True) as seen:  # a correct block says nothing
        warnings.simplefilter("always")
        rm.require_closed("vout_measure")
    assert seen == []

    rm._records.before_call("matrix", "write")  # it may have opened anything
    with pytest.warns(ConfigWarning, match="can't check the route"):
        rm.require_closed("vout_measure")
    rm.open_all()


def test_an_unknown_call_of_an_earlier_test_does_not_excuse_a_later_one() -> None:
    rm = _make_manager()
    rm._records.begin_test(["matrix"])
    rm._records.before_call("matrix", "idn")
    rm.begin_test(set())  # the next test takes no switch
    rm._records.before_call("matrix", "close_channels")  # its block, as routes make it
    rm._records.before_call("matrix", "open_channels")
    with pytest.raises(RouteNotClosedError):
        rm.require_closed("vout_measure")


@pytest.mark.parametrize("argument", [["r0c0"], "r0c0"])
def test_channels_named_to_the_switch_are_forgotten_before_it_answers(argument: object) -> None:
    rm = _make_manager()
    rm._records.closed("matrix", ["r0c0"])

    rm._records.before_call("matrix", "open_channels", (argument,), {})  # which then raises

    with pytest.raises(RouteNotClosedError):
        rm.require_closed("vout_measure")
