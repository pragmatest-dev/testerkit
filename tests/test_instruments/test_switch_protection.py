"""Switch protection (Y48): per-channel ownership, the command gate, the reservation.

A closed route is owned per channel across processes, keyed by the switch's
RESOURCE NAME (never the role name). Spawned children share one fake switch (a
log file) and unique ``FAKE::<uuid>::INSTR`` resource names; nothing moves
``TESTERKIT_HOME``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from testerkit.analysis.runs_query import RunsQuery
from testerkit.config_errors import ConfigError
from testerkit.data.event_store import EventStore
from testerkit.data.models import TestStep as StepRecord
from testerkit.execution._state import (
    push_current_step,
    reset_current_step,
    set_current_run_scope,
)
from testerkit.instruments.locks import (
    ResourceMeta,
    acquire_resource,
    clear_holder,
    lock_holder,
    orphaned_keys,
    owned_keys,
    release_resource,
)
from testerkit.instruments.pool import InstrumentPool
from testerkit.instruments.route_manager import RouteConflictError, RouteManager, channel_key
from testerkit.instruments.switch import (
    SwitchDriver,
    SwitchGuard,
    drop_key,
    other_whole_switch_holders,
    take_whole_switch,
    whole_switch_key,
)
from testerkit.models.enums import MeasurementFunction
from testerkit.models.instrument import InstrumentRecord
from testerkit.models.station import StationInstrumentConfig
from testerkit.models.test_config import FixtureConnection, SwitchRoute
from tests.test_instruments.switch_children import (
    ChildSpec,
    go_when_armed,
    read_log,
    read_result,
    start,
    wait_for,
)

pytest_plugins = ["pytester"]
pytestmark = [
    pytest.mark.xdist_group("test_switch_protection"),
    pytest.mark.usefixtures("route_workers"),
]


def _resource() -> str:
    return f"FAKE::{uuid4().hex}::INSTR"


def _spec(tmp_path: Path, name: str, switch_role: str, resource: str, **kwargs) -> ChildSpec:
    return ChildSpec(
        switch_role=switch_role,
        resource_name=resource,
        log_path=str(tmp_path / "switch.log"),
        result_path=str(tmp_path / f"{name}.result"),
        **kwargs,
    )


def _holding(tmp_path: Path, name: str, role: str, resource: str, **kwargs) -> ChildSpec:
    """A child that closes its route and holds it until its release file appears."""
    return _spec(
        tmp_path,
        name,
        role,
        resource,
        ready_path=str(tmp_path / f"{name}.ready"),
        release_path=str(tmp_path / f"{name}.release"),
        **kwargs,
    )


def _release(spec: ChildSpec) -> None:
    Path(spec.release_path).write_text("go", encoding="utf-8")


def _join(*procs, timeout: float = 30.0) -> None:
    for proc in procs:
        proc.join(timeout)
        assert proc.exitcode == 0, f"child exited with {proc.exitcode}"


def test_1_switch_keys_are_released_at_each_tests_teardown(tmp_path: Path) -> None:
    """``deactivate_all`` (a test's teardown) frees the channel, not session end."""
    resource = _resource()
    first = _holding(tmp_path, "a", "mux", resource, deactivate_all_first=True)
    proc_a = start(first)
    wait_for(first.ready_path)  # A closed, tore down, and is still alive
    second = _spec(tmp_path, "b", "mux", resource, lock_timeout=0.5)
    proc_b = start(second)
    assert read_result(second)["error"] is None
    _release(first)
    _join(proc_a, proc_b)


def test_6_a_conflicting_route_waits_then_fails_naming_the_owner(tmp_path: Path) -> None:
    resource = _resource()
    owner = _holding(
        tmp_path, "a", "mux", resource, site="left", connection="rail_5v0", channels=["101"]
    )
    proc_a = start(owner)
    wait_for(owner.ready_path)
    holder = lock_holder(channel_key(resource, "101"))
    assert holder is not None
    waiter = _spec(
        tmp_path,
        "b",
        "mux",
        resource,
        site="right",
        step_name="rails",
        connection="rail_3v3",
        channels=["101"],
        lock_timeout=0.5,
    )
    proc_b = start(waiter)
    result = read_result(waiter)
    since = holder.acquired_at.astimezone(UTC).strftime("%H:%M:%SZ")
    assert result["error"] == "RouteConflictError"
    assert result["message"] == (
        f"step 'rails' (site right): cannot close route 'rail_3v3' — switch channel 101 on "
        f"{resource} is owned by\n"
        f"pid {holder.pid} (station bench_07, site left, connection 'rail_5v0', since {since}). "
        "Waited 0.5 s.\n"
        "Fix: wait for that step to finish, or wire the two connections to different channels "
        "(fixtures/buck_mux.yaml)."
    )
    _release(owner)
    _join(proc_a, proc_b)


def test_7_routes_on_different_channels_are_closed_at_once(tmp_path: Path) -> None:
    resource = _resource()
    left = _holding(tmp_path, "a", "mux", resource, channels=["101"], connection="rail_5v0")
    right = _holding(tmp_path, "b", "mux", resource, channels=["102"], connection="rail_3v3")
    proc_a = start(left)
    wait_for(left.ready_path)
    proc_b = start(right)
    wait_for(right.ready_path)  # B closed while A still holds its own channel
    assert read_result(right)["error"] is None
    closed = [c["channels"] for c in read_log(left.log_path) if c["call"] == "close_channels"]
    opened = [c for c in read_log(left.log_path) if c["call"] == "open_channels"]
    assert sorted(closed) == [["101"], ["102"]]
    assert opened == []
    _release(left)
    _release(right)
    _join(proc_a, proc_b)


def test_8_driver_commands_from_two_processes_never_overlap(tmp_path: Path) -> None:
    resource = _resource()
    go = str(tmp_path / "go")
    left = _holding(
        tmp_path,
        "a",
        "mux",
        resource,
        delay=0.4,
        go_path=go,
        armed_path=str(tmp_path / "a.armed"),
        channels=["101"],
    )
    right = _holding(
        tmp_path,
        "b",
        "mux",
        resource,
        delay=0.4,
        go_path=go,
        armed_path=str(tmp_path / "b.armed"),
        channels=["102"],
    )
    proc_a, proc_b = start(left), start(right)
    go_when_armed(go, left, right)
    wait_for(left.ready_path)
    wait_for(right.ready_path)
    _release(left)
    _release(right)
    _join(proc_a, proc_b)
    calls = sorted(read_log(left.log_path), key=lambda c: c["begin"])
    assert len(calls) == 4  # two closes, two opens
    for earlier, later in zip(calls, calls[1:], strict=False):
        assert later["begin"] >= earlier["end"], "two driver commands overlapped"


def test_13_two_resource_names_under_one_role_name_do_not_block(tmp_path: Path) -> None:
    first = _holding(tmp_path, "a", "mux", _resource(), channels=["101"])
    second = _holding(tmp_path, "b", "mux", _resource(), channels=["101"], lock_timeout=0.5)
    proc_a = start(first)
    wait_for(first.ready_path)
    proc_b = start(second)
    wait_for(second.ready_path)
    assert read_result(second)["error"] is None
    _release(first)
    _release(second)
    _join(proc_a, proc_b)


def test_14_one_resource_name_under_two_role_names_blocks(tmp_path: Path) -> None:
    resource = _resource()
    first = _holding(tmp_path, "a", "mux_a", resource, channels=["101"])
    proc_a = start(first)
    wait_for(first.ready_path)
    second = _spec(tmp_path, "b", "mux_b", resource, channels=["101"], lock_timeout=0.3)
    proc_b = start(second)
    assert read_result(second)["error"] == "RouteConflictError"
    _release(first)
    _join(proc_a, proc_b)


def test_16_a_mocked_switch_takes_no_keys(tmp_path: Path) -> None:
    """A switch with no resource name (mocked) closes with no key and no gate."""
    first = _holding(tmp_path, "a", "mux", "", channels=["101"])
    proc_a = start(first)
    wait_for(first.ready_path)
    second = _spec(tmp_path, "b", "mux", "", channels=["101"], lock_timeout=0.3)
    proc_b = start(second)
    assert read_result(second)["error"] is None
    _release(first)
    _join(proc_a, proc_b)


def _since(resource: str, channel: str) -> str:
    holder = lock_holder(channel_key(resource, channel))
    assert holder is not None
    return holder.acquired_at.astimezone(UTC).strftime("%H:%M:%SZ")


def _two_owners(tmp_path: Path, resource: str) -> tuple[ChildSpec, ChildSpec, list, list[str]]:
    left = _holding(
        tmp_path, "a", "mux", resource, channels=["102"], site="left", connection="rail_5v0"
    )
    right = _holding(
        tmp_path, "b", "mux", resource, channels=["201"], site="right", connection="rail_3v3"
    )
    procs = [start(left), start(right)]
    wait_for(left.ready_path)
    wait_for(right.ready_path)
    return left, right, procs, [_since(resource, "102"), _since(resource, "201")]


def test_9_open_all_is_refused_while_other_processes_own_channels(tmp_path: Path) -> None:
    resource = _resource()
    left, right, procs, since = _two_owners(tmp_path, resource)
    guard = SwitchGuard(_Switch(), resource, "mux", station_definition="bench_07", lock_timeout=0.5)
    pid_a = read_result(left)["pid"]
    pid_b = read_result(right)["pid"]
    with pytest.raises(RouteConflictError) as refused:
        guard.open_all()
    assert str(refused.value) == (
        f"open_all on switch {resource} (role 'mux') refused: 2 routes are owned by other "
        "processes:\n"
        f"  channel 102 — pid {pid_a} (station bench_07, site left, connection 'rail_5v0', "
        f"since {since[0]})\n"
        f"  channel 201 — pid {pid_b} (station bench_07, site right, connection 'rail_3v3', "
        f"since {since[1]})\n"
        "Fix: run it when those steps have finished. To open only your own routes, no call is "
        "needed: they open at step end."
    )
    _release(left)
    _release(right)
    _join(*procs)
    wrapped = _Switch()
    SwitchGuard(wrapped, resource, "mux", lock_timeout=0.5).open_all()  # nothing owned now
    assert wrapped.calls == ["open_all"]


def test_a_guarded_switch_still_looks_like_a_switch() -> None:
    guard = SwitchGuard(_Switch(), _resource(), "mux")
    assert isinstance(guard, SwitchDriver)
    assert RouteManager._is_switch(guard)
    guard.close_channels(["1"])
    guard.open_channels(["1"])
    assert guard._switch.calls == ["close", "open"]  # type: ignore[attr-defined]


def test_10_whole_switch_use_waits_out_routes_and_blocks_new_ones(tmp_path: Path) -> None:
    resource = _resource()
    owner = _holding(tmp_path, "a", "mux", resource, channels=["102"], connection="rail_5v0")
    proc_a = start(owner)
    wait_for(owner.ready_path)
    with pytest.raises(RouteConflictError, match="refused: 1 route is owned by another process"):
        take_whole_switch(resource, "mux", station_definition="bench_07", timeout=0.5)
    _release(owner)
    _join(proc_a)

    whole = take_whole_switch(resource, "mux", station_definition="bench_07", timeout=0.5)
    holder = lock_holder(f"{resource}#all")
    assert holder is not None
    waiter = _spec(
        tmp_path, "b", "mux", resource, step_name="rails", connection="rail_3v3", lock_timeout=0.5
    )
    proc_b = start(waiter)
    result = read_result(waiter)
    since = holder.acquired_at.astimezone(UTC).strftime("%H:%M:%SZ")
    assert result["error"] == "RouteConflictError"
    assert result["message"] == (
        f"step 'rails': cannot close route 'rail_3v3' — switch {resource} is in use as a whole "
        "by\n"
        f"pid {holder.pid} (station bench_07, since {since}). Waited 0.5 s.\n"
        "Fix: wait for that step to finish, or wire the two connections to different channels "
        "(fixtures/buck_mux.yaml)."
    )
    _join(proc_b)
    drop_key(whole_switch_key(resource), whole)
    after = _spec(tmp_path, "c", "mux", resource, lock_timeout=0.5)
    proc_c = start(after)
    assert read_result(after)["error"] is None
    _join(proc_c)


class _Switch:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def close_channels(self, channels: list[str]) -> None:
        self.calls.append("close")

    def open_channels(self, channels: list[str]) -> None:
        self.calls.append("open")

    def open_all(self) -> None:
        self.calls.append("open_all")


class _Dmm:
    pass


def _routed(pool: InstrumentPool | None) -> tuple[RouteManager, _Switch]:
    switch = _Switch()
    connection = FixtureConnection(
        name="vout",
        instrument_role="dmm",
        instrument_channel="1",
        uut_pin="VOUT",
        route=SwitchRoute(switch_role="mux", channels=["101"]),
    )
    manager = RouteManager(
        connections={"vout": connection},
        instruments={"dmm": _Dmm(), "mux": switch},
        switch_resource_names={"mux": _resource()},
        pool=pool,
    )
    return manager, switch


def _empty_pool() -> InstrumentPool:
    return InstrumentPool(session_id=uuid4(), event_log=None, channel_store=None)


def _pool_with(role: str) -> InstrumentPool:
    pool = _empty_pool()
    pool.records[role] = InstrumentRecord(role=role, resource_name="", mocked=True)
    return pool


class TestRoutedInstrumentReservation:
    def test_a_route_reserves_the_routed_instrument_and_gives_it_back(self) -> None:
        pool = _pool_with("dmm")
        manager, switch = _routed(pool)
        manager.activate("vout")
        assert pool.holds_reservation("dmm")
        manager.deactivate_all()
        assert not pool.holds_reservation("dmm")
        assert switch.calls == ["close", "open"]

    def test_a_step_that_already_holds_the_instrument_keeps_it_after_the_route(self) -> None:
        pool = _pool_with("dmm")
        pool.reserve("dmm")
        manager, _ = _routed(pool)
        manager.activate("vout")
        manager.deactivate_all()
        assert pool.holds_reservation("dmm")

    def test_no_reservation_possible_refuses_to_close(self) -> None:
        pool = _empty_pool()  # the routed role was never attached
        manager, switch = _routed(pool)
        with pytest.raises(RouteConflictError, match="instrument 'dmm' is not connected"):
            manager.activate("vout")
        assert switch.calls == []


@pytest.fixture
def _tmp_lock_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path / "testerkit_home"))


