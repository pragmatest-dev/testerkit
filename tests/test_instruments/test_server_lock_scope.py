"""The instrument server takes the machine's lock file only for a real role that has an address.

A mocked role (the session's ``mock=True``, or ``mock: true`` on the role) and a role with no
``resource_name`` take none, instruments and switches alike; the in-memory leases between the
server's own clients stay.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest

from testerkit.connect import StationConnection
from testerkit.data.data_dir import resolve_data_dir
from testerkit.instruments.locks import (
    ResourceInUse,
    ResourceMeta,
    _lock_dir,
    acquire_resource,
    release_resource,
)
from testerkit.instruments.server import InstrumentServer, RemoteInstrumentProxy
from testerkit.instruments.switch import RouteConflictError
from testerkit.models.station import StationDefinition, StationInstrumentConfig

_DATA = resolve_data_dir()


def _meta(role: str = "dmm") -> ResourceMeta:
    return ResourceMeta(
        pid=os.getpid(),
        session_id=uuid4(),
        station_definition="bench",
        role=role,
        acquired_at=datetime.now(UTC),
    )


def _is_free(resource: str) -> bool:
    try:
        lock = acquire_resource(resource, _meta(), timeout=0)
    except ResourceInUse:
        return False
    release_resource(resource, lock)
    return True


def _lock_files() -> set[str]:
    return {path.name for path in _lock_dir().iterdir()}


class _Switch:
    def close_channels(self, channels: list[str]) -> None:
        pass

    def open_channels(self, channels: list[str]) -> None:
        pass

    def open_all(self) -> None:
        pass


@pytest.fixture(autouse=True)
def _home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path / "home"))


def _station(session_mock: bool) -> tuple[StationDefinition, str, str]:
    mocked, real = f"SIM::{uuid4().hex}", f"REAL::{uuid4().hex}"
    station = StationDefinition(
        id="bench",
        name="Bench",
        instruments={
            "sim": StationInstrumentConfig(type="generic", resource_name=mocked, mock=True),
            "dmm": StationInstrumentConfig(type="generic", resource_name=real, mock=False),
        },
    )
    return station, mocked, real


class TestMockedRolesTakeNoLockFile:
    def test_a_session_mock_serves_without_locking(self) -> None:
        station, mocked, real = _station(True)
        with StationConnection(station, data_dir=_DATA, mock=True) as conn:
            address = conn.start_instrument_server({"sim", "dmm"})
            host, port = address.rsplit(":", 1)
            proxies = [RemoteInstrumentProxy((host, int(port)), role) for role in ("sim", "dmm")]
            for proxy in proxies:
                proxy.reserve(timeout=0)
            assert _is_free(mocked)
            assert _is_free(real)

    def test_a_station_with_one_mocked_and_one_real_role_locks_only_the_real_one(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            "testerkit.instruments.pool.load_and_connect", lambda *a, **kw: object()
        )
        monkeypatch.setattr(
            "testerkit.instruments.pool.verify_and_wrap", lambda driver, *a, **kw: driver
        )
        station, mocked, real = _station(False)
        with StationConnection(station, data_dir=_DATA, mock=False) as conn:
            address = conn.start_instrument_server({"sim", "dmm"})
            host, port = address.rsplit(":", 1)
            sim = RemoteInstrumentProxy((host, int(port)), "sim")
            sim.reserve(timeout=0)
            assert _is_free(mocked)
            # A second client of the same server still waits for the first one in memory.
            other = RemoteInstrumentProxy((host, int(port)), "sim")
            with pytest.raises(ResourceInUse):
                other.reserve(timeout=0)
            assert not _is_free(real)


@pytest.fixture
def bare_server() -> Iterator[InstrumentServer]:
    server = InstrumentServer(
        {"dmm": object(), "mux": _Switch()},
        resources={},
        concurrent_roles={"mux"},
    )
    server.start()
    yield server
    server.stop(force=True)


class TestRolesWithNoAddressTakeNoLockFile:
    def test_an_instrument_with_no_resource_name_takes_no_lock_file(
        self, bare_server: InstrumentServer
    ) -> None:
        before = _lock_files()
        assert bare_server.address is not None
        first = RemoteInstrumentProxy(bare_server.address, "dmm")
        second = RemoteInstrumentProxy(bare_server.address, "dmm")
        first.reserve(timeout=0, holder=_meta("dmm"))
        with pytest.raises(ResourceInUse):  # the in-memory lease between clients stays
            second.reserve(timeout=0, holder=_meta("dmm"))
        assert _lock_files() == before

    def test_a_switch_with_no_resource_name_takes_no_lock_file(
        self, bare_server: InstrumentServer
    ) -> None:
        before = _lock_files()
        assert bare_server.address is not None
        first = RemoteInstrumentProxy(bare_server.address, "mux")
        second = RemoteInstrumentProxy(bare_server.address, "mux")
        first.reserve_channels(["1"], _meta("mux"), timeout=0)
        assert first.close_route(["1"], _meta("mux"), 1.0) is None
        with pytest.raises(RouteConflictError):  # in memory the second client still waits
            second.reserve_channels(["1"], _meta("mux"), timeout=0)
        first.open_route(["1"], 1.0)
        first.release_channels(["1"])
        first.reserve(timeout=0, holder=_meta("mux"))  # the whole switch
        assert _lock_files() == before
