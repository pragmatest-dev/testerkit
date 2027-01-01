"""An instrument the fixture routes through is a switch, also without ``type: switch`` (Y316)."""

from __future__ import annotations

import textwrap
import threading
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest

from testerkit.execution import site_runner
from testerkit.execution.site_runner import _recover_switch_orphans
from testerkit.instruments.locks import (
    ResourceInUse,
    ResourceMeta,
    acquire_resource,
    clear_holder,
    note_file,
    orphaned_keys,
    owned_keys,
    release_resource,
)
from testerkit.instruments.route_manager import RouteManager
from testerkit.instruments.server import InstrumentServer, RemoteInstrumentProxy
from testerkit.instruments.switch import channel_key, reserve_key
from testerkit.models.station import StationInstrumentConfig
from testerkit.models.test_config import FixtureConnection, SwitchRoute
from testerkit.pytest_plugin import run_records
from testerkit.pytest_plugin.nesting import Edge, Nesting, whole_node
from testerkit.pytest_plugin.run_records import RunRecord, start_run
from tests.test_execution.inner_run import INI, run_pytest
from tests.test_instruments.test_served_switch import _Dmm, _ServedPool, _Switch

pytest_plugins = ["pytester"]

_DRIVERS = """
from pathlib import Path


class Mux:
    manufacturer = "Acme"
    model = "X1"
    serial = "SN-3"

    def __init__(self, resource_name=""):
        pass

    def close_channels(self, channels):
        Path("mux.log").open("a").write(f"close {channels}\\n")

    def open_channels(self, channels):
        Path("mux.log").open("a").write(f"open {channels}\\n")

    def open_all(self):
        Path("mux.log").open("a").write("open_all\\n")

    def disconnect(self):
        pass


class Dmm:
    manufacturer = "Acme"
    model = "M1"
    serial = "SN-1"

    def __init__(self, resource_name=""):
        pass

    def read(self):
        return 1.0

    def disconnect(self):
        pass
"""

_CONNECTION = (
    "{instrument_role: dmm, instrument_channel: '1', uut_pin: VOUT, "
    "route: {switch_role: mux, channels: ['101']}}"
)


@pytest.fixture
def resource() -> Iterator[str]:
    """A switch address of its own; what a test left of its channel is cleared."""
    name = f"FAKE::{uuid4().hex}::INSTR"
    yield name
    clear_holder(channel_key(name, "101"))


def write_bench(
    pytester: pytest.Pytester, resource: str, test_source: str, *, fixture: str = ""
) -> None:
    """A bench whose switch role says another ``type:``, and a fixture that routes through it."""
    pytester.makeini(INI)
    (pytester.path / "drivers.py").write_text(_DRIVERS)
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "stations").mkdir()
    (pytester.path / "stations" / "bench.yaml").write_text(
        "instruments:\n"
        f"  dmm:\n    type: dmm\n    driver: drivers.Dmm\n    resource_name: {resource}-meter\n"
        f"  mux:\n    type: relay_board\n    driver: drivers.Mux\n    resource_name: {resource}\n"
    )
    (pytester.path / "fixtures").mkdir()
    (pytester.path / "fixtures" / "mx.yaml").write_text(
        fixture or f"connections:\n  vout: {_CONNECTION}\n"
    )
    if test_source:
        pytester.makepyfile(test_x=textwrap.dedent(test_source))


def _run(pytester: pytest.Pytester, *args: str) -> pytest.RunResult:
    return run_pytest(
        pytester,
        "--station-definition=bench",
        "--fixture-definition=mx",
        f"--uut-serial-number={uuid4().hex}",
        *args,
    )


def _other_runs_route(resource: str) -> ResourceMeta:
    return ResourceMeta(
        pid=1,
        session_id=uuid4(),
        station_definition="bench",
        role="mux",
        acquired_at=datetime.now(UTC),
        channel="101",
    )


def test_open_all_is_refused_while_another_run_has_a_route_closed(
    pytester: pytest.Pytester, resource: str
) -> None:
    other = _other_runs_route(resource)
    write_bench(
        pytester,
        resource,
        f"""
        from testerkit.instruments.locks import ResourceMeta, acquire_resource, release_resource

        def test_x(instrument):
            mux = instrument("mux")
            key = "{channel_key(resource, "101")}"
            route = acquire_resource(key, ResourceMeta.model_validate_json(
                '{other.model_dump_json()}'))
            try:
                mux.open_all()
            finally:
                release_resource(key, route)
        """,
    )
    result = _run(pytester)
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(["*RouteConflictError*owned by another process*"])