@pytest.mark.usefixtures("_tmp_lock_dir")
class TestLockHelpers:
    def test_clear_holder_leaves_no_details(self) -> None:
        resource = _resource()
        meta = ResourceMeta(
            pid=1,
            session_id=uuid4(),
            station_definition="s",
            role="r",
            acquired_at=datetime.now(UTC),
            channel="7",
        )
        lock = acquire_resource(f"{resource}#ch#7", meta)
        assert [m.channel for m in owned_keys(f"{resource}#ch#")] == ["7"]
        clear_holder(f"{resource}#ch#7")
        release_resource(f"{resource}#ch#7", lock)
        assert owned_keys(f"{resource}#ch#") == []
        assert orphaned_keys(f"{resource}#ch#") == []

    def test_a_released_key_with_details_is_an_orphan(self) -> None:
        resource = _resource()
        meta = ResourceMeta(
            pid=1,
            session_id=uuid4(),
            station_definition="s",
            role="r",
            acquired_at=datetime.now(UTC),
            channel="7",
        )
        lock = acquire_resource(f"{resource}#ch#7", meta)
        # holder "died": details left behind
        release_resource(f"{resource}#ch#7", lock, keep_holder=True)
        assert owned_keys(f"{resource}#ch#") == []
        assert [m.channel for m in orphaned_keys(f"{resource}#ch#")] == ["7"]


