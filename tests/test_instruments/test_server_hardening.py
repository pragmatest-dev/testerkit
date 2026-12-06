"""The instrument server survives a malformed message, a failing route recovery and
concurrent first asks, and keeps the kind of error a connect raised."""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from multiprocessing.connection import Client
from typing import Any

import pytest

from testerkit.config_errors import ConfigError
from testerkit.instruments.server import InstrumentServer, RemoteInstrumentProxy
from testerkit.models.instrument import ServedIdentity
from tests.polling import wait_until


class _Driver:
    def measure(self) -> float:
        return 1.0

    def disconnect(self) -> None:
        pass


@pytest.fixture
def served() -> Iterator[InstrumentServer]:
    server = InstrumentServer({"dmm": _Driver()})
    server.start()
    yield server
    server.stop(force=True)


def _raw(server: InstrumentServer) -> Any:
    assert server.address is not None
    return Client(server.address, family="AF_INET")


def test_a_malformed_message_gets_an_error_reply_and_the_handler_lives(
    served: InstrumentServer,
) -> None:
    conn = _raw(served)
    try:
        for bad in (
            ("__close_route__", "garbage"),
            ("__connect__",),
            "nonsense",
            ("__reserve__", 5),
        ):
            conn.send(bad)
            status, text = conn.recv()
            assert status == "error", bad
            assert text
        conn.send(("dmm", "measure", (), {}))  # the same connection still works
        assert conn.recv() == ("ok", 1.0)
    finally:
        conn.close()


def test_a_failing_route_recovery_still_releases_the_clients_leases_and_count(
    served: InstrumentServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(conn_id: int) -> None:
        raise RuntimeError("driver exploded")

    monkeypatch.setattr(served, "_open_departed_routes", boom)
    proxy = RemoteInstrumentProxy(served.address, "dmm")  # type: ignore[arg-type]
    proxy.reserve(timeout=1.0)
    assert served._leases
    before = served._ref_count
    proxy.disconnect()

    wait_until(lambda: not served._leases, what="the departed client's lease to be released")
    wait_until(lambda: served._ref_count == before - 1, what="the client to be counted out")


def test_two_clients_asking_together_connect_a_role_once() -> None:
    calls: list[str] = []

    def connect() -> tuple[_Driver, ServedIdentity]:
        calls.append("connect")
        time.sleep(0.2)  # a slow hardware connect: the second ask arrives meanwhile
        return _Driver(), ServedIdentity()

    server = InstrumentServer({}, connectors={"dmm": connect})
    server.start()
    try:
        errors: list[BaseException] = []

        def ask() -> None:
            try:
                RemoteInstrumentProxy(server.address, "dmm").connect()  # type: ignore[arg-type]
            except BaseException as exc:
                errors.append(exc)

        threads = [threading.Thread(target=ask) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
        assert errors == []
        assert calls == ["connect"]
        assert set(server.take_lazy_drivers(wait=0.5)) == {"dmm"}
    finally:
        server.stop(force=True)


def test_a_slow_connect_does_not_hold_up_another_role() -> None:
    gate = threading.Event()

    def slow() -> tuple[_Driver, ServedIdentity]:
        gate.wait(timeout=10)
        return _Driver(), ServedIdentity()

    def quick() -> tuple[_Driver, ServedIdentity]:
        return _Driver(), ServedIdentity()

    server = InstrumentServer({}, connectors={"slow": slow, "quick": quick})
    server.start()
    try:
        slow_thread = threading.Thread(
            target=lambda: RemoteInstrumentProxy(server.address, "slow").connect()  # type: ignore[arg-type]
        )
        slow_thread.start()
        time.sleep(0.1)
        RemoteInstrumentProxy(server.address, "quick").connect()  # type: ignore[arg-type]
        assert slow_thread.is_alive()  # the quick role connected while the slow one still waited
        gate.set()
        slow_thread.join(timeout=10)
    finally:
        gate.set()
        server.stop(force=True)


def test_a_connect_that_raises_a_config_error_reaches_the_client_as_one() -> None:
    def connect() -> tuple[_Driver, ServedIdentity]:
        raise ConfigError(field="instruments.dmm.driver", problem="not loadable", fix="fix it")

    server = InstrumentServer({}, connectors={"dmm": connect})
    server.start()
    try:
        with pytest.raises(ConfigError) as caught:
            RemoteInstrumentProxy(server.address, "dmm").connect()  # type: ignore[arg-type]
        assert caught.value.field == "instruments.dmm.driver"
        assert caught.value.problem == "not loadable"
        assert caught.value.fix == "fix it"
    finally:
        server.stop(force=True)


def test_the_server_keeps_its_own_table_of_drivers() -> None:
    drivers: dict[str, Any] = {"dmm": _Driver()}
    server = InstrumentServer(drivers, connectors={"psu": lambda: (_Driver(), ServedIdentity())})
    server.start()
    try:
        RemoteInstrumentProxy(server.address, "psu").connect()  # type: ignore[arg-type]
        assert set(drivers) == {"dmm"}  # a connect on demand does not write into the caller's dict
    finally:
        server.stop(force=True)
