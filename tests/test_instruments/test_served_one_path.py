"""One address, one path: the instrument server, not the sites, holds a served address's lock file.

Each test is the reproduction of a review finding (F1 to F10 and the skipped-file case). The
server runs in the test process, with its own resource name per test (the machine's lock files
are shared). Tests that depend on timing say so in their docstring.
"""

from __future__ import annotations

import os
import random
import signal
import subprocess
import sys
import textwrap
import threading
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from multiprocessing.connection import Client
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from filelock import FileLock, Timeout

from testerkit.connect import StationConnection
from testerkit.data.data_dir import resolve_data_dir
from testerkit.execution.sites import roles_to_serve
from testerkit.instruments.locks import (
    ResourceInUse,
    ResourceMeta,
    _lock_dir,
    _sanitize_resource,
    acquire_resource,
    release_resource,
)
from testerkit.instruments.pool import SERVER_ENV, SHARED_ROLES_ENV, InstrumentPool
from testerkit.instruments.server import (
    _CANCEL,
    _RESERVE,
    InstrumentServer,
    RemoteInstrumentProxy,
    ReserveRequest,
)
from testerkit.instruments.switch import channel_key, gate_key
from testerkit.models.instrument import InstrumentRecord
from testerkit.models.station import StationDefinition, StationInstrumentConfig
from tests.polling import wait_until


class _Dmm:
    def __init__(self) -> None:
        self.in_call = False

    def read(self) -> float:
        return 1.0

    def echo(self, value: Any) -> Any:
        return value

    def slow(self, seconds: float) -> str:
        self.in_call = True
        try:
            time.sleep(seconds)
        finally:
            self.in_call = False
        return "slow"

    def disconnect(self) -> None:
        pass


class _Mux:
    def __init__(self) -> None:
        self.closed: set[str] = set()

    def close_channels(self, channels: list[str]) -> None:
        self.closed |= set(channels)

    def open_channels(self, channels: list[str]) -> None:
        self.closed -= set(channels)

    def open_all(self) -> None:
        self.closed.clear()

    def disconnect(self) -> None:
        pass


def _addr(server: InstrumentServer) -> tuple[str, int]:
    assert server.address is not None
    return server.address


def _meta(role: str = "x", site: str = "") -> ResourceMeta:
    return ResourceMeta(
        pid=os.getpid(),
        session_id=uuid4(),
        station_definition="bench",
        role=role,
        acquired_at=datetime.now(UTC),
        site=site,
    )


def _is_free(key: str) -> bool:
    lock = FileLock(_lock_dir() / f"{_sanitize_resource(key)}.lock")
    try:
        lock.acquire(timeout=0)
    except Timeout:
        return False
    lock.release()
    return True


@pytest.fixture(autouse=True)
def _home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path / "home"))


def _config(kind: str, resource: str) -> StationInstrumentConfig:
    return StationInstrumentConfig(
        type="switch" if kind == "sw" else "psu", driver="x.Y", resource_name=resource
    )


