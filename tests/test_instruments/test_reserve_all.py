"""What a step reserves before it starts: instruments, whole switches and switch channels,
all together, waiting for other sites without limit (owner ruling 2026-12-18).

Both protection paths are covered: the file-lock path (separate processes on one machine,
here two pools with their own session ids) and the served path (one ``InstrumentServer`` and a
``RemoteInstrumentProxy`` per role). Nothing here moves ``TESTERKIT_HOME`` off a temp dir.
"""

from __future__ import annotations

import multiprocessing
import os
import threading
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest
from filelock import FileLock, Timeout

from testerkit.instruments.locks import (
    ResourceInUse,
    ResourceMeta,
    _lock_dir,
    _sanitize_resource,
    acquire_resource,
    release_resource,
)
from testerkit.instruments.pool import InstrumentPool
from testerkit.instruments.route_manager import RouteConflictError, RouteManager
from testerkit.instruments.server import InstrumentServer, RemoteInstrumentProxy
from testerkit.instruments.switch import other_reservation_of
from testerkit.models.instrument import InstrumentRecord
from testerkit.models.station import StationInstrumentConfig
from testerkit.models.test_config import FixtureConnection, SwitchRoute

pytestmark = pytest.mark.xdist_group("test_reserve_all")

_HoldInChild = Callable[..., Callable[[], None]]


class _Switch:
    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []

    def close_channels(self, channels: list[str]) -> None:
        self.calls.append(("close", list(channels)))

    def open_channels(self, channels: list[str]) -> None:
        self.calls.append(("open", list(channels)))

    def open_all(self) -> None:
        self.calls.append(("open_all",))


@pytest.fixture(autouse=True)
def _locks_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path / "home"))


def _pool(session: UUID | None = None, **resources: str) -> InstrumentPool:
    """A pool with one real (file-locked) record per role; roles named ``mux*`` are switches."""
    pool = InstrumentPool(session_id=session or uuid4(), event_log=None, channel_store=None)
    for role, resource in resources.items():
        pool._records[role] = InstrumentRecord(role=role, resource_name=resource, mocked=False)
        if role.startswith("mux"):
            pool._switch_roles[role] = resource
    return pool


def _finishes(work: Callable[[], object], within: float = 2.0) -> bool:
    """True when *work* returns within *within* seconds (it never waits for anyone)."""
    done = threading.Event()

    def run() -> None:
        work()
        done.set()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return done.wait(within)


def _waits_until(work: Callable[[], object], release: Callable[[], None]) -> None:
    """*work* does not finish while it is blocked, and finishes once *release* has run."""
    done = threading.Event()

    def run() -> None:
        work()
        done.set()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    assert not done.wait(0.4), "it did not wait"
    release()
    assert done.wait(5.0), "it kept waiting after the other holder let go"


class _Holder:
    """The module's other process and the pipe to it; ``kill`` ends it and starts the next."""

    def __init__(self, context: Any) -> None:
        self._context = context
        self._start()

    def _start(self) -> None:
        self.pipe, child_end = self._context.Pipe()
        self.child = self._context.Process(target=_hold_child, args=(child_end,))
        self.child.start()

    def kill(self) -> None:
        self.child.kill()
        self.child.join(30)
        self._start()

    def stop(self) -> None:
        self.pipe.send(None)
        self.child.join(30)


@pytest.fixture(scope="module")
def _holder_process() -> Iterator[_Holder]:
    """One process for the module that holds what a test tells it to, one case at a time."""
    holder = _Holder(multiprocessing.get_context("spawn"))
    yield holder
    holder.stop()


@pytest.fixture
def _hold_in_child(_holder_process: Any) -> Callable[..., Callable[[], None]]:
    """Another process reserves what it is told and holds it until the returned function runs.

    A reservation is another site's only when another process holds it, so the file-lock path
    needs a real second process. The process lives for the whole module: each case hands it
    its own resource and this case's lock directory.
    """

    def hold(
        resource: str, *, channels: tuple[str, ...] = (), whole: bool = False, plain: bool = False
    ) -> Callable[[], None]:
        pipe = _holder_process.pipe
        pipe.send((os.environ["TESTERKIT_HOME"], resource, channels, whole, plain))
        assert pipe.poll(30), "the other process did not hold its reservation"
        assert pipe.recv() == "held"

        def let_go() -> None:
            pipe.send("release")
            assert pipe.poll(30), "the other process did not let go"
            assert pipe.recv() == "released"

        return let_go

    return hold