def test_taking_the_switch_waits_for_another_runs_route(
    pytester: pytest.Pytester, resource: str
) -> None:
    key = channel_key(resource, "101")
    write_bench(
        pytester,
        resource,
        """
        from pathlib import Path

        def test_x(mux):
            assert Path("route_opened").exists()
        """,
    )
    route = acquire_resource(key, _other_runs_route(resource))

    def open_route() -> None:
        (pytester.path / "route_opened").touch()
        release_resource(key, route)

    timer = threading.Timer(0.5, open_route)
    timer.start()
    try:
        _run(pytester).assert_outcomes(passed=1)
    finally:
        timer.join()


def test_a_run_opens_the_relays_a_dead_run_left_closed(
    pytester: pytest.Pytester, resource: str
) -> None:
    key = channel_key(resource, "101")
    release_resource(
        key, acquire_resource(key, _other_runs_route(resource)), keep_holder=True
    )  # it died
    write_bench(pytester, resource, "def test_x(pins):\n    pass\n")

    _run(pytester).assert_outcomes(passed=1)

    assert (pytester.path / "mux.log").read_text().splitlines()[0] == "open ['101']"
    assert orphaned_keys(f"{resource}#ch#") == []


def test_a_switch_connected_during_a_test_opens_every_relay_a_dead_run_left_closed(
    pytester: pytest.Pytester, resource: str
) -> None:
    """Also a relay no route of this run uses: it would stay joined to the one that is closed."""
    key = channel_key(resource, "102")
    dead = _other_runs_route(resource).model_copy(update={"channel": "102"})
    release_resource(key, acquire_resource(key, dead), keep_holder=True)
    write_bench(
        pytester,
        resource,
        """
        from pathlib import Path

        def test_x(context, request):
            meter = context.connections["vout"].instrument  # connects the meter only
            assert not Path("mux.log").exists()  # the switch is not connected yet
            with request.getfixturevalue("routes").for_pin("VOUT"):
                meter.read()
                log = Path("mux.log").read_text().splitlines()
                assert log == ["open ['102']", "close ['101']"], log
        """,
    )
    try:
        _run(pytester).assert_outcomes(passed=1)
        assert orphaned_keys(f"{resource}#ch#") == []
    finally:
        clear_holder(key)


class _Captured(Exception):
    pass


