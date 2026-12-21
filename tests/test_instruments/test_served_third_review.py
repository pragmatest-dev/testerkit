"""Faults found in the third review of the served lock files, each as a test.

Tests that depend on timing say so in their docstring.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import threading
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from filelock import FileLock, Timeout

from testerkit.connect import StationConnection
from testerkit.data.data_dir import resolve_data_dir
from testerkit.execution.harness import TestHarness
from testerkit.instruments.locks import (
    ResourceInUse,
    ResourceMeta,
    _lock_dir,
    _sanitize_resource,
)
from testerkit.instruments.pool import InstrumentPool
from testerkit.instruments.server import InstrumentServer, RemoteInstrumentProxy
from testerkit.instruments.switch import RouteConflictError, reserve_key
from testerkit.models.instrument import InstrumentRecord
from testerkit.models.station import StationDefinition, StationInstrumentConfig


class _Dmm:
    def disconnect(self) -> None:
        pass


class _Mux:
    def close_channels(self, channels: list[str]) -> None:
        pass

    def open_channels(self, channels: list[str]) -> None:
        pass

    def open_all(self) -> None:
        pass

    def disconnect(self) -> None:
        pass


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


class _OtherRun:
    """Another process that takes a lock key and keeps it (waiting for it without limit)."""

    def __init__(self, key: str) -> None:
        code = textwrap.dedent(
            f"""
            import os, time
            from datetime import UTC, datetime
            from uuid import uuid4
            from testerkit.instruments.locks import ResourceMeta, acquire_resource
            meta = ResourceMeta(pid=os.getpid(), session_id=uuid4(), station_definition="b",
                role="other", acquired_at=datetime.now(UTC))
            acquire_resource({key!r}, meta, timeout=-1)
            print("got", flush=True)
            time.sleep(120)
            """
        )
        self._process = subprocess.Popen(
            [sys.executable, "-c", code], stdout=subprocess.PIPE, text=True
        )
        self.got = threading.Event()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        assert self._process.stdout is not None
        if self._process.stdout.readline().strip() == "got":
            self.got.set()

    def stop(self) -> None:
        self._process.kill()
        self._process.wait()
        if self._process.stdout:
            self._process.stdout.close()


@pytest.fixture
def others() -> Iterator[list[_OtherRun]]:
    made: list[_OtherRun] = []
    yield made
    for run in made:
        run.stop()


def _station(**resources: tuple[str, str]) -> StationDefinition:
    return StationDefinition(
        id="bench",
        name="Bench",
        instruments={
            role: StationInstrumentConfig(type=kind, resource_name=resource)
            for role, (resource, kind) in resources.items()
        },
    )


def _patch_drivers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "testerkit.instruments.pool.load_and_connect",
        lambda record, **_: _Mux() if "sw" in record.role else _Dmm(),
    )
    monkeypatch.setattr("testerkit.instruments.pool.verify_and_wrap", lambda d, *a, **kw: d)


# -- T1: the session never lets go of what it holds ----------------------------------------------


def test_t1_a_failed_start_does_not_let_another_run_take_the_sessions_instrument(
    monkeypatch: pytest.MonkeyPatch, others: list[_OtherRun]
) -> None:
    """Depends on a 3 s allowance, waited only when the session lets go (the fault)."""
    _patch_drivers(monkeypatch)
    resource_a, resource_b = f"T1A::{uuid4().hex}", f"T1B::{uuid4().hex}"
    holder_of_b = _OtherRun(resource_b)
    others.append(holder_of_b)
    assert holder_of_b.got.wait(60)
    station = _station(a=(resource_a, "psu"), b=(resource_b, "psu"))
    with StationConnection(station, data_dir=resolve_data_dir()) as conn:
        conn.instrument("a")  # reserves by default
        waiting_for_a = _OtherRun(resource_a)
        others.append(waiting_for_a)
        real_start = InstrumentServer.start

        def start_when_the_other_run_had_its_chance(self: InstrumentServer, *a: Any) -> None:
            waiting_for_a.got.wait(3)
            real_start(self, *a)

        monkeypatch.setattr(InstrumentServer, "start", start_when_the_other_run_had_its_chance)
        with pytest.raises(ResourceInUse):
            conn.start_instrument_server({"a", "b"})  # b is held by another run
        assert not waiting_for_a.got.is_set(), "the other run got the session's instrument"
        assert conn._pool is not None and conn._pool.holds_reservation("a")
        assert not _is_free(resource_a)


def test_t1_an_interrupted_start_leaves_the_session_holding_and_nothing_leaked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_drivers(monkeypatch)
    resource_a, resource_b = f"T1C::{uuid4().hex}", f"T1D::{uuid4().hex}"
    station = _station(a=(resource_a, "psu"), b=(resource_b, "psu"))
    with StationConnection(station, data_dir=resolve_data_dir()) as conn:
        conn.instrument("a")

        def stop_pressed(*_: Any, **__: Any) -> Any:
            raise KeyboardInterrupt

        with monkeypatch.context() as patch:
            patch.setattr("testerkit.instruments.server.Listener", stop_pressed)
            with pytest.raises(KeyboardInterrupt):
                conn.start_instrument_server({"a", "b"})
        assert conn._pool is not None and conn._pool.holds_reservation("a")
        assert not _is_free(resource_a), "the session lost its instrument"
        assert _is_free(resource_b), "the failed server kept an address"
        assert conn.start_instrument_server({"a", "b"})  # and it can try again
    assert _is_free(resource_a) and _is_free(resource_b)


def test_u1_an_interrupt_while_the_roles_are_handed_over_is_undone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_drivers(monkeypatch)
    resource = f"U1::{uuid4().hex}"
    with StationConnection(_station(a=(resource, "psu")), data_dir=resolve_data_dir()) as conn:
        conn.instrument("a")  # reserves by default

        def stop_pressed(*_: Any, **__: Any) -> Any:
            raise KeyboardInterrupt

        with monkeypatch.context() as patch:
            patch.setattr(RemoteInstrumentProxy, "connect", stop_pressed)
            with pytest.raises(KeyboardInterrupt):
                conn.start_instrument_server({"a"})
        assert conn._pool is not None
        conn._pool.reserve("a", 0)  # the session still has its own lock: no "in use by itself"
        assert not _is_free(resource)
        assert conn.start_instrument_server({"a"})  # and the start can be tried again
    assert _is_free(resource)


# -- T2: the server does not start over a channel another run has reserved ------------------------


def test_t2_a_server_does_not_start_over_a_channel_another_run_reserved(
    monkeypatch: pytest.MonkeyPatch, others: list[_OtherRun]
) -> None:
    _patch_drivers(monkeypatch)
    resource = f"T2::{uuid4().hex}"
    other = _OtherRun(reserve_key(resource, "1"))
    others.append(other)
    assert other.got.wait(60)
    with StationConnection(_station(sw=(resource, "switch")), data_dir=resolve_data_dir()) as conn:
        with pytest.raises(RouteConflictError):
            conn.start_instrument_server({"sw"})
        other.stop()
        assert conn.start_instrument_server({"sw"})


# -- T4: after an interrupted release the pool tells the truth ------------------------------------


def test_t4_the_pool_does_not_count_a_reservation_the_server_already_gave_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    resource = f"T4::{uuid4().hex}"
    driver = _Dmm()
    _patch_drivers(monkeypatch)
    monkeypatch.setattr("testerkit.instruments.pool._resolve_driver_class", lambda *a, **k: None)
    server = InstrumentServer({"r": driver}, resources={"r": resource})
    server.start()
    pool = InstrumentPool(uuid4(), None, None, station_definition="bench")
    try:
        assert server.address is not None
        pool.connect(
            "r",
            InstrumentRecord(role="r", resource_name=resource, driver="x.Y"),
            StationInstrumentConfig(type="psu", driver="x.Y", resource_name=resource),
        )
        pool.hand_over(pool.connect_proxies(["r"], server.address))
        pool.reserve("r", 0)
        pool.reserve("r", 0)
        proxy = pool._remote_proxies["r"]
        real_release = proxy.release_reservation
        interrupted: list[bool] = []

        def release_then_interrupt() -> None:
            real_release()  # the release was sent...
            if not interrupted:
                interrupted.append(True)
                raise KeyboardInterrupt  # ...and the caller was interrupted

        object.__setattr__(proxy, "release_reservation", release_then_interrupt)
        with pytest.raises(KeyboardInterrupt):
            pool.release_reservation("r")
        pool.release_reservation("r")
        assert _is_free(resource)
        assert not pool.holds_reservation("r")
    finally:
        pool.disconnect_all()
        server.stop(force=True)


# -- V1: a refused call is the error it is, not text in a RuntimeError --


class _Resettable:
    def reset_mock_state(self) -> None:
        pass


def test_v1_a_call_another_site_holds_the_instrument_against_raises_resource_in_use() -> None:
    resource = f"V1::{uuid4().hex}"
    server = InstrumentServer({"dmm": _Resettable()}, resources={"dmm": resource})
    server.start()
    try:
        assert server.address is not None
        holder = RemoteInstrumentProxy(server.address, "dmm")
        other = RemoteInstrumentProxy(server.address, "dmm")
        holder.reserve(0, holder=_site_meta("A"))
        with pytest.raises(ResourceInUse):
            other.reset_mock_state()
        holder.release_reservation()
        other.reset_mock_state()
    finally:
        server.stop()


def test_v1_the_harness_leaves_an_instrument_another_site_holds_unreset() -> None:
    class Refused:
        def reset_mock_state(self) -> None:
            raise ResourceInUse("R", None)

    reset = SimpleNamespace(_instruments={"a": Refused(), "b": _Resettable()})
    TestHarness._reset_mock_state(reset)  # type: ignore[arg-type]


def _site_meta(site: str) -> Any:
    return ResourceMeta(
        pid=os.getpid(),
        session_id=uuid4(),
        station_definition="b",
        role="dmm",
        acquired_at=datetime.now(UTC),
        site=site,
    )


def test_v1_dir_of_an_instrument_another_site_holds_is_empty_not_an_error() -> None:
    server = InstrumentServer({"dmm": _Resettable()}, resources={"dmm": f"V2::{uuid4().hex}"})
    server.start()
    try:
        assert server.address is not None
        holder = RemoteInstrumentProxy(server.address, "dmm")
        other = RemoteInstrumentProxy(server.address, "dmm")
        holder.reserve(0, holder=_site_meta("A"))
        assert dir(other) == []
    finally:
        server.stop()
