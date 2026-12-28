"""The call to an instrument closes the route of its connection (Y322).

One inner run holds the cases, against a switch that keeps what it has closed and drivers that
read an open input as 0.
"""

from __future__ import annotations

import textwrap
from contextlib import contextmanager
from typing import Any, cast

import pytest

from testerkit.instruments.lifecycle import disconnect
from testerkit.instruments.mocks import Mock
from testerkit.instruments.proxy import InstrumentProxy, set_router
from testerkit.instruments.proxy import testerkit_calls as own_calls
from tests.test_execution.inner_run import run_inner

DRIVERS = """
    CLOSED = set()
    LOG = []


    class Switch:
        def __init__(self, resource=None): ...
        def connect(self): ...
        def disconnect(self): ...

        def close_channels(self, channels):
            CLOSED.update(channels)
            LOG.append(("close", *channels))

        def open_channels(self, channels):
            CLOSED.difference_update(channels)
            LOG.append(("open", *channels))

        def open_all(self):
            CLOSED.clear()
            LOG.append(("open_all",))


    def at(pins):
        seen = [value for channel, value in pins.items() if channel in CLOSED]
        return seen[0] if len(seen) == 1 else 0.0 if not seen else -1.0


    class Dmm:
        def __init__(self, resource=None): ...
        def connect(self): ...
        def disconnect(self): ...

        def measure_voltage(self):
            return at({"101": 3.3, "102": 5.0})

        def read(self):
            return self.measure_voltage()

        def stream(self, callback):
            return callback()

        def hold(self, entered, release):
            entered.set()
            assert release.wait(5)
            return self.measure_voltage()


    class Psu:
        def __init__(self, resource=None): ...

        def read_current(self):
            return at({"201": 0.2})


    class Multi:
        def __init__(self, resource=None): ...

        def read(self, channel="1"):
            return at({"301": 1.0}) if str(channel) == "1" else at({"302": 2.0})

        def identify(self):
            return "multi"


    class Props:
        def __init__(self, resource=None):
            self.label = "stored"

        @property
        def level(self):
            return at({"401": 4.0})

        @level.setter
        def level(self, value):
            LOG.append(("set", value, "401" in CLOSED))


    class Dynamic:
        def __init__(self, resource=None): ...

        def __getattr__(self, name):
            if name.startswith("_"):
                raise AttributeError(name)
            return lambda: at({"501": 5.0})
"""

FIXTURE = """
    connections:
      vout: {instrument_role: dmm, uut_pin: VOUT,
             route: {switch_role: scanner, channels: ["101"], settling_ms: 7}}
      vin: {instrument_role: dmm, uut_pin: VIN,
            route: {switch_role: scanner, channels: ["102"], settling_ms: 7}}
      supply: {instrument_role: psu, uut_pin: VDD,
               route: {switch_role: scanner, channels: ["201"]}}
      one: {instrument_role: multi, instrument_channel: "1", uut_pin: A,
            route: {switch_role: scanner, channels: ["301"]}}
      two: {instrument_role: multi, instrument_channel: "2", uut_pin: B,
            route: {switch_role: scanner, channels: ["302"]}}
      prop: {instrument_role: props, uut_pin: P,
             route: {switch_role: scanner, channels: ["401"]}}
      dyn: {instrument_role: dynamic, net: D,
            route: {switch_role: scanner, channels: ["501"]}}
"""