@pytest.mark.usefixtures("_tmp_lock_dir")
class TestPoolWholeSwitch:
    """A step that reserves a switch role uses the whole switch (guard + whole-switch key)."""

    def _pool(self, monkeypatch: pytest.MonkeyPatch, resource: str) -> InstrumentPool:
        monkeypatch.setattr(
            "testerkit.instruments.pool.load_and_connect", lambda *a, **kw: _Switch()
        )
        monkeypatch.setattr(
            "testerkit.instruments.pool.verify_and_wrap", lambda driver, *a, **kw: driver
        )
        monkeypatch.setattr("testerkit.instruments.pool.check_identity", lambda *a, **kw: False)
        pool = _empty_pool()
        record = InstrumentRecord(role="mux", resource_name=resource, mocked=False)
        pool.connect("mux", record, StationInstrumentConfig(type="switch", resource_name=resource))
        return pool

    def test_connect_wraps_a_switch_role_in_the_guard(self, monkeypatch) -> None:
        pool = self._pool(monkeypatch, _resource())
        assert isinstance(pool.active["mux"], SwitchGuard)

    def test_reserve_takes_and_release_gives_back_the_whole_switch(self, monkeypatch) -> None:
        resource = _resource()
        pool = self._pool(monkeypatch, resource)
        pool.reserve("mux")
        assert [m.pid for m in owned_keys(f"{resource}#all")] != []
        pool.release_reservation("mux")
        assert owned_keys(f"{resource}#all") == []
        assert orphaned_keys(f"{resource}#all") == []