def _hold_child(pipe: Any) -> None:
    while (job := pipe.recv()) is not None:
        if job[0] == "wait":
            # Wait for a key without limit, as a site does; the test ends this process there.
            os.environ["TESTERKIT_HOME"] = job[1]
            acquire_resource(job[2], _holder(uuid4()), timeout=-1)
            pipe.send("got")
            pipe.recv()
            continue
        home, resource, channels, whole, plain = job
        os.environ["TESTERKIT_HOME"] = home
        if plain:
            pool = _pool(psu=resource)
            held = pool.reserve_all({"psu"})
        else:
            pool = _pool(mux=resource)
            held = pool.reserve_all(
                set(), switches={"mux"} if whole else (), channels={("mux", ch) for ch in channels}
            )
        pipe.send("held")
        pipe.recv()
        pool.release_all(held)
        pipe.send("released")


def _turn_held(key: str) -> bool:
    lock = FileLock(_lock_dir() / f"{_sanitize_resource(key)}.turn.lock")
    try:
        lock.acquire(timeout=0)
    except Timeout:
        return True
    lock.release()
    return False


class TestOneOrder:
    def test_instruments_by_resource_then_switches_whole_before_channels(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        pool = _pool(psu="ZZZ::1", dmm="AAA::1", mux1="M1", mux2="M2", mux3="M2")
        taken: list[tuple[str, ...]] = []
        monkeypatch.setattr(
            pool,
            "reserve",
            lambda role, timeout=0, **kw: taken.append(("role", role, str(timeout))),
        )
        monkeypatch.setattr(
            pool,
            "reserve_channels",
            lambda role, chans, timeout=-1: taken.append(("channels", role, *sorted(chans))),
        )
        held = pool.reserve_all(
            {"psu", "dmm"},
            switches={"mux1"},
            channels={("mux1", "5"), ("mux2", "3"), ("mux3", "1"), ("mux2", "1")},
        )
        # mux1 is taken whole, so its channel 5 is not taken again; mux2 and mux3 are one
        # switch (one resource) named by two roles, and its channels are taken once, sorted.
        assert taken == [
            ("role", "dmm", "0"),
            ("role", "psu", "0"),
            ("role", "mux1", "0"),
            ("channels", "mux2", "1", "3"),
        ]
        assert held.taken[-1] == ("mux2", ("1", "3"))

    def test_everything_is_released_when_a_later_take_fails(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        pool = _pool(dmm="AAA::1", psu="ZZZ::1")
        contender = _pool(dmm="AAA::1", psu="ZZZ::1")
        contender.reserve("psu", 0)
        real = pool.reserve

        def reserve(role: str, timeout: float = 0, **kw: Any) -> None:
            return real(role, 0 if role == "psu" else timeout, **kw)  # psu is busy: refuse

        monkeypatch.setattr(pool, "reserve", reserve)
        with pytest.raises(ResourceInUse):
            pool.reserve_all({"dmm", "psu"})
        assert not pool.holds_reservation("dmm")
        contender.reserve("dmm", 0)  # dmm was given back


class _Log:
    def __init__(self) -> None:
        self.events: list[Any] = []

    def emit(self, event: Any) -> None:
        self.events.append(event)


class TestAllTogether:
    """A step takes everything it lacks or waits holding none of it, and what it already holds
    never waits."""

    def test_a_step_waiting_for_one_instrument_keeps_the_others_free(
        self, _hold_in_child: _HoldInChild
    ) -> None:
        free, busy = f"AAA::{uuid4().hex}", f"ZZZ::{uuid4().hex}"
        let_go = _hold_in_child(busy, plain=True)
        pool = _pool(dmm=free, psu=busy)
        contender = _pool(dmm=free)
        done = threading.Event()

        def take() -> None:
            pool.reserve_all({"dmm", "psu"})
            done.set()

        threading.Thread(target=take, daemon=True).start()
        assert not done.wait(0.5), "it did not wait"
        # The dmm sorts before the psu, and the step is not holding it while it waits.
        assert _finishes(
            lambda: (contender.reserve("dmm", 0), contender.release_reservation("dmm"))
        )
        let_go()
        assert done.wait(10.0)
        assert pool.holds_reservation("dmm") and pool.holds_reservation("psu")

    def test_what_an_outer_level_holds_stays_and_is_not_waited_for(
        self, _hold_in_child: _HoldInChild
    ) -> None:
        outer, free, busy = (f"{n}::{uuid4().hex}" for n in ("MMM", "AAA", "ZZZ"))
        let_go = _hold_in_child(busy, plain=True)
        pool = _pool(scope=outer, dmm=free, psu=busy)
        pool.reserve_all({"scope"})
        contender = _pool(scope=outer, dmm=free)
        done = threading.Event()

        def take() -> None:
            pool.reserve_all({"scope", "dmm", "psu"})  # re-taking the scope never waits
            done.set()

        threading.Thread(target=take, daemon=True).start()
        assert not done.wait(0.5), "it did not wait"
        with pytest.raises(ResourceInUse):
            contender.reserve("scope", 0)  # the outer level still keeps it
        assert _finishes(
            lambda: (contender.reserve("dmm", 0), contender.release_reservation("dmm"))
        )
        let_go()
        assert done.wait(10.0)

    def test_an_interrupted_wait_leaves_only_the_outer_levels_held(
        self, _hold_in_child: _HoldInChild, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        outer, free, busy = (f"{n}::{uuid4().hex}" for n in ("MMM", "AAA", "ZZZ"))
        let_go = _hold_in_child(busy, plain=True)
        pool = _pool(scope=outer, dmm=free, psu=busy)
        pool.reserve_all({"scope"})
        real = pool._take_entry

        def take(role: str, group: tuple[str, ...], timeout: float, *rest: Any) -> None:
            if timeout < 0:
                raise KeyboardInterrupt  # Ctrl-C while it waits for the psu
            real(role, group, timeout, *rest)

        monkeypatch.setattr(pool, "_take_entry", take)
        try:
            with pytest.raises(KeyboardInterrupt):
                pool.reserve_all({"scope", "dmm", "psu"})
            assert pool.holds_reservation("scope")
            assert not pool.holds_reservation("dmm") and not pool.holds_reservation("psu")
            other = _pool(dmm=free)
            assert _finishes(lambda: (other.reserve("dmm", 0), other.release_reservation("dmm")))
        finally:
            let_go()

    def test_events_go_out_once_when_everything_was_taken(
        self, _hold_in_child: _HoldInChild
    ) -> None:
        free, busy = f"AAA::{uuid4().hex}", f"ZZZ::{uuid4().hex}"
        let_go = _hold_in_child(busy, plain=True)
        log = _Log()
        pool = _pool(dmm=free, psu=busy)
        pool._event_log = log  # type: ignore[assignment]
        waits, done = threading.Event(), threading.Event()

        def take() -> None:
            pool.reserve_all({"dmm", "psu"}, on_wait=lambda *_: waits.set())
            done.set()

        threading.Thread(target=take, daemon=True).start()
        assert waits.wait(10.0)  # on a busy machine its first try can come late
        assert not done.wait(0.5)
        assert log.events == []
        let_go()
        assert done.wait(10.0)
        assert sorted(e.event_type for e in log.events) == ["instrument.reserved"] * 2
        waited = {e.role: e.waited_seconds for e in log.events}
        assert waited["psu"] > 0.4 and waited["dmm"] < 0.05


class TestFileLockPath:
    def test_retaking_something_held_never_waits(self) -> None:
        pool = _pool(dmm="AAA::1", mux="M1")
        pool.reserve_all({"dmm"}, channels={("mux", "1")})
        assert _finishes(lambda: pool.reserve_all({"dmm"}, channels={("mux", "1")}))

    def test_two_roles_of_one_switch_never_refuse_each_other(self) -> None:
        pool = _pool(mux_a="M1", mux_b="M1")
        assert _finishes(lambda: pool.reserve_all(set(), switches={"mux_a", "mux_b"}))
        assert _finishes(lambda: pool.reserve_all(set(), channels={("mux_a", "1")}))

    def test_a_whole_switch_waits_for_another_sites_channel_then_runs(
        self, _hold_in_child: Any
    ) -> None:
        resource = f"FAKE::{uuid4().hex}::INSTR"
        let_go = _hold_in_child(resource, channels=("7",))
        whole = _pool(mux=resource)
        _waits_until(lambda: whole.reserve_all(set(), switches={"mux"}), let_go)
        assert whole.holds_reservation("mux")

    def test_channels_wait_for_another_sites_whole_switch(self, _hold_in_child: Any) -> None:
        resource = f"FAKE::{uuid4().hex}::INSTR"
        let_go = _hold_in_child(resource, whole=True)
        routed = _pool(mux=resource)
        _waits_until(lambda: routed.reserve_all(set(), channels={("mux", "7")}), let_go)

    def test_routes_that_do_not_overlap_are_held_side_by_side(self, _hold_in_child: Any) -> None:
        resource = f"FAKE::{uuid4().hex}::INSTR"
        let_go = _hold_in_child(resource, channels=("101",))
        right = _pool(mux=resource)
        try:
            assert _finishes(lambda: right.reserve_all(set(), channels={("mux", "102")}))
        finally:
            let_go()

    def test_overlapping_channels_wait_for_the_other_holder(self, _hold_in_child: Any) -> None:
        resource = f"FAKE::{uuid4().hex}::INSTR"
        let_go = _hold_in_child(resource, channels=("101", "102"))
        right = _pool(mux=resource)
        _waits_until(
            lambda: right.reserve_all(set(), channels={("mux", "102"), ("mux", "103")}), let_go
        )

    def test_a_channel_is_never_taken_for_one_whose_name_it_begins(
        self, _hold_in_child: Any
    ) -> None:
        resource = f"FAKE::{uuid4().hex}::INSTR"
        let_go = _hold_in_child(resource, channels=("10", "1A"))
        try:
            assert other_reservation_of(resource, "1") is None
            assert other_reservation_of(resource, "10") is not None
            pool = _pool(dmm=f"AAA::{uuid4().hex}", mux=resource)
            assert _finishes(lambda: pool.reserve_all({"dmm"}, channels={("mux", "1")}))
            switch = _Switch()
            manager = RouteManager(
                connections={
                    "vout": FixtureConnection(
                        name="vout",
                        instrument_role="dmm",
                        instrument_channel="1",
                        uut_pin="TP1",
                        route=SwitchRoute(switch_role="mux", channels=["1"]),
                    )
                },
                instruments={"dmm": object(), "mux": switch},
                session_id=pool.session_id,
                pool=pool,
                switch_resource_names={"mux": resource},
                lock_timeout=0.3,
            )
            assert _finishes(lambda: manager.activate("vout"), within=0.25)
            manager.deactivate_all()
        finally:
            let_go()

    def test_a_route_finds_its_instrument_and_channels_already_reserved(self) -> None:
        pool = _pool(dmm="AAA::1", mux="M1")
        switch = _Switch()
        manager = RouteManager(
            connections={
                "vout": FixtureConnection(
                    name="vout",
                    instrument_role="dmm",
                    instrument_channel="1",
                    uut_pin="TP1",
                    route=SwitchRoute(switch_role="mux", channels=["101"]),
                )
            },
            instruments={"dmm": object(), "mux": switch},
            session_id=pool.session_id,
            pool=pool,
            switch_resource_names={"mux": "M1"},
            lock_timeout=0.3,
        )
        pool.reserve_all({"dmm"}, channels={("mux", "101")})
        # Another site would wait on the reservation; this one closes at once.
        assert _finishes(lambda: manager.activate("vout"), within=0.25)
        manager.deactivate_all()
        assert switch.calls == [("close", ["101"]), ("open", ["101"])]

    def test_a_script_closing_a_channel_another_site_reserved_still_waits_then_errors(
        self, _hold_in_child: Any
    ) -> None:
        resource = f"FAKE::{uuid4().hex}::INSTR"
        let_go = _hold_in_child(resource, channels=("101",))
        script = _pool(dmm="AAA::1", mux=resource)
        manager = RouteManager(
            connections={
                "vout": FixtureConnection(
                    name="vout",
                    instrument_role="dmm",
                    instrument_channel="1",
                    uut_pin="TP1",
                    route=SwitchRoute(switch_role="mux", channels=["101"]),
                )
            },
            instruments={"dmm": object(), "mux": _Switch()},
            session_id=script.session_id,
            pool=script,
            switch_resource_names={"mux": resource},
            lock_timeout=0.3,
        )
        try:
            with pytest.raises(RouteConflictError, match="Waited 0.3 s"):
                manager.activate("vout")
        finally:
            let_go()


def _holder(session: UUID, pid: int | None = None) -> ResourceMeta:
    return ResourceMeta(
        pid=os.getpid() if pid is None else pid,
        session_id=session,
        station_definition="bench",
        role="mux",
        acquired_at=datetime.now(UTC),
    )


@pytest.fixture
def served() -> Iterator[InstrumentServer]:
    unique = uuid4().hex  # a served resource holds the machine's lock file
    server = InstrumentServer(
        {"mux_a": _Switch(), "mux_b": _Switch(), "dmm": object()},
        resources={"mux_a": f"M1-{unique}", "mux_b": f"M1-{unique}", "dmm": f"AAA-{unique}"},
        concurrent_roles={"mux_a", "mux_b"},
    )
    server.start()
    yield server
    server.stop(force=True)


def _proxy(server: InstrumentServer, role: str) -> RemoteInstrumentProxy:
    assert server.address is not None
    return RemoteInstrumentProxy(server.address, role)


@pytest.fixture
def served_pair() -> Iterator[InstrumentServer]:
    unique = uuid4().hex
    server = InstrumentServer(
        {"dmm": object(), "psu": object()},
        resources={"dmm": f"AAA-{unique}", "psu": f"ZZZ-{unique}"},
    )
    server.start()
    yield server
    server.stop(force=True)


class TestAStepNeedingTwoIsNotStarved:
    """A step that needs two instruments, against sites that each need one and take it again at
    once after every use, so the instrument is never free for long. Measured: the step gets both
    within a second or two (see the printed waits); the bound here is generous."""

    def test_the_step_gets_both_while_each_is_taken_again_at_once(self) -> None:
        dmm, psu = f"AAA::{uuid4().hex}", f"ZZZ::{uuid4().hex}"
        stop = threading.Event()

        def cycle(role: str, pool: InstrumentPool) -> None:
            while not stop.is_set():
                held = pool.reserve_all({role})
                time.sleep(0.02)
                pool.release_all(held)

        users = [
            threading.Thread(target=cycle, args=(role, pool), daemon=True)
            for role, pool in (("dmm", _pool(dmm=dmm)), ("psu", _pool(psu=psu)))
        ]
        for user in users:
            user.start()
        step = _pool(dmm=dmm, psu=psu)
        waits: list[float] = []
        outcome: list[BaseException] = []

        def run_step() -> None:
            try:
                for _ in range(10):
                    started = time.monotonic()
                    held = step.reserve_all({"dmm", "psu"})
                    waits.append(time.monotonic() - started)
                    step.release_all(held)
                    time.sleep(0.02)
            except BaseException as exc:  # noqa: BLE001
                outcome.append(exc)

        worker = threading.Thread(target=run_step, daemon=True)
        worker.start()
        worker.join(60)
        stop.set()
        print(f"waits for both: max {max(waits, default=-1):.2f}s, all {waits}")
        assert not worker.is_alive(), f"the step never got both: {waits}"
        assert not outcome, outcome
        assert len(waits) == 10


class TestServedPathAllTogether:
    def test_a_step_waiting_for_one_instrument_keeps_the_others_free(
        self, served_pair: InstrumentServer
    ) -> None:
        pool = InstrumentPool(session_id=uuid4(), event_log=None, channel_store=None)
        for role in ("dmm", "psu"):
            pool._records[role] = InstrumentRecord(role=role, resource_name=role.upper())
            pool._remote_proxies[role] = _proxy(served_pair, role)
        other = _proxy(served_pair, "psu")
        other.reserve(-1, holder=_holder(uuid4()))
        done = threading.Event()
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv("_TESTERKIT_INSTRUMENT_SERVER", "127.0.0.1:1")
            patch.setenv("_TESTERKIT_SHARED_ROLES", "dmm,psu")

            def take() -> None:
                pool.reserve_all({"dmm", "psu"})
                done.set()

            threading.Thread(target=take, daemon=True).start()
            assert not done.wait(0.5), "it did not wait"
            stranger = _proxy(served_pair, "dmm")
            assert _finishes(lambda: stranger.reserve(0, holder=_holder(uuid4())))
            stranger.release_reservation()
            other.release_reservation()
            assert done.wait(10.0)
            assert pool.holds_reservation("dmm") and pool.holds_reservation("psu")


class TestServedPath:
    def test_two_roles_of_one_switch_in_one_session_never_refuse_each_other(
        self, served: InstrumentServer
    ) -> None:
        session = uuid4()
        first, second = _proxy(served, "mux_a"), _proxy(served, "mux_b")
        first.reserve(-1, holder=_holder(session))
        assert _finishes(lambda: second.reserve(-1, holder=_holder(session)))
        stranger = _proxy(served, "mux_a")
        with pytest.raises(RouteConflictError):
            stranger.reserve(0, holder=_holder(uuid4()))
        # Channels reserved through one role are closed through the other.
        first.reserve_channels(["1"], _holder(session), -1)
        assert second.close_route(["1"], _holder(session), 0.2) is None
        assert stranger.close_route(["1"], _holder(uuid4()), 0.1) is not None

    def test_a_channel_is_never_taken_for_one_whose_name_it_begins(
        self, served: InstrumentServer
    ) -> None:
        ten, one = _proxy(served, "mux_a"), _proxy(served, "mux_a")
        ten.reserve_channels(["10", "1A"], _holder(uuid4()), -1)
        assert _finishes(lambda: one.reserve_channels(["1"], _holder(uuid4()), -1))
        assert one.close_route(["1"], _holder(uuid4()), 0.2) is None

    def test_a_whole_switch_waits_for_another_clients_channel_then_runs(
        self, served: InstrumentServer
    ) -> None:
        owner, whole = _proxy(served, "mux_a"), _proxy(served, "mux_a")
        owner.reserve_channels(["7"], _holder(uuid4()), -1)
        _waits_until(
            lambda: whole.reserve(-1, holder=_holder(uuid4())),
            lambda: owner.release_channels(["7"]),
        )

    def test_channels_wait_for_another_clients_whole_switch(self, served: InstrumentServer) -> None:
        whole, routed = _proxy(served, "mux_a"), _proxy(served, "mux_a")
        whole.reserve(-1, holder=_holder(uuid4()))
        _waits_until(
            lambda: routed.reserve_channels(["7"], _holder(uuid4()), -1),
            lambda: whole.release_reservation(),
        )

    def test_routes_that_do_not_overlap_are_held_side_by_side(
        self, served: InstrumentServer
    ) -> None:
        left, right = _proxy(served, "mux_a"), _proxy(served, "mux_a")
        left.reserve_channels(["101"], _holder(uuid4()), -1)
        assert _finishes(lambda: right.reserve_channels(["102"], _holder(uuid4()), -1))

    def test_overlapping_channels_wait_for_the_other_holder(self, served: InstrumentServer) -> None:
        left, right = _proxy(served, "mux_a"), _proxy(served, "mux_a")
        left.reserve_channels(["101", "102"], _holder(uuid4()), -1)
        _waits_until(
            lambda: right.reserve_channels(["102", "103"], _holder(uuid4()), -1),
            lambda: left.release_channels(["101", "102"]),
        )

    def test_a_departing_client_gives_its_reservations_back(self, served: InstrumentServer) -> None:
        gone, waiting = _proxy(served, "mux_a"), _proxy(served, "mux_a")
        gone.reserve_channels(["7"], _holder(uuid4()), -1)
        _waits_until(
            lambda: waiting.reserve(-1, holder=_holder(uuid4())),
            lambda: gone.disconnect(),
        )

    def test_a_pool_reserves_a_served_switchs_channels(self, served: InstrumentServer) -> None:
        pool = InstrumentPool(session_id=uuid4(), event_log=None, channel_store=None)
        proxy = _proxy(served, "mux_a")
        pool._records["mux_a"] = InstrumentRecord(role="mux_a", resource_name="M1")
        pool._remote_proxies["mux_a"] = proxy
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv("_TESTERKIT_INSTRUMENT_SERVER", "127.0.0.1:1")
            patch.setenv("_TESTERKIT_SHARED_ROLES", "mux_a")
            held = pool.reserve_all(set(), channels={("mux_a", "5")})
            rival = _proxy(served, "mux_a")
            assert rival.close_route(["5"], _holder(uuid4()), 0.1) is not None
            pool.release_all(held)
            assert rival.close_route(["5"], _holder(uuid4()), 0.1) is None


class TestAKilledWaiter:
    def test_a_killed_waiter_frees_its_turn(self, _holder_process: _Holder) -> None:
        key = f"KW::{uuid4().hex}"
        holder = acquire_resource(key, _holder(uuid4()), timeout=0)
        _holder_process.pipe.send(("wait", os.environ["TESTERKIT_HOME"], key))
        deadline = time.monotonic() + 30
        while not _turn_held(key):
            assert time.monotonic() < deadline, "the other process never waited for its turn"
            time.sleep(0.05)
        _holder_process.kill()  # the other process dies while it waits
        deadline = time.monotonic() + 10
        while _turn_held(key):
            assert time.monotonic() < deadline, "the dead waiter kept its turn"
            time.sleep(0.05)
        release_resource(key, holder)
        release_resource(key, acquire_resource(key, _holder(uuid4()), timeout=0))


class TestMockedRolesTakeTurnsThroughTheServer:
    """Two sites with the same mocked roles: the server grants the turns (`mock:<role>`, no lock
    file, no driver), and each site keeps its own stand-in."""

    @pytest.fixture
    def sites(self) -> Iterator[tuple[InstrumentPool, InstrumentPool, InstrumentServer]]:
        server = InstrumentServer(
            {"dmm": Mock(), "mux": Mock()},
            resources={"dmm": f"AAA-{uuid4().hex}", "mux": f"MMM-{uuid4().hex}"},
            concurrent_roles={"mux"},
            mocked_roles={"dmm", "mux"},
        )
        server.start()
        configs = {
            "dmm": StationInstrumentConfig(type="dmm", mock=True),
            "mux": StationInstrumentConfig(type="switch", mock=True),
        }
        pools: list[InstrumentPool] = []
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv("_TESTERKIT_INSTRUMENT_SERVER", server.address_str)
            patch.setenv("_TESTERKIT_SHARED_ROLES", "dmm,mux")
            for _ in range(2):
                pool = InstrumentPool(session_id=uuid4(), event_log=None, channel_store=None)
                for role, config in configs.items():
                    record = InstrumentRecord(
                        role=role, resource_name=f"{role.upper()}::1", mocked=True
                    )
                    pool.connect(role, record, config)
                pools.append(pool)
            yield pools[0], pools[1], server
            for pool in pools:
                for role in configs:
                    pool.disconnect(role)
        server.stop(force=True)

    def test_a_mocked_role_is_held_by_one_site_at_a_time_without_a_lock_file(
        self, sites: tuple[InstrumentPool, InstrumentPool, InstrumentServer]
    ) -> None:
        first, second, _ = sites
        before = sorted(p.name for p in _lock_dir().iterdir())
        first.reserve("dmm")
        with pytest.raises(ResourceInUse):
            second.reserve("dmm", timeout=0)
        assert sorted(p.name for p in _lock_dir().iterdir()) == before
        first.release_reservation("dmm")
        second.reserve("dmm", timeout=0)
        second.release_reservation("dmm")

    def test_each_site_keeps_its_own_stand_in(
        self, sites: tuple[InstrumentPool, InstrumentPool, InstrumentServer]
    ) -> None:
        first, second, _ = sites
        assert first._active["dmm"] is not second._active["dmm"]
        first._active["dmm"].fetch = lambda: 1.0  # a faked method on this site only
        assert first._active["dmm"].fetch() == 1.0
        assert second._active["dmm"].fetch() != 1.0

    def test_opening_all_routes_of_a_mocked_switch_is_refused_while_another_site_uses_one(
        self, sites: tuple[InstrumentPool, InstrumentPool, InstrumentServer]
    ) -> None:
        first, second, _ = sites
        first.reserve_channels("mux", ["1"])
        with pytest.raises(RouteConflictError):
            second._active["mux"].open_all()
        first.release_channels("mux", ["1"])
        second._active["mux"].open_all()