TESTS = """
    import threading
    import time

    import pytest

    from route_drivers import CLOSED, LOG
    from testerkit.config_errors import ConfigError
    from testerkit.instruments.switch import RouteConflictError
    from testerkit.pytest_plugin.helpers import RUN_POOL_KEY

    NOT_CONNECTED = "was saved for pin VOUT, but `dmm` was not connected to VOUT"


    @pytest.fixture(autouse=True)
    def starts_open():
        assert not CLOSED, "the test before left a route closed"
        LOG.clear()


    @pytest.mark.testerkit_connections(["vout", "vin"])
    def test_loop(context, dmm, verify):
        readings = [dmm.measure_voltage() for _ in context.connections]
        assert readings == [3.3, 5.0]
        assert LOG == [("close", "101"), ("open", "101"), ("close", "102")]


    def test_turns_through_variables(pins, monkeypatch):
        sleep = time.sleep
        monkeypatch.setattr(
            time, "sleep", lambda s: LOG.append(("settle",)) if s == 0.007 else sleep(s)
        )
        vout = pins["VOUT"].instrument
        vin = pins["VIN"].instrument
        assert LOG == []
        assert [vout.measure_voltage(), vin.measure_voltage(), vout.read()] == [3.3, 5.0, 3.3]
        assert LOG[2:5] == [("open", "101"), ("close", "102"), ("settle",)]


    def test_kept_method(pins):
        read = pins["VOUT"].instrument.measure_voltage
        assert LOG == []
        assert pins["VIN"].instrument.measure_voltage() == 5.0
        assert read() == 3.3


    @pytest.mark.testerkit_connections(["vout"])
    def test_saving_needs_a_call(context, dmm, psu, connections, verify, measure):
        early = dmm.measure_voltage()  # two pins: nothing says which
        assert early == 0.0
        for connection in context.connections:
            assert LOG == []
            with pytest.raises(ConfigError, match=NOT_CONNECTED):
                verify("v_early", early, limit={"high": 4.0, "unit": "V"})
            with pytest.raises(ConfigError, match=NOT_CONNECTED):
                measure("v_measured", early)
            current = psu.read_current()
            with pytest.raises(ConfigError, match="was not connected to VOUT"):
                measure("i_before", current)
            measure("i_named", current, connection=connections["supply"])
            verify("v_out", dmm.measure_voltage(), limit={"high": 4.0, "unit": "V"})
            measure("i_after", current)  # not caught: the meter was called
            measure("i_after_named", current, connection=connections["supply"])
            with pytest.raises(ConfigError, match="pin VIN"):
                measure("v_other", 1.0, connection=connections["vin"])


    def test_one_route_and_a_bare_instrument(psu, request):
        pool = request.config.stash[RUN_POOL_KEY]
        assert pool.holds_channel("scanner", "201")  # reserved before the test
        assert pool.holds_reservation("psu")
        assert psu.read_current() == 0.2


    def test_nothing_says_which_read(dmm):
        assert dmm.read() == 0.0


    def test_nothing_says_which_measure(dmm):
        assert dmm.measure_voltage() == 0.0


    def test_no_warning_after_a_hand_close(dmm, routes):
        with routes.for_pin("VOUT"):
            assert dmm.measure_voltage() == 3.3


    def test_channel_of_the_call(multi):
        assert multi.identify() == "multi"
        assert LOG == []
        assert [multi.read(channel=2), multi.read(channel="1"), multi.read()] == [2.0, 1.0, 1.0]


    def test_closed_by_routes_is_in_the_way(pins, routes):
        with routes.for_pin("VOUT"):
            with pytest.raises(RouteConflictError, match="route to VIN: the route to VOUT"):
                pins["VIN"].instrument.measure_voltage()
            assert pins["VOUT"].instrument.measure_voltage() == 3.3


    def test_closed_by_the_driver(pins, scanner):
        scanner.close_channels(["101"])
        with pytest.raises(RouteConflictError, match="route to VIN: the route to VOUT"):
            pins["VIN"].instrument.measure_voltage()
        assert pins["VOUT"].instrument.measure_voltage() == 3.3
        assert LOG == [("close", "101")]
        scanner.open_all()
        assert pins["VIN"].instrument.measure_voltage() == 5.0


    def test_hand_close_opens_testerkits_own(pins, routes):
        assert pins["VOUT"].instrument.measure_voltage() == 3.3
        with routes.for_pin("VIN"):
            assert CLOSED == {"102"}
        assert LOG == [("close", "101"), ("open", "101"), ("close", "102"), ("open", "102")]


    def test_driver_close_opens_testerkits_own_first(pins, scanner):
        assert pins["VOUT"].instrument.measure_voltage() == 3.3
        scanner.close_channels(["102"])
        assert LOG == [("close", "101"), ("open", "101"), ("close", "102")]
        scanner.open_channels(["102"])


    def test_hand_close_of_the_same_route(pins, routes):
        vout = pins["VOUT"].instrument
        vout.measure_voltage()
        with routes.for_pin("VOUT"):
            assert vout.measure_voltage() == 3.3
        assert LOG == [("close", "101"), ("open", "101")]


    def test_two_hands_still_collide(routes):
        with routes.for_pin("VOUT"):
            with pytest.raises(RouteConflictError, match="closed by hand, by this test"):
                with routes.for_pin("VIN"):
                    pass


    def test_hand_close_waits_for_a_call_in_another_thread(pins, routes):
        vout = pins["VOUT"].instrument
        entered, release = threading.Event(), threading.Event()

        def by_hand():
            with routes.for_pin("VIN"):
                pass

        first = threading.Thread(target=lambda: vout.hold(entered, release))
        first.start()
        assert entered.wait(5)
        second = threading.Thread(target=by_hand)
        second.start()
        second.join(0.05)
        assert second.is_alive() and "102" not in CLOSED
        release.set()
        first.join(5)
        second.join(5)
        assert LOG == [("close", "101"), ("open", "101"), ("close", "102"), ("open", "102")]
        with pytest.raises(RouteConflictError, match="still running"):
            vout.stream(by_hand)


    def test_opened_by_the_driver(pins, scanner):
        vout = pins["VOUT"].instrument
        assert vout.measure_voltage() == 3.3
        scanner.open_channels(["101"])
        assert vout.measure_voltage() == 3.3
        assert LOG == [("close", "101"), ("open", "101"), ("close", "101")]


    def test_callback(pins):
        vout, vin = pins["VOUT"].instrument, pins["VIN"].instrument
        assert vout.stream(vout.read) == 3.3
        with pytest.raises(RouteConflictError, match="still running"):
            vout.stream(vin.measure_voltage)
        assert vin.measure_voltage() == 5.0


    def test_threads(pins, psu):
        vout, vin = pins["VOUT"].instrument, pins["VIN"].instrument
        entered, release = threading.Event(), threading.Event()
        got = {}

        def held():
            got["vout"] = vout.hold(entered, release)

        def other():
            got["vin"] = vin.measure_voltage()

        first = threading.Thread(target=held)
        first.start()
        assert entered.wait(5)
        assert psu.read_current() == 0.2  # no collision: no wait
        second = threading.Thread(target=other)
        second.start()
        second.join(0.05)
        assert second.is_alive() and "102" not in CLOSED
        release.set()
        first.join(5)
        second.join(5)
        assert got == {"vout": 3.3, "vin": 5.0}


    def test_property_and_stored_attribute(props):
        assert props.label == "stored"
        props.label = "new"
        assert LOG == []
        assert props.level == 4.0
        assert CLOSED == {"401"}


    def test_setting_a_property(props):
        props.level = 2
        assert LOG == [("close", "401"), ("set", 2, True)]


    def test_made_up_attribute(dynamic):
        dynamic.anything  # the access may talk to the instrument
        assert CLOSED == {"501"}


    @pytest.fixture
    def power(psu):
        yield
        assert "201" in CLOSED, "the route opened before the power was off"
        psu.read_current()


    def test_opens_after_cleanup(psu, power, routes):
        psu.read_current()


    @pytest.mark.testerkit_connections(["vout", "vin"])
    @pytest.mark.testerkit_sweeps([{"n": [1, 2]}])
    def test_sweep_and_break(context, vectors, dmm):
        for _ in vectors:
            for connection in context.connections:
                assert dmm.measure_voltage() == 3.3
                break


    def test_failure(psu):
        psu.read_current()
        raise AssertionError("expected")


    def test_the_last_leaves_nothing():
        pass
"""


