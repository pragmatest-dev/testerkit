"""Switch protection (Y48): per-channel ownership, the command gate, the reservation.

A closed route is owned per channel across processes, keyed by the switch's
RESOURCE NAME (never the role name). Spawned children share one fake switch (a
log file) and unique ``FAKE::<uuid>::INSTR`` resource names; nothing moves
``TESTERKIT_HOME``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest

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
from testerkit.models.instrument import InstrumentRecord
from testerkit.models.test_config import FixtureConnection, SwitchRoute
from tests.test_instruments.switch_children import (
    ChildSpec,
    go_when_armed,
    read_log,
    read_result,
    start,
    wait_for,
)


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
    pool.records[role] = InstrumentRecord(
        role=role, instrument_id=role, resource_name="", mocked=True
    )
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
        with pytest.raises(RouteConflictError, match="this step does not hold instrument 'dmm'"):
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
            station_id="s",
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
            station_id="s",
            role="r",
            acquired_at=datetime.now(UTC),
            channel="7",
        )
        lock = acquire_resource(f"{resource}#ch#7", meta)
        release_resource(f"{resource}#ch#7", lock)  # holder "died": details left behind
        assert owned_keys(f"{resource}#ch#") == []
        assert [m.channel for m in orphaned_keys(f"{resource}#ch#")] == ["7"]
