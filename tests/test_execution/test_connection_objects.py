"""The connection a test gets from ``pins``, ``connections`` or a loop (Y293, Y295, Y296).

One inner run holds the cases, against a driver that reads a different value per channel.
"""

from __future__ import annotations

import copy
import pickle
import textwrap
import warnings
from types import SimpleNamespace
from typing import Any, Literal, cast
from unittest.mock import MagicMock

import pytest

from testerkit.execution._state import (
    get_active_connection,
    push_active_characteristic,
    push_active_connection,
    reset_active_connection,
)
from testerkit.execution.connections import Connection
from testerkit.instruments.locks import ResourceInUse
from testerkit.instruments.proxy import InstrumentProxy, wired
from testerkit.instruments.route_manager import RouteManager
from testerkit.instruments.server import RouteRefusal
from testerkit.instruments.switch import RouteConflictError
from testerkit.models.enums import MeasurementFunction
from testerkit.models.test_config import FixtureConnection, SwitchRoute
from testerkit.pytest_plugin import hooks
from tests.test_execution.inner_run import run_inner

DRIVER = """
    class Meter:
        def __init__(self, resource=None, **kwargs): ...
        def connect(self): ...
        def disconnect(self): ...
        def measure_dc_voltage(self, channel="1"):
            return {"1": 3.3, "2": 0.5}[str(channel)]
        def measure_all(self):
            return 1.0
"""