WIDER = """
    import pytest

    from route_drivers import CLOSED, LOG
    from testerkit.execution._state import get_instrument_pool
    from testerkit.instruments.route_manager import RouteConflictError

    OPENED_201 = ("open", "201")
    CLOSED_201 = ("close", "201")


    class Supply:
        # A supply behind a route, switched by a fixture.
        def __init__(self, psu):
            self.psu = psu

        def on(self):
            self.psu.read_current()
            LOG.append(("on",))

        def off(self):
            self.psu.read_current()
            LOG.append(("off",))


    @pytest.fixture(scope="class")
    def powered(request):
        supply = Supply(request.getfixturevalue("psu"))
        supply.on()
        yield supply
        supply.off()


    class TestPowered:
        def test_one(self, powered, psu):
            assert LOG == [CLOSED_201, ("on",)]
            assert psu.read_current() == 0.2

        def test_two(self, powered, pins):
            assert CLOSED == {"201"}
            assert pins["VOUT"].instrument.measure_voltage() == 3.3

        def test_three(self, powered, psu):
            assert CLOSED == {"201"}, "the test's own route opened, the class's did not"
            assert psu.read_current() == 0.2


    def test_the_class_route_opened_after_its_cleanup():
        assert not CLOSED
        assert LOG.count(CLOSED_201) == LOG.count(OPENED_201) == 1
        assert LOG.index(("off",)) < LOG.index(OPENED_201)
        LOG.clear()


    @pytest.fixture(scope="class")
    def broken(request):
        request.getfixturevalue("psu").read_current()
        raise RuntimeError("expected")


    class TestBroken:
        def test_one(self, broken):
            pass


    def test_a_broken_fixture_leaves_nothing():
        assert not CLOSED
        LOG.clear()


    class TestLastCleanup:
        @pytest.fixture(scope="class")
        def watched(self):
            yield
            assert not CLOSED, "the test's route was still closed in the class's cleanup"
            LOG.append(("watched",))

        def test_one(self, watched, pins):
            pins["VOUT"].instrument.measure_voltage()


    class TestWiredByHand:
        @pytest.fixture(scope="class")
        def relay(self, request):
            request.getfixturevalue("scanner").close_channels(["102"])

        def test_one(self, relay):
            assert CLOSED == {"102"}

        def test_two(self, relay, pins):
            assert CLOSED == {"102"}
            with pytest.raises(RouteConflictError, match="by hand, by the fixture `relay`"):
                pins["VOUT"].instrument.measure_voltage()


    def test_the_driver_close_of_a_class_opened(scanner):
        assert not CLOSED
        scanner.close_channels(["101"])  # and left closed


    def test_the_driver_close_of_a_test_opened():
        assert not CLOSED


    class TestPinned:
        @pytest.fixture(scope="class")
        def vin(self, routes):
            with routes.for_pin("VIN"):
                yield

        def test_one(self, vin, pins):
            with pytest.raises(RouteConflictError, match="by hand, by the fixture `vin`"):
                pins["VOUT"].instrument.measure_voltage()


    @pytest.fixture(scope="module")
    def module_supply(request):
        supply = Supply(request.getfixturevalue("psu"))
        supply.on()
        yield
        supply.off()


    def test_module_one(module_supply):
        assert ("watched",) in LOG
        assert CLOSED == {"201"}


    def test_module_two(module_supply):
        assert CLOSED == {"201"}
        assert get_instrument_pool().holds_reservation("psu"), "kept while the route is closed"
"""