def test_11_teardown_opens_only_this_processs_routes(tmp_path: Path) -> None:
    """One process's teardown opens its own channels with ``open_channels``, never ``open_all``."""
    resource = _resource()
    left = _holding(tmp_path, "a", "mux", resource, channels=["101"])
    right = _holding(tmp_path, "b", "mux", resource, channels=["102"])
    proc_a, proc_b = start(left), start(right)
    wait_for(left.ready_path)
    wait_for(right.ready_path)
    _release(left)
    _join(proc_a)
    calls = [(c["call"], c["channels"]) for c in read_log(left.log_path)]
    assert ("open_channels", ["101"]) in calls
    assert not [c for c in calls if c[0] == "open_all"]
    assert ("open_channels", ["102"]) not in calls  # B's relay stays closed
    assert [m.channel for m in owned_keys(f"{resource}#ch#")] == ["102"]
    _release(right)
    _join(proc_b)


class _EventLog:
    def __init__(self) -> None:
        self.events: list = []

    def emit(self, event) -> None:
        self.events.append(event)


def _killed_owner(tmp_path: Path, resource: str, channel: str = "101") -> ChildSpec:
    """A child that closes *channel* and is then killed: its key is left orphaned."""
    victim = _holding(
        tmp_path, "dead", "mux", resource, channels=[channel], connection="rail_5v0", site="left"
    )
    proc = start(victim)
    wait_for(victim.ready_path)
    proc.kill()
    proc.join(30)
    return victim