TESTS = """
    from concurrent.futures import ThreadPoolExecutor

    import pytest

    from testerkit.execution._state import get_current_run_scope
    from testerkit.pytest_plugin.helpers import RUN_POOL_KEY

    LIMIT = {"low": 0.0, "high": 5.0, "unit": "V"}


    def saved(measurement):
        return (measurement.uut_pin, measurement.fixture_connection,
                measurement.instrument_role, measurement.instrument_channel)


    def test_names(pins, connections, context, verify, measure):
        vout = pins["VOUT"]
        for found in (connections, context.connections):
            assert "vin" in found and "vout" in found  # as ``[name]`` finds them
            assert "nope" not in found
        other = connections["vin"]  # not listed by the step
        assert context.connections["vin"] == other
        reading = vout.instrument.measure_dc_voltage(vout.instrument_channel)
        assert reading == 0.5
        # The one named is saved, not the one looked up last.
        row = verify("v_out", reading, limit=LIMIT, connection=vout)
        assert saved(row) == ("VOUT", "vout", "dmm", "2")
        row = context.measure("v_method", reading, connection=vout)
        assert saved(row) == ("VOUT", "vout", "dmm", "2")
        assert saved(measure("v_bare", reading)) == (None, None, None, None)
        with pytest.raises(AttributeError, match=r"has no 'measure_dc_voltage'"):
            pins["VOUT"].measure_dc_voltage()
        with pytest.raises(AttributeError, match=r"has no 'range'"):
            pins["VOUT"].range = 10
        with pytest.raises(TypeError, match="connection= takes a connection"):
            verify("v_text", reading, limit=LIMIT, connection="vout")
        assert not hasattr(pins, "channel")


    def held(request):
        return request.config.stash[RUN_POOL_KEY].holds_reservation("dmm")


    def test_reserved_when_looked_up(context, request):
        assert not held(request)  # nothing listed, nothing taken as an argument
        vin = context.connections["vin"]
        assert vin.instrument.measure_dc_voltage(vin.instrument_channel) == 3.3
        assert held(request)


    def test_reserved_for_a_characteristic_nothing_lists(context, request):
        assert not held(request)
        for connection in context.connections.for_characteristic("rail"):
            connection.instrument.measure_dc_voltage(connection.instrument_channel)
        assert held(request)


    @pytest.mark.testerkit_characteristics("rail")
    def test_reserved_before_the_test(context, request):
        assert held(request)
        for connection in context.connections:
            pass


    def test_looked_up_channel(pins):
        pins["VOUT"].instrument.measure_dc_voltage()  # the driver's default is channel 1


    @pytest.mark.testerkit_connections(["vout"])
    def test_loop_with_the_role(connections, dmm, verify):
        for connection in connections:
            row = verify("v_loop", dmm.measure_dc_voltage(channel=1), limit=LIMIT)
            assert saved(row) == ("VOUT", "vout", "dmm", "2")
            dmm.measure_all()  # no channel argument: nothing to see


    @pytest.mark.testerkit_connections(["vout"])
    def test_unused(dmm, verify):
        verify("v_unused", dmm.measure_dc_voltage(), limit=LIMIT)


    @pytest.mark.testerkit_characteristics("rail")
    def test_unused_characteristic(verify):
        verify("v_unused", 1.0, limit=LIMIT)


    @pytest.mark.testerkit_limits(v_rail={"characteristic": "rail", "tolerance_pct": 90})
    def test_linked_limit_only(dmm, verify):
        verify("v_rail", dmm.measure_dc_voltage())


    @pytest.mark.testerkit_limits(v_rail={"characteristic": "rail", "tolerance_pct": 90})
    def test_limit_at_another_pin(pins, verify):
        with pytest.raises(Exception, match="`connection=` names 'vin'"):
            verify("v_rail", 3.3, connection=pins["VIN"])


    @pytest.mark.testerkit_characteristics("rail")
    @pytest.mark.testerkit_sweeps([{"vin": [1, 2]}])
    def test_context_loop(context, vectors):
        seen = []
        for _ in vectors:  # every vector's loop visits the connection again
            for c in context.connections:
                seen.append(c.instrument.measure_dc_voltage(c.instrument_channel))
        assert seen == [0.5, 0.5]


    @pytest.mark.testerkit_characteristics("rail")
    @pytest.mark.testerkit_sweeps([{"vin": [1, 2]}])
    def test_argument_in_vectors(connections, vectors):
        seen = []
        for _ in vectors:
            seen.extend(c.name for c in connections)
        assert seen == ["vout", "vout"]


    @pytest.mark.testerkit_connections(["vout"])
    def test_another_pin_in_a_loop(connections, pins, dmm, verify):
        vin = pins["VIN"]
        for connection in connections:
            dmm.measure_dc_voltage()  # channel 1 is VIN's: the loop is at channel 2
            reading = vin.instrument.measure_dc_voltage(vin.instrument_channel)
            verify("v_in", reading, limit=LIMIT, connection=vin)


    @pytest.mark.testerkit_connections(["vout"])
    def test_argument_in_a_thread(connections):
        with ThreadPoolExecutor(1) as pool:
            assert pool.submit(lambda: connections["vin"].name).result() == "vin"


    @pytest.mark.testerkit_connections(["vout"])
    def test_more_than_one_loop(connections, verify):
        for _ in range(2):
            for vout in connections:
                reading = vout.instrument.measure_dc_voltage(vout.instrument_channel)
                row = verify(f"v_listed_{_}", reading, limit=LIMIT, connection=vout)
                assert saved(row) == ("VOUT", "vout", "dmm", "2")


    @pytest.mark.testerkit_characteristics("rail")
    def test_observe_takes_nothing(observe, request):
        assert not held(request)
"""