def _write(pytester: pytest.Pytester, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = pytester.path / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(textwrap.dedent(text))
    pytester.syspathinsert()


def _bench(pytester: pytest.Pytester) -> None:
    roles = "".join(
        f"\n              {role}: {{type: {kind}, driver: route_drivers.{cls}, "
        f'resource_name: "SIM::y322-{role}"}}'
        for role, kind, cls in (
            ("dmm", "dmm", "Dmm"),
            ("psu", "psu", "Psu"),
            ("multi", "dmm", "Multi"),
            ("props", "dmm", "Props"),
            ("dynamic", "dmm", "Dynamic"),
            ("scanner", "switch", "Switch"),
        )
    )
    _write(
        pytester,
        {
            "testerkit.yaml": "name: routes\n",
            "route_drivers.py": DRIVERS,
            "stations/bench.yaml": f"""
            name: bench
            instruments:{roles}
            """,
            "fixtures/board.yaml": FIXTURE,
        },
    )


def test_the_call_closes_the_route(pytester: pytest.Pytester) -> None:
    _bench(pytester)
    result, _ = run_inner(pytester, textwrap.dedent(TESTS), "--station=bench", "--fixture=board")

    result.assert_outcomes(passed=25, failed=1)
    out = result.stdout.str()
    for test in ("read", "measure"):
        assert f"test_nothing_says_which_{test} used `dmm`, but the switch never" in out
    assert out.count("but the switch never connected it to a pin") == 2
    assert "`dmm` can reach: VOUT, VIN" in out


def test_a_wider_fixtures_route_stays_closed_until_its_cleanup(pytester: pytest.Pytester) -> None:
    _bench(pytester)
    result, _ = run_inner(pytester, textwrap.dedent(WIDER), "--station=bench", "--fixture=board")

    result.assert_outcomes(passed=13, errors=1)


class _Router:
    """Notes which instruments a use asked a route for."""

    roles = frozenset({"dmm"})
    switch_roles: frozenset[str] = frozenset()

    def __init__(self) -> None:
        self.uses = 0

    @contextmanager
    def using(self, role, wiring, named=None):
        self.uses += 1
        yield


class _Quiet:
    def on_call(self, name, args, kwargs, result) -> None: ...
    def on_getattr(self, name, value):
        return value


class _Served:
    """As the instrument server's proxy: every name is answered over the wire."""

    _testerkit_remote = True

    def __getattr__(self, name):
        return 1.0 if name == "level" else lambda: 1.0

    def disconnect(self) -> None: ...


class _Driver:
    def measure(self):
        return 1.0

    def disconnect(self) -> None: ...


@pytest.fixture
def router():
    router = _Router()
    previous = set_router(cast(Any, router))
    yield router
    set_router(previous)


def _proxy(driver: Any) -> Any:
    return InstrumentProxy(driver, "dmm", cast(Any, _Quiet()))


def test_a_served_driver_without_its_class_may_talk_at_any_access(router) -> None:
    assert _proxy(_Served()).level == 1.0
    assert router.uses == 1


def test_a_stand_in_talks_to_nothing_when_looked_up(router) -> None:
    meter = _proxy(Mock(object, measure=1.0))
    meter.measure  # noqa: B018
    assert router.uses == 0
    meter.measure()
    assert router.uses == 1


def test_testerkits_own_calls_close_nothing(router) -> None:
    meter = _proxy(_Driver())
    disconnect(meter, "dmm")
    disconnect(_proxy(_Served()), "dmm")
    with own_calls():
        meter.measure()
    assert router.uses == 0
    meter.disconnect()  # the test's own call
    assert router.uses == 1