class _Rig:
    """A server over the roles a launch would serve, and a pool that reaches them through it."""

    def __init__(
        self,
        roles: dict[str, tuple[str, str]],
        shared: set[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        self.roles = roles
        configs = {role: _config(kind, res) for role, (res, kind) in roles.items()}
        self.served = roles_to_serve(shared, configs)
        drivers: dict[str, Any] = {}
        by_resource: dict[str, Any] = {}
        for role in sorted(self.served):
            resource, kind = roles[role]
            drivers[role] = by_resource.setdefault(resource, _Mux() if kind == "sw" else _Dmm())
        self.server = InstrumentServer(
            drivers,
            resources={role: roles[role][0] for role in self.served},
            concurrent_roles={role for role in self.served if roles[role][1] == "sw"},
        )
        self.server.start()
        self.drivers = drivers
        os.environ[SERVER_ENV] = self.server.address_str
        os.environ[SHARED_ROLES_ENV] = ",".join(sorted(self.served))
        self.pool = InstrumentPool(uuid4(), None, None, station_definition="bench")
        # A role no site serves is connected by the site itself, to the same instrument.
        for role, (resource, kind) in roles.items():
            drivers.setdefault(
                role, by_resource.setdefault(resource, _Mux() if kind == "sw" else _Dmm())
            )
        monkeypatch.setattr(
            "testerkit.instruments.pool.load_and_connect",
            lambda record, **_: drivers[record.role],
        )
        monkeypatch.setattr("testerkit.instruments.pool.verify_and_wrap", lambda d, *a, **kw: d)
        for role, (resource, kind) in roles.items():
            self.pool.connect(
                role,
                InstrumentRecord(role=role, resource_name=resource, driver="x.Y"),
                configs[role],
            )

    def close(self) -> None:
        os.environ.pop(SERVER_ENV, None)
        os.environ.pop(SHARED_ROLES_ENV, None)
        self.pool.disconnect_all()
        self.server.stop(force=True)


@pytest.fixture
def rigs(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., _Rig]]:
    made: list[_Rig] = []

    def build(roles: dict[str, tuple[str, str]], shared: set[str]) -> _Rig:
        made.append(_Rig(roles, shared, monkeypatch))
        return made[-1]

    yield build
    for rig in made:
        rig.close()


def _within(seconds: float, work: Callable[[], Any]) -> bool:
    """True when *work* returns within *seconds*; a worker still waiting is left behind."""
    done = threading.Event()
    threading.Thread(target=lambda: (work(), done.set()), daemon=True).start()
    return done.wait(seconds)


# -- the launch's rule ------------------------------------------------------------------------


def test_every_real_role_at_a_served_address_is_served() -> None:
    configs = {
        "a": StationInstrumentConfig(type="psu", driver="x.Y", resource_name="R1"),
        "b": StationInstrumentConfig(type="psu", driver="x.Y", resource_name="R1"),
        "m": StationInstrumentConfig(type="psu", driver="x.Y", resource_name="R1", mock=True),
        "c": StationInstrumentConfig(type="psu", driver="x.Y", resource_name="R2"),
        "d": StationInstrumentConfig(type="psu", driver="x.Y"),
    }
    assert roles_to_serve({"a"}, configs) == {"a", "b"}
    assert roles_to_serve(set(), configs) == set()
    assert roles_to_serve({"d"}, configs) == {"d"}


# -- F1: the session that starts the server is a client of it ----------------------------------


def test_f1_a_client_of_start_instrument_server_gets_the_instrument(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("testerkit.instruments.pool.load_and_connect", lambda *a, **kw: _Dmm())
    monkeypatch.setattr("testerkit.instruments.pool.verify_and_wrap", lambda d, *a, **kw: d)
    resource = f"R1::{uuid4().hex}"
    station = StationDefinition(
        id="bench",
        name="Bench",
        instruments={"dmm": StationInstrumentConfig(type="generic", resource_name=resource)},
    )
    with StationConnection(station, data_dir=resolve_data_dir(), mock=False) as conn:
        host, port = conn.start_instrument_server({"dmm"}).rsplit(":", 1)
        # The client is another process (a launched site), as it is in a real run.
        client = subprocess.run(
            [
                sys.executable,
                "-c",
                textwrap.dedent(
                    f"""
                    import os
                    from datetime import UTC, datetime
                    from uuid import uuid4
                    from testerkit.instruments.locks import ResourceMeta
                    from testerkit.instruments.server import RemoteInstrumentProxy
                    x = RemoteInstrumentProxy(({host!r}, {int(port)}), "dmm")
                    x.reserve(timeout=3, holder=ResourceMeta(pid=os.getpid(), session_id=uuid4(),
                        station_definition="b", role="dmm", acquired_at=datetime.now(UTC)))
                    x.release_reservation()
                    print("granted")
                    """
                ),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert "granted" in client.stdout, client.stderr[-400:]
        # Main's behaviour stays: other processes are kept out for as long as the server runs.
        assert not _is_free(resource)
    assert _is_free(resource)


# -- F2 and the skipped-file case: one owner of the address ------------------------------------


def test_f2_an_outer_level_keeps_the_address_while_a_step_inside_takes_both_names(
    rigs: Callable[..., _Rig],
) -> None:
    resource = f"R2::{uuid4().hex}"
    rig = rigs({"a_served": (resource, "d"), "b_local": (resource, "d")}, {"a_served"})
    outer = rig.pool.reserve_all(["b_local"])
    assert not _is_free(resource)
    step = rig.pool.reserve_all(["a_served", "b_local"])
    rig.pool.release_all(step)
    assert rig.pool.holds_reservation("b_local")
    assert not _is_free(resource), "the outer level lost the lock file"
    rig.pool.release_all(outer)
    assert _is_free(resource)


def test_the_address_stays_locked_whichever_role_is_released_first(
    rigs: Callable[..., _Rig],
) -> None:
    resource = f"R10::{uuid4().hex}"
    rig = rigs({"a_served": (resource, "d"), "b_local": (resource, "d")}, {"a_served"})
    rig.pool.reserve("b_local", 0)
    rig.pool.reserve("a_served", 0)
    rig.pool.release_reservation("b_local")
    with pytest.raises(ResourceInUse):  # a separate run is still refused
        acquire_resource(resource, _meta(), timeout=0)
    rig.pool.release_reservation("a_served")
    assert _is_free(resource)


# -- F3: one client never waits for itself on a switch with two roles ---------------------------

_SWITCH_CASES = {
    "whole: both roles in one step": lambda p: p.reserve_all([], ["sw_served", "sw_local"]),
    "outer local whole, step served whole": lambda p: (
        p.reserve_all([], ["sw_local"]),
        p.reserve_all([], ["sw_served"]),
    ),
    "outer local channel, step served same channel": lambda p: (
        p.reserve_all([], [], [("sw_local", "1")]),
        p.reserve_all([], [], [("sw_served", "1")]),
    ),
    "outer served channel, step local same channel": lambda p: (
        p.reserve_all([], [], [("sw_served", "1")]),
        p.reserve_all([], [], [("sw_local", "1")]),
    ),
    "outer local channel, step served whole": lambda p: (
        p.reserve_all([], [], [("sw_local", "1")]),
        p.reserve_all([], ["sw_served"]),
    ),
    "outer served channel, step local whole": lambda p: (
        p.reserve_all([], [], [("sw_served", "1")]),
        p.reserve_all([], ["sw_local"]),
    ),
}


@pytest.mark.parametrize("case", list(_SWITCH_CASES))
def test_f3_two_roles_on_one_switch_never_make_a_client_wait_for_itself(
    case: str, rigs: Callable[..., _Rig]
) -> None:
    """Depends on a 4 s allowance only to tell a hang from an answer; each case answers at once."""
    resource = f"R3::{uuid4().hex}"
    rig = rigs({"sw_served": (resource, "sw"), "sw_local": (resource, "sw")}, {"sw_served"})
    assert _within(4, lambda: _SWITCH_CASES[case](rig.pool)), f"{case}: still waiting"


# -- F4: a dead site's clean-up does not undo the next site's route ------------------------------


def test_f4_a_dead_sites_cleanup_does_not_open_the_next_sites_relay(
    rigs: Callable[..., _Rig], tmp_path: Path
) -> None:
    """Depends on three short pauses (the order of a separate run, a death and a wait)."""
    resource = f"R6::{uuid4().hex}"
    rig = rigs({"sw": (resource, "sw")}, {"sw"})
    mux: _Mux = rig.drivers["sw"]
    host, port = rig.server.address_str.rsplit(":", 1)
    script = tmp_path / "site_a.py"
    script.write_text(
        textwrap.dedent(
            f"""
            import os, time
            from datetime import UTC, datetime
            from uuid import uuid4
            from testerkit.instruments.locks import ResourceMeta
            from testerkit.instruments.server import RemoteInstrumentProxy
            x = RemoteInstrumentProxy(({host!r}, {int(port)}), "sw")
            meta = ResourceMeta(pid=os.getpid(), session_id=uuid4(), station_definition="b",
                role="sw", acquired_at=datetime.now(UTC), site="A")
            print(x.close_route(["1"], meta, 5), flush=True)
            time.sleep(60)
            """
        )
    )
    site_a = subprocess.Popen([sys.executable, str(script)], stdout=subprocess.PIPE, text=True)
    assert site_a.stdout is not None
    site_a.stdout.readline()
    gate = acquire_resource(gate_key(resource), _meta("sep"), timeout=5)
    proxy_b = RemoteInstrumentProxy(_addr(rig.server), "sw")
    answer: dict[str, Any] = {}
    thread = threading.Thread(
        target=lambda: answer.update(r=proxy_b.close_route(["1"], _meta("sw", "B"), 20))
    )
    thread.start()
    time.sleep(0.5)
    site_a.kill()
    site_a.wait()
    site_a.stdout.close()
    time.sleep(0.5)
    release_resource(gate_key(resource), gate)
    thread.join(10)
    wait_until(lambda: answer.get("r", "unset") is None, timeout=5, what="B told closed")
    time.sleep(0.5)
    assert mux.closed == {"1"}, "the dead site's clean-up opened the relay B closed"
    assert not _is_free(channel_key(resource, "1")), "B's channel key was freed"


# -- F5: a separate run is not starved by two sites taking turns -------------------------------


def test_f5_a_separate_run_gets_in_before_two_alternating_sites_finish(
    rigs: Callable[..., _Rig], tmp_path: Path
) -> None:
    """Depends on the sites alternating for up to 400 rounds; the outcome is who is first."""
    resource = f"R4::{uuid4().hex}"
    rig = rigs({"dmm": (resource, "d")}, {"dmm"})
    rounds_done = []
    got_in = threading.Event()

    def site() -> None:
        proxy = RemoteInstrumentProxy(_addr(rig.server), "dmm")
        holder = _meta("dmm")
        for _ in range(400):
            if got_in.is_set():
                break
            proxy.reserve(-1, holder=holder)
            time.sleep(0.01)
            proxy.release_reservation()
        rounds_done.append(1)

    sites = [threading.Thread(target=site) for _ in range(2)]
    for thread in sites:
        thread.start()
    while _is_free(resource):
        time.sleep(0.005)
    sites_finished_first = False
    try:
        lock = acquire_resource(resource, _meta("separate"), timeout=20)
        sites_finished_first = len(rounds_done) == 2
        release_resource(resource, lock)
    except ResourceInUse:
        sites_finished_first = True  # starved for 20 s
    got_in.set()
    for thread in sites:
        thread.join(30)
    assert not sites_finished_first, "the separate run waited until both sites had stopped"


# -- F6 and F7: an interrupted client --------------------------------------------------------


def test_f6_a_reservation_granted_before_the_cancel_is_given_back(
    rigs: Callable[..., _Rig],
) -> None:
    resource = f"R7::{uuid4().hex}"
    rig = rigs({"dmm": (resource, "d")}, {"dmm"})
    conn = Client(_addr(rig.server), family="AF_INET")
    conn.send((_RESERVE, ReserveRequest(role="dmm", timeout=-1, holder=_meta("dmm"))))
    assert conn.recv()[0] == "ok"  # granted
    conn.send((_CANCEL, None))  # then "I do not want it"
    other = RemoteInstrumentProxy(_addr(rig.server), "dmm")

    def reserved() -> bool | None:
        try:
            other.reserve(0, holder=_meta("dmm"))
        except ResourceInUse:
            return None
        return True

    wait_until(reserved, timeout=5, what="the granted reservation to be given back")
    conn.close()


def test_f7_every_reply_belongs_to_its_request_across_many_interrupts(
    rigs: Callable[..., _Rig],
) -> None:
    """Interrupts at random moments (seeded). The outcome is the count of wrong answers: none."""
    resource = f"R5::{uuid4().hex}"
    rig = rigs({"dmm": (resource, "d")}, {"dmm"})
    random.seed(1)
    hits = 0

    def interrupt(*_: Any) -> None:
        raise KeyboardInterrupt

    previous = signal.signal(signal.SIGALRM, interrupt)
    proxy = RemoteInstrumentProxy(_addr(rig.server), "dmm")
    echo = proxy.echo
    wrong = 0
    counter = 0
    try:
        for attempt in range(300):
            try:
                signal.setitimer(signal.ITIMER_REAL, random.uniform(0.002, 0.006), 0.05)
                while True:
                    counter += 1
                    echo(counter)
            except KeyboardInterrupt:
                hits += 1
            finally:
                signal.setitimer(signal.ITIMER_REAL, 0)
            for index in range(3):
                token = f"{attempt}-{index}"
                try:
                    if echo(token) != token:
                        wrong += 1
                except KeyboardInterrupt:  # a stray timer tick
                    pass
    finally:
        signal.signal(signal.SIGALRM, previous)
    assert hits > 100 and wrong == 0, f"{wrong} wrong answers in {hits} interrupts"


# -- F8: a forced stop never frees the file while a driver call is running ----------------------


def test_f8_the_file_stays_held_while_a_driver_call_runs_after_a_forced_stop(
    tmp_path: Path,
) -> None:
    resource = f"R13::{uuid4().hex}"
    driver = _Dmm()
    server = InstrumentServer({"dmm": driver}, resources={"dmm": resource})
    server.start()
    host, port = server.address_str.rsplit(":", 1)
    client = subprocess.Popen(
        [
            sys.executable,
            "-c",
            textwrap.dedent(
                f"""
                import os
                from datetime import UTC, datetime
                from uuid import uuid4
                from testerkit.instruments.locks import ResourceMeta
                from testerkit.instruments.server import RemoteInstrumentProxy
                x = RemoteInstrumentProxy(({host!r}, {int(port)}), "dmm")
                x.reserve(0, holder=ResourceMeta(pid=os.getpid(), session_id=uuid4(),
                    station_definition="b", role="dmm", acquired_at=datetime.now(UTC)))
                x.slow(3)
                """
            ),
        ]
    )
    wait_until(lambda: driver.in_call, timeout=30, what="the call to start")
    client.kill()
    client.wait()
    bad: list[int] = []
    done = threading.Event()

    def probe() -> None:
        while not done.is_set():
            if _is_free(resource) and driver.in_call:
                bad.append(1)
            time.sleep(0.01)

    thread = threading.Thread(target=probe)
    thread.start()
    server.stop(force=True)
    time.sleep(0.1)
    done.set()
    thread.join()
    assert bad == [], "the file was free while the driver was in the dead site's call"


# -- F9: a mock never takes a lock file --------------------------------------------------------


def test_f9_a_mocked_role_takes_no_lock_file_at_an_address_a_real_role_names() -> None:
    resource = f"R15::{uuid4().hex}"
    server = InstrumentServer(
        {"sim": object(), "real": object()},
        resources={"sim": resource, "real": resource},
        mocked_roles={"sim"},
    )
    server.start()
    try:
        proxy = RemoteInstrumentProxy(_addr(server), "sim")
        proxy.reserve(0, holder=_meta("sim"))
        assert _is_free(resource)
    finally:
        server.stop(force=True)


# -- F10: a cancel is seen while waiting for the gate ------------------------------------------


def test_f10_a_cancelled_whole_switch_wait_is_answered_while_the_gate_is_held(
    rigs: Callable[..., _Rig],
) -> None:
    """Depends on a 0.3 s timer for the interrupt and a 5 s allowance for the next answer."""
    resource = f"R17::{uuid4().hex}"
    rig = rigs({"sw": (resource, "sw")}, {"sw"})
    gate = acquire_resource(gate_key(resource), _meta("sep"), timeout=0)
    proxy = RemoteInstrumentProxy(_addr(rig.server), "sw")

    def interrupt(*_: Any) -> None:
        raise KeyboardInterrupt

    previous = signal.signal(signal.SIGALRM, interrupt)
    signal.setitimer(signal.ITIMER_REAL, 0.3)
    try:
        with pytest.raises(KeyboardInterrupt):
            proxy.reserve(-1, holder=_meta("sw"))
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
    assert _within(5, proxy.connect), "the next call waited for the gate"
    release_resource(gate_key(resource), gate)


# -- the give-back of one site against the take of the next, two names for one address ----------


def _two_names_server(resource: str) -> InstrumentServer:
    driver = _Dmm()
    server = InstrumentServer(
        {"r1": driver, "r2": driver}, resources={"r1": resource, "r2": resource}
    )
    server.start()
    return server


def test_a_call_through_the_other_name_of_a_held_address_is_not_refused() -> None:
    """The site that holds the address under one name calls through the other; the other site
    is still kept out."""
    server = _two_names_server(f"R20::{uuid4().hex}")
    try:
        site_a, site_b = _meta("x", "A"), _meta("x", "B")
        a1 = RemoteInstrumentProxy(_addr(server), "r1")
        a2 = RemoteInstrumentProxy(_addr(server), "r2")
        b2 = RemoteInstrumentProxy(_addr(server), "r2")
        for proxy, holder in ((a1, site_a), (a2, site_a), (b2, site_b)):
            proxy.connect(holder)
        a1.reserve(0, holder=site_a)
        assert a2.echo(7) == 7, "refused: the same site holds the address under another name"
        with pytest.raises(RuntimeError, match="reserved by another client"):
            b2.echo(1)
    finally:
        server.stop(force=True)


def test_the_next_site_is_granted_only_after_the_last_name_is_given_back() -> None:
    """Forced order, no timing: B waits, A gives back one name (B still waits), then the other."""
    server = _two_names_server(f"R21::{uuid4().hex}")
    try:
        site_a, site_b = _meta("x", "A"), _meta("x", "B")
        a1 = RemoteInstrumentProxy(_addr(server), "r1")
        a2 = RemoteInstrumentProxy(_addr(server), "r2")
        b2 = RemoteInstrumentProxy(_addr(server), "r2")
        a1.connect(site_a)
        a2.connect(site_a)
        b2.connect(site_b)
        a1.reserve(0, holder=site_a)
        a2.reserve(0, holder=site_a)
        granted = threading.Event()
        answers: list[Any] = []

        def take() -> None:
            b2.reserve(-1, holder=site_b)
            granted.set()
            answers.append(b2.echo(3))  # the next site's first call is answered, not refused

        thread = threading.Thread(target=take)
        thread.start()
        wait_until(
            lambda: server.holders()["r2"].waiting or None, timeout=10, what="B to be waiting"
        )
        a1.release_reservation()
        assert a2.echo(1) == 1  # A still holds the address through the other name
        assert not granted.is_set()
        a2.release_reservation()
        thread.join(10)
        assert granted.is_set() and answers == [3]
    finally:
        server.stop(force=True)