def _write(pytester: pytest.Pytester, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = pytester.path / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(textwrap.dedent(text))
    pytester.syspathinsert()


def test_connection_objects(pytester: pytest.Pytester) -> None:
    files = {
        "testerkit.yaml": "name: conn\n",
        "connection_meter.py": DRIVER,
        "stations/bench.yaml": """
            name: bench
            instruments:
              dmm: {type: dmm, driver: connection_meter.Meter, resource_name: "SIM::conn-101"}
        """,
        "parts/psu.yaml": """
            part_number: PSU-1
            pins:
              VOUT: {designator: J1.1}
              VIN: {designator: J1.2}
            characteristics:
              rail:
                function: dc_voltage
                direction: output
                unit: V
                pin: VOUT
                bands:
                  - {nominal: 3.3}
        """,
        "fixtures/board.yaml": """
            connections:
              vout: {instrument_role: dmm, instrument_channel: "2", uut_pin: VOUT}
              vin: {instrument_role: dmm, instrument_channel: "1", uut_pin: VIN}
        """,
    }
    _write(pytester, files)

    result, _ = run_inner(
        pytester, textwrap.dedent(TESTS), "--station-definition=bench", "--fixture-definition=board"
    )

    result.assert_outcomes(passed=16)
    out = result.stdout.str()
    wrong = "VOUT is wired to channel 2 of dmm, but measure_dc_voltage used channel 1."
    assert out.count(wrong) == 3  # the looked-up instrument, and the role in two loops
    assert "test_unused: The step lists connections: [vout], but the test used none" in out
    assert "test_unused_characteristic: The step lists characteristics: [rail]" in out
    assert out.count("but the test used none of") == 4  # the thread and observe tests too


def test_two_connections_at_a_pin_lists_both() -> None:
    from testerkit.config_errors import ConfigError
    from testerkit.fixtures.manager import FixtureManager, PinAccessor
    from testerkit.models.test_config import FixtureDefinition

    fixture = FixtureDefinition(
        id="f",
        connections={
            "vout_dc": FixtureConnection(
                instrument_role="dmm", uut_pin="VOUT", function=MeasurementFunction.DC_VOLTAGE
            ),
            "vout_ac": FixtureConnection(
                instrument_role="scope", uut_pin="VOUT", function=MeasurementFunction.AC_VOLTAGE
            ),
        },
    )
    pins = PinAccessor(FixtureManager(fixture, {}))
    with pytest.raises(ConfigError, match=r'connections\["vout_dc"\] or connections\["vout_ac"\]'):
        pins["VOUT"]


def test_a_connection_has_the_wiring_of_the_file() -> None:
    definition = FixtureConnection(name="vout", instrument_role="dmm", instrument_channel="2")
    connection = Connection(definition)
    assert (connection.name, connection.instrument_channel) == ("vout", "2")
    assert not isinstance(connection, FixtureConnection)


LOOKUP_DRIVER = """
    connected = []

    class Meter:
        def __init__(self, resource=None, **kwargs):
            self.resource = resource
        def connect(self):
            connected.append(self.resource)
        def disconnect(self): ...
        def measure_dc_voltage(self, channel="1"):
            return 1.0

    class Switch(Meter):
        def close_channels(self, channels): ...
        def open_channels(self, channels): ...
        def open_all(self): ...
"""

LOOKUPS = """
    import os
    import time
    from datetime import UTC, datetime
    from uuid import uuid4

    import pytest

    from lookup_meter import connected
    from testerkit.instruments.locks import (
        ResourceMeta, acquire_resource, release_resource,
    )
    from testerkit.instruments.switch import channel_key, reserve_key


    def test_busy(context):
        meta = ResourceMeta(pid=os.getpid(), session_id=uuid4(), station_definition="other",
                            role="busy", acquired_at=datetime.now(UTC))
        lock = acquire_resource("SIM::look-busy", meta, timeout=0)
        try:
            with pytest.raises(Exception, match="SIM::look-busy"):
                context.connections["busy"].instrument
        finally:
            release_resource("SIM::look-busy", lock)
        assert "SIM::look-busy" not in connected


    def test_busy_route(context, request):
        '''A looked-up route with a busy channel is refused at once: a channel another holder
        reserved, and one held as a closed route holds it, for which the route manager would
        wait its time limit, set to 2 s here.'''
        request.getfixturevalue("_route_manager")._lock_timeout = 2.0
        for key in (reserve_key("SIM::look-sw", "9"), channel_key("SIM::look-sw", "9")):
            meta = ResourceMeta(pid=os.getpid(), session_id=uuid4(), station_definition="other",
                                role="sw", acquired_at=datetime.now(UTC))
            lock = acquire_resource(key, meta, timeout=0)
            started = time.monotonic()
            try:
                with pytest.raises(Exception, match="SIM::look-sw"):
                    context.connections["routed"].instrument.measure_dc_voltage("1")
            finally:
                release_resource(key, lock)
            assert time.monotonic() - started < 1


    def test_two_connections_of_one_instrument(context):
        for name in ("a", "again"):
            assert context.connections[name].instrument.measure_dc_voltage("1") == 1.0
"""


@pytest.mark.parametrize("busy", ["gate", "channel"])
def test_a_looked_up_route_on_a_shared_switch_waits_only_for_a_command(
    monkeypatch: pytest.MonkeyPatch, busy: Literal["gate", "channel"]
) -> None:
    """Another site's switching command ends in a moment; a channel it holds may not."""
    refused = RouteRefusal(kind=busy, resource="SIM::sw", channel="9")
    answers = [refused, refused, None]
    remote = SimpleNamespace(close_route=lambda *args: answers.pop(0))
    manager = object.__new__(RouteManager)
    monkeypatch.setattr(manager, "_switch_resources", {}, raising=False)
    monkeypatch.setattr(manager, "_lock_timeout", 2.0, raising=False)
    monkeypatch.setattr(manager, "_no_wait", {"routed"}, raising=False)
    monkeypatch.setattr(manager, "_remote_switch", lambda role: remote)
    monkeypatch.setattr(manager, "_meta", lambda *args: None)
    monkeypatch.setattr(manager, "_owned_message", lambda *args: "busy")
    route = SwitchRoute(switch_role="sw", channels=["9"])

    if busy == "gate":
        manager._close_route("routed", route, MagicMock())
        assert answers == []
    else:
        with pytest.raises(RouteConflictError, match="busy"):
            manager._close_route("routed", route, MagicMock())
        assert len(answers) == 2


def test_connection_lookup(pytester: pytest.Pytester) -> None:
    _write(
        pytester,
        {
            "testerkit.yaml": "name: look\n",
            "lookup_meter.py": LOOKUP_DRIVER,
            "stations/bench.yaml": """
                name: bench
                instruments:
                  dmm: {type: dmm, driver: lookup_meter.Meter, resource_name: "SIM::look-a"}
                  busy: {type: dmm, driver: lookup_meter.Meter, resource_name: "SIM::look-busy"}
                  routed: {type: dmm, driver: lookup_meter.Meter, resource_name: "SIM::look-r"}
                  sw: {type: switch, driver: lookup_meter.Switch, resource_name: "SIM::look-sw"}
            """,
            "fixtures/board.yaml": """
                connections:
                  a: {instrument_role: dmm, instrument_channel: "1", uut_pin: A}
                  again: {instrument_role: dmm, instrument_channel: "2", uut_pin: B}
                  busy: {instrument_role: busy, uut_pin: C}
                  routed:
                    instrument_role: routed
                    uut_pin: D
                    route: {switch_role: sw, channels: ["9"]}
            """,
        },
    )
    result, _ = run_inner(
        pytester,
        textwrap.dedent(LOOKUPS),
        "--station-definition=bench",
        "--fixture-definition=board",
    )
    result.assert_outcomes(passed=3)


NO_FIXTURE = """
    import pytest

    from testerkit.config_errors import ConfigError


    @pytest.mark.testerkit_connections(dmm=["1"])
    def test_channels(connections):
        assert [c.instrument.measure_dc_voltage(c.instrument_channel) for c in connections]


    @pytest.mark.testerkit_limits(v_rail={"characteristic": "rail", "tolerance_pct": 90})
    def test_linked_limit(dmm, verify):
        verify("v_rail", dmm.measure_dc_voltage())


    def test_in_asks_the_fixture_too(context):
        with pytest.raises(ConfigError, match="needs a fixture and none is selected"):
            "vout" in context.connections
"""


def test_no_fixture_file(pytester: pytest.Pytester) -> None:
    _write(
        pytester,
        {
            "testerkit.yaml": "name: nofix\n",
            "nofix_meter.py": DRIVER,
            "stations/bench.yaml": """
                name: bench
                instruments:
                  dmm: {type: dmm, driver: nofix_meter.Meter, resource_name: "SIM::nofix"}
            """,
            "parts/psu.yaml": """
                part_number: PSU-2
                pins:
                  VOUT: {designator: J1.1}
                characteristics:
                  rail:
                    function: dc_voltage
                    direction: output
                    unit: V
                    pin: VOUT
                    bands:
                      - {nominal: 3.3}
            """,
        },
    )
    result, _ = run_inner(pytester, textwrap.dedent(NO_FIXTURE), "--station-definition=bench")
    result.assert_outcomes(passed=3)
    assert "but the test used none of" not in result.stdout.str()


class _Seen:
    """An observer that notes the active connection at every driver access."""

    def __init__(self) -> None:
        self.at: list[str | None] = []

    def _note(self) -> None:
        active = get_active_connection()
        self.at.append(active.name if active else None)

    def on_call(self, name, args, kwargs, result) -> None:
        self._note()

    def on_getattr(self, name, value):
        self._note()
        return value

    def on_setattr(self, name, value) -> None:
        self._note()


class _Driver:
    level = 1.0

    def measure(self, channel="1"):
        return 1.0


def _definition(name: str, channel: str | None) -> FixtureConnection:
    return FixtureConnection(name=name, instrument_role="dmm", instrument_channel=channel)


def test_a_call_through_a_connection_belongs_to_it() -> None:
    seen = _Seen()
    meter = InstrumentProxy(_Driver(), "dmm", cast(Any, seen))
    vin = wired(meter, _definition("vin", None))
    vout = wired(meter, _definition("vout", "2"))
    token = push_active_connection(_definition("loop", "3"))
    try:
        vin.measure("1")
        vin.level = vin.level
        vout.measure("2")
        assert cast(Any, get_active_connection()).name == "loop"
    finally:
        reset_active_connection(token)
    assert seen.at == ["vin", "vin", "vin", "vout"]


@pytest.mark.parametrize(
    ("wired_to", "used", "warns"),
    [
        ("2", "1", True),
        ("2", ["1", "3"], True),
        ("CH1", "CH2", True),
        ("2", "02", False),
        ("2", "(@2)", False),
        ("2", "1,2", False),
        ("2", ["1", "(@2)"], False),
        ("CH1", 1, False),
    ],
)
def test_only_a_certain_wrong_channel_warns(wired_to, used, warns) -> None:
    meter = wired(
        InstrumentProxy(_Driver(), "dmm", cast(Any, _Seen())), _definition("vout", wired_to)
    )
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        meter.measure(used)
    assert bool(caught) is warns


def test_the_hint_keeps_the_arguments_out() -> None:
    connection = Connection(_definition("vin", "1"))
    with pytest.raises(AttributeError) as error:
        connection.set_voltage(5.0)
    assert "connection.instrument`" in str(error.value)
    assert "connection.instrument_channel" in str(error.value)
    assert "set_voltage(" not in str(error.value)


def test_the_drivers_own_error_comes_through() -> None:
    def resolve(definition):
        raise AttributeError("the driver has no 'session'")

    connection = Connection(_definition("vout", "1"), resolve)
    with pytest.raises(AttributeError, match="the driver has no 'session'"):
        connection.instrument


def test_a_connection_can_be_copied_and_refuses_pickle() -> None:
    connection = Connection(_definition("vout", "1"))
    for copied in (copy.copy(connection), copy.deepcopy(connection)):
        assert copied == connection
    with pytest.raises(TypeError, match="cannot be pickled"):
        pickle.dumps(connection)


@pytest.mark.parametrize("in_loop", [False, True])
def test_a_busy_instrument_taken_at_first_use_says_how_to_wait_for_it(
    monkeypatch: pytest.MonkeyPatch, in_loop: bool
) -> None:
    """It is not waited for; taken as an argument of the test it is reserved before the test,
    which waits. Listing it on the step would not do in every case."""

    def busy(role: str, **_kwargs: object) -> None:
        raise ResourceInUse("SIM::dmm")

    pool = SimpleNamespace(
        note_record=lambda role, record: None,
        holds_reservation=lambda role: False,
        reserve=busy,
    )
    monkeypatch.setattr(hooks, "_run_pool", lambda config: pool)
    hold = SimpleNamespace(step_index=1, step_retry=0)
    item = SimpleNamespace(
        config=SimpleNamespace(
            stash={hooks.RUN_RECORDS_KEY: {"dmm": SimpleNamespace(mocked=False)}}
        ),
        session=SimpleNamespace(stash={hooks._STEP_HOLD: hold}),
    )
    connection = FixtureConnection(name="vin", instrument_role="dmm", uut_pin="VIN")
    if in_loop:
        push_active_connection(connection)
        push_active_characteristic("rail")
    try:
        with pytest.raises(ResourceInUse) as raised:
            hooks.reserve_looked_up(cast(pytest.Item, item), connection, None)
    finally:
        push_active_connection(None)
        push_active_characteristic(None)
    assert "take the instrument as an argument of the test (`dmm`)" in str(raised.value)