def test_a_switch_shared_by_two_sites_is_served_as_a_switch(
    pytester: pytest.Pytester, resource: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    served: dict[str, Any] = {}

    def capture(instruments: dict[str, Any], **kwargs: Any) -> None:
        served.update(kwargs, instruments=instruments)
        raise _Captured  # before a site starts

    write_bench(
        pytester,
        resource,
        "def test_x(pins):\n    pass\n",
        fixture=(
            f"sites:\n  - connections:\n      vout: {_CONNECTION}\n"
            f"  - connections:\n      vout: {_CONNECTION}\n"
        ),
    )
    key = channel_key(resource, "101")  # left closed by a run that died
    release_resource(key, acquire_resource(key, _other_runs_route(resource)), keep_holder=True)
    with monkeypatch.context() as patched:
        patched.setattr(site_runner, "InstrumentServer", capture)
        run_pytest(
            pytester,
            "--station-definition=bench",
            "--fixture-definition=mx",
            f"--uut-serial-numbers={uuid4().hex},{uuid4().hex}",
            crashes=True,
        )
    # Opened before the server, which would serve the switch to the sites.
    assert (pytester.path / "mux.log").read_text().splitlines() == ["open ['101']"]
    assert served["concurrent_roles"] == {"mux"}

    # A route of one site closes through the server the run would have started.
    server = InstrumentServer(
        served["instruments"],
        resources=served["resources"],
        concurrent_roles=served["concurrent_roles"],
    )
    switch = _Switch()
    server._instruments["mux"] = switch
    server.start()
    assert server.address is not None
    proxy = RemoteInstrumentProxy(server.address, "mux")
    try:
        proxy.connect()
        routes = RouteManager(
            connections={
                "vout": FixtureConnection(
                    name="vout",
                    instrument_role="dmm",
                    instrument_channel="1",
                    uut_pin="VOUT",
                    route=SwitchRoute(switch_role="mux", channels=["101"]),
                )
            },
            instruments={"dmm": _Dmm(), "mux": proxy},
            pool=_ServedPool({"mux": proxy}),  # type: ignore[arg-type]
        )
        routes.close("vout")
        routes.open_all()
    finally:
        proxy.disconnect()
        server.stop(force=True)
    assert switch.calls == [("close", ["101"]), ("open", ["101"])]


_CLASS_THAT_TAKES_THE_SWITCH_LATER = """
import pytest
from uuid import uuid4

from testerkit.instruments import switch
from testerkit.instruments.locks import owned_keys


@pytest.fixture(scope="class")
def rig(pins):
    return pins


class TestRail:
    def test_channels(self, rig, monkeypatch):
        {first}

    def test_later(self, {later}):
        pass
"""

# Another run asks for a channel the class does not use: a process id that is not ours, through
# the lock functions, with a time limit, so a free channel fails the test and nothing hangs.
_OTHER_RUN_IS_REFUSED = """from types import SimpleNamespace
        monkeypatch.setattr(switch, "os", SimpleNamespace(getpid=lambda: -1))
        with pytest.raises(switch.RouteConflictError, match="in use as a whole"):
            taken = switch.take_channels("{resource}", "mux", ["102"], timeout=0.2,
                                            session_id=uuid4())
            for key, lock in taken:
                switch.drop_key(key, lock)"""


def test_a_class_that_later_takes_the_switch_holds_it_whole_from_the_start(
    pytester: pytest.Pytester, resource: str
) -> None:
    source = _CLASS_THAT_TAKES_THE_SWITCH_LATER.format(
        first=_OTHER_RUN_IS_REFUSED.format(resource=resource), later="mux"
    )
    write_bench(pytester, resource, source)

    _run(pytester).assert_outcomes(passed=2)


def test_a_class_that_uses_only_channels_shares_the_switch(
    pytester: pytest.Pytester, resource: str
) -> None:
    source = _CLASS_THAT_TAKES_THE_SWITCH_LATER.format(
        first=f'assert owned_keys("{resource}#all") == []', later="pins"
    )
    write_bench(pytester, resource, source)

    _run(pytester).assert_outcomes(passed=2)


def test_a_class_that_later_takes_the_switch_waits_before_it_holds_anything(
    pytester: pytest.Pytester, resource: str
) -> None:
    write_bench(
        pytester,
        resource,
        _CLASS_THAT_TAKES_THE_SWITCH_LATER.format(first="pass", later="mux"),
    )
    key = reserve_key(resource, "102")  # another run holds a channel the class does not use
    other = acquire_resource(key, _other_runs_route(resource).model_copy(update={"channel": "102"}))
    held_while_waiting: list[str] = []

    def end_other_run() -> None:  # bounds the wait, with the fix or without it
        held_while_waiting.extend(
            meta.key for meta in owned_keys(f"{resource}#") if meta.key != key
        )
        release_resource(key, other)

    timer = threading.Timer(1.0, end_other_run)
    timer.start()
    try:
        _run(pytester).assert_outcomes(passed=2)
    finally:
        timer.join()

    assert [k for k in held_while_waiting if "#res#" in k or k.endswith("#all")] == []


_KEEPS_A_CHANNEL = """
import pytest

@pytest.fixture(scope="class")
def rig(pins): ...

@pytest.fixture(scope="class")
def supply(psu): ...

class TestChannel:
    def test_keeps_it(self, rig): ...
    def test_takes_the_supply(self, rig, psu): ...
"""
_KEEPS_THE_SUPPLY = """
class TestWhole:
    def test_keeps_it(self, supply): ...
    def test_takes_the_switch(self, supply, mux): ...
"""


def _write_crossing_bench(pytester: pytest.Pytester, resource: str, source: str) -> None:
    write_bench(pytester, resource, source)
    station = pytester.path / "stations" / "bench.yaml"
    psu = f"  psu:\n    type: psu\n    driver: drivers.Dmm\n    resource_name: {resource}-psu\n"
    station.write_text(station.read_text() + psu)


def test_a_channel_and_the_whole_switch_in_opposite_orders_are_refused_in_one_run(
    pytester: pytest.Pytester, resource: str
) -> None:
    _write_crossing_bench(pytester, resource, _KEEPS_A_CHANNEL + _KEEPS_THE_SUPPLY)

    result = _run(pytester)

    assert result.ret == pytest.ExitCode.USAGE_ERROR
    said = result.stdout.str() + result.stderr.str()
    assert "`TestChannel` keeps" in said and "`TestWhole` keeps" in said
    assert f"{resource}/channel 101" in said and "Fix: make every place keep" in said


def test_a_run_waits_for_one_that_takes_the_switch_in_the_opposite_order(
    pytester: pytest.Pytester, resource: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_crossing_bench(pytester, resource, _KEEPS_A_CHANNEL)
    pair = (
        f"{resource}-psu",
        whole_node(resource),
    )  # the other run keeps the supply, takes the switch
    edge = Edge(source=pair[0], target=pair[1], holder="its class", taker="its test")
    other = start_run(Nesting(edges={pair: edge}), say=pytest.fail)
    assert other is not None
    say_waiting = run_records.waiting_message
    waited: list[UUID] = []

    def end_the_other_run(record: RunRecord, loop: list[Edge]) -> str:
        """The run has found the other one and is about to wait for it: now it may end."""
        waited.append(record.run_id)
        other.end()
        return say_waiting(record, loop)

    monkeypatch.setattr(run_records, "waiting_message", end_the_other_run)
    try:
        result = _run(pytester)
    finally:
        if not waited:
            other.end()

    assert waited == [other.record.run_id]
    result.assert_outcomes(passed=2)
    result.stdout.fnmatch_lines([f"*Waiting for the run {other.record.run_id}*"])


def test_a_class_that_keeps_a_channel_can_use_the_meter_at_the_same_address(
    pytester: pytest.Pytester, resource: str
) -> None:
    write_bench(
        pytester,
        resource,
        _KEEPS_A_CHANNEL.replace("self, rig, psu", "self, rig, card").replace("(psu)", "()"),
    )
    station = pytester.path / "stations" / "bench.yaml"
    card = f"  card:\n    type: dmm\n    driver: drivers.Dmm\n    resource_name: {resource}\n"
    station.write_text(station.read_text() + card)

    _run(pytester).assert_outcomes(passed=2)


def test_a_test_that_waits_for_the_switch_leaves_its_address_free(
    pytester: pytest.Pytester, resource: str
) -> None:
    """Another run keeps a channel and may next need the meter at the switch's address."""
    write_bench(pytester, resource, "def test_whole(mux): ...\n")
    key = reserve_key(resource, "102")
    route = _other_runs_route(resource)
    other = acquire_resource(key, route.model_copy(update={"channel": "102"}))
    tries: list[str] = []

    def use_the_meter() -> None:  # bounds the wait, with the fix or without it
        try:
            release_resource(resource, acquire_resource(resource, route, timeout=0.5))
            tries.append("free")
        except ResourceInUse:
            tries.append("held")
        release_resource(key, other)

    timer = threading.Timer(1.0, use_the_meter)
    timer.start()
    try:
        _run(pytester).assert_outcomes(passed=1)
    finally:
        timer.join()

    assert tries == ["free"]


def test_a_channel_that_cannot_be_opened_stops_the_run_with_a_plain_message(
    pytester: pytest.Pytester, resource: str
) -> None:
    key = channel_key(resource, "109")  # such as a typo in the fixture file of the killed run
    dead = _other_runs_route(resource).model_copy(update={"channel": "109"})
    release_resource(key, acquire_resource(key, dead), keep_holder=True)
    write_bench(pytester, resource, "def test_x(pins):\n    pass\n")
    drivers = pytester.path / "drivers.py"
    drivers.write_text(
        drivers.read_text()
        + "\n\ndef _refuse(self, channels):\n    raise ValueError('no such channel')\n"
        + "\n\nMux.open_channels = _refuse\n"
    )
    try:
        result = _run(pytester)
        assert result.ret == pytest.ExitCode.USAGE_ERROR
        text = "\n".join(result.outlines + result.errlines)
        assert "INTERNALERROR" not in text and "Traceback" not in text, text
        for part in ("109", "`mux`", "check the relays by hand", str(note_file(key))):
            assert part in text, text
    finally:
        clear_holder(key)


def test_the_site_orchestrator_says_it_plainly_too(resource: str) -> None:
    key = channel_key(resource, "109")
    dead = _other_runs_route(resource).model_copy(update={"channel": "109"})
    release_resource(key, acquire_resource(key, dead), keep_holder=True)

    class _Stuck:
        def close_channels(self, channels: list[str]) -> None: ...
        def open_all(self) -> None: ...
        def open_channels(self, channels: list[str]) -> None:
            raise ValueError("no such channel")

    config = StationInstrumentConfig(type="switch", driver="x.Y", resource_name=resource)
    try:
        with pytest.raises(pytest.UsageError, match="check the relays by hand"):
            _recover_switch_orphans("mux", config, _Stuck(), uuid4(), "bench")
    finally:
        clear_holder(key)