def _manager_on(resource: str, switch: _Switch, log: _EventLog) -> RouteManager:
    connection = FixtureConnection(
        name="rail_3v3",
        instrument_role="dmm",
        instrument_channel="1",
        uut_pin="P1",
        route=SwitchRoute(switch_role="mux", channels=["101"]),
    )
    return RouteManager(
        connections={"rail_3v3": connection},
        instruments={"dmm": _Dmm(), "mux": switch},
        switch_resource_names={"mux": resource},
        event_log=log,
        lock_timeout=2.0,
    )


_MUX_DRIVER = """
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

    def disconnect(self):
        pass
"""


def _switch_project(pytester: pytest.Pytester, resource: str, test_source: str) -> None:
    pytester.makeini(
        "[pytest]\naddopts = -p no:testerkit -p testerkit.pytest_plugin\n"
        "asyncio_default_fixture_loop_scope = function\n"
    )
    (pytester.path / "drivers.py").write_text(_MUX_DRIVER)
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "stations").mkdir()
    (pytester.path / "stations" / "bench.yaml").write_text(
        "instruments:\n"
        "  dmm:\n    type: dmm\n    driver: drivers.Dmm\n    resource_name: R1\n"
        f"  mux:\n    type: switch\n    driver: drivers.Mux\n    resource_name: {resource}\n"
    )
    (pytester.path / "test_x.py").write_text(test_source)


# ``_tmp_lock_dir`` moves ``TESTERKIT_HOME`` under ``tmp_path`` (locks live there), so the
# data dir of the scratch session (and of the in-process RunsQuery) is under it too and its
# store daemons must be stopped.
@pytest.mark.usefixtures("_tmp_lock_dir", "stop_scratch_project_daemons")
class TestSessionOpensOrphansOnTheSwitchesItUses:
    def test_12_a_session_opens_a_dead_processs_channel_before_step_1_on_a_switch_it_uses(
        self, tmp_path: Path, pytester: pytest.Pytester
    ) -> None:
        resource = _resource()
        _killed_owner(tmp_path, resource)
        assert [m.channel for m in orphaned_keys(f"{resource}#ch#")] == ["101"]
        _switch_project(pytester, resource, "def test_x(mux):\n    pass\n")
        serial = uuid4().hex
        result = pytester.runpytest_subprocess(
            "--station-definition=bench", f"--uut-serial-number={serial}"
        )
        result.assert_outcomes(passed=1)
        log = (pytester.path / "mux.log").read_text()
        assert log.splitlines()[0] == "open ['101']"  # opened before anything else touched it
        assert orphaned_keys(f"{resource}#ch#") == []
        with RunsQuery() as rq:
            run = rq.list_recent(limit=1, uut_serial_number=serial, include_incomplete=True)[0]
        opened = EventStore.get_shared().events(
            session_id=UUID(str(run.session_id)), event_type="route.opened"
        )
        assert [(e["connection_name"], e["switch_role"], e["channels"]) for e in opened] == [
            ("rail_5v0", "mux", ["101"])
        ]

    def test_12_a_session_whose_tests_do_not_take_the_switch_leaves_its_orphans(
        self, tmp_path: Path, pytester: pytest.Pytester
    ) -> None:
        resource = _resource()
        _killed_owner(tmp_path, resource)
        _switch_project(pytester, resource, "def test_x(dmm):\n    pass\n")
        result = pytester.runpytest_subprocess(
            "--station-definition=bench", f"--uut-serial-number={uuid4().hex}"
        )
        result.assert_outcomes(passed=1)
        assert not (pytester.path / "mux.log").exists()
        assert [m.channel for m in orphaned_keys(f"{resource}#ch#")] == ["101"]
        # The orphan waits for a run that uses the switch: clear it for the next test.
        clear_holder(channel_key(resource, "101"))


def test_12_the_next_acquirer_opens_an_orphaned_channel_before_closing_it(tmp_path: Path) -> None:
    resource = _resource()
    switch, log = _Switch(), _EventLog()
    manager = _manager_on(resource, switch, log)  # built while nothing is orphaned
    assert switch.calls == []
    _killed_owner(tmp_path, resource)
    manager.activate("rail_3v3")
    assert switch.calls == ["open", "close"]
    assert [type(e).__name__ for e in log.events] == ["RouteOpened", "RouteClosed"]
    manager.deactivate_all()
    assert orphaned_keys(f"{resource}#ch#") == []


class _FailingOpenSwitch(_Switch):
    """Closes fine; opening raises (a VISA timeout) until ``fail_open`` is cleared."""

    def __init__(self) -> None:
        super().__init__()
        self.fail_open = True

    def open_channels(self, channels: list[str]) -> None:
        if self.fail_open:
            raise TimeoutError("VISA timeout")
        super().open_channels(channels)


def _two_routes(pool: InstrumentPool, switch: _Switch, resource: str | None = None) -> RouteManager:
    connections = {
        name: FixtureConnection(
            name=name,
            instrument_role="dmm",
            instrument_channel=channel,
            uut_pin=pin,
            route=SwitchRoute(switch_role="mux", channels=[channel]),
        )
        for name, channel, pin in (("a", "101", "PIN_A"), ("b", "102", "PIN_B"))
    }
    return RouteManager(
        connections=connections,
        instruments={"dmm": _Dmm(), "mux": switch},
        switch_resource_names={"mux": resource or _resource()},
        pool=pool,
    )


@pytest.mark.usefixtures("_tmp_lock_dir")
class TestFailedOpenReleasesEverything:
    def test_a_failed_open_leaves_the_channels_orphaned_and_gives_back_the_reservation(
        self,
    ) -> None:
        resource = _resource()
        pool = _pool_with("dmm")
        switch = _FailingOpenSwitch()
        manager = _two_routes(pool, switch, resource)
        manager.activate("a")
        with pytest.raises(TimeoutError):
            manager.deactivate("a")
        assert not pool.holds_reservation("dmm")
        assert [m.channel for m in orphaned_keys(f"{resource}#ch#")] == ["101"]
        # A second acquirer opens the orphaned channel before its own close.
        switch.fail_open = False
        second_switch = _Switch()
        second = _two_routes(_pool_with("dmm"), second_switch, resource)
        second.activate("a")
        assert second_switch.calls == ["open", "close"]
        second.deactivate("a")
        assert orphaned_keys(f"{resource}#ch#") == []
        manager.activate("a")  # the stale owner entry would refuse this
        manager.deactivate("a")

    def test_deactivate_all_continues_past_a_failure_and_reraises_it(self) -> None:
        pool = _pool_with("dmm")
        switch = _FailingOpenSwitch()
        manager = _two_routes(pool, switch)
        manager.activate("a")
        manager.activate("b")
        with pytest.raises(TimeoutError):
            manager.deactivate_all()
        assert manager.active_routes == {}
        assert not pool.holds_reservation("dmm")


class TestSwitchGuardForwardsWrites:
    def test_attribute_set_and_delete_reach_the_driver(self) -> None:
        driver = _Switch()
        guard = SwitchGuard(driver, _resource(), "mux")
        guard.timeout = 5000  # type: ignore[attr-defined]
        assert driver.timeout == 5000  # type: ignore[attr-defined]
        del guard.timeout  # type: ignore[attr-defined]
        assert not hasattr(driver, "timeout")


@pytest.mark.usefixtures("_tmp_lock_dir")
class TestPoolDisconnectReleasesTheWholeSwitch:
    def test_disconnect_drops_the_whole_switch_key_and_reservation(self, monkeypatch) -> None:
        resource = _resource()
        pool = TestPoolWholeSwitch()._pool(monkeypatch, resource)
        pool.reserve("mux")
        pool.disconnect("mux")
        assert owned_keys(f"{resource}#all") == []
        assert not pool.holds_reservation("mux")
        assert other_whole_switch_holders(resource) == []


class TestForPinAmbiguity:
    def test_two_routed_connections_on_one_pin_are_an_error(self) -> None:
        connections = {
            name: FixtureConnection(
                name=name,
                instrument_role=role,
                instrument_channel="1",
                uut_pin="VOUT",
                function=function,
                route=SwitchRoute(switch_role="mux", channels=[channel]),
            )
            for name, role, function, channel in (
                ("dc", "dmm", MeasurementFunction.DC_VOLTAGE, "101"),
                ("ac", "scope", MeasurementFunction.AC_VOLTAGE, "102"),
            )
        }
        manager = RouteManager(
            connections=connections,
            instruments={"dmm": _Dmm(), "scope": _Dmm(), "mux": _Switch()},
        )
        with pytest.raises(ConfigError, match="more than one connection"):
            with manager.for_pin("VOUT"):
                pass


class _RecordingPool(InstrumentPool):
    def __init__(self) -> None:
        super().__init__(session_id=uuid4(), event_log=None, channel_store=None)
        self.reserved: list[dict] = []
        self.released: list[dict] = []

    def reserve(self, role: str, timeout: float = 0, **kwargs) -> None:  # type: ignore[override]
        self.reserved.append(kwargs)
        super().reserve(role, timeout, **kwargs)

    def release_reservation(self, role: str, **kwargs) -> None:  # type: ignore[override]
        self.released.append(kwargs)
        super().release_reservation(role, **kwargs)


class _Scope:
    current_step_index = 4


class TestRouteReservationCarriesTheStep:
    def test_the_routed_reservation_and_release_name_the_step(self) -> None:
        pool = _RecordingPool()
        pool.records["dmm"] = InstrumentRecord(role="dmm", resource_name="", mocked=True)
        manager, _ = _routed(pool)
        set_current_run_scope(_Scope())  # type: ignore[arg-type]
        token = push_current_step(StepRecord(name="rail", retry=2))
        try:
            manager.activate("vout")
            manager.deactivate("vout")
        finally:
            reset_current_step(token)
            set_current_run_scope(None)
        assert pool.reserved == [{"step_index": 4, "step_retry": 2}]
        assert pool.released == [{"step_index": 4, "step_retry": 2}]


class TestReservationErrors:
    def test_a_role_that_is_not_connected_says_so(self) -> None:
        manager, _ = _routed(_empty_pool())
        with pytest.raises(RouteConflictError, match="instrument 'dmm' is not connected"):
            manager.activate("vout")
