"""A client's holds on a served switch are counted per connection (finding F11).

One client with two connections to a switch (two roles at one address) holds the whole switch,
or a channel, on both; closing one connection gives back only that connection's share.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from testerkit.instruments.locks import ResourceMeta
from testerkit.instruments.server import InstrumentServer, RemoteInstrumentProxy
from testerkit.instruments.switch import RouteConflictError
from tests.polling import wait_until


class _Mux:
    def close_channels(self, channels: list[str]) -> None:
        pass

    def open_channels(self, channels: list[str]) -> None:
        pass

    def open_all(self) -> None:
        pass


def _meta(role: str, session) -> ResourceMeta:
    return ResourceMeta(
        pid=os.getpid(),
        session_id=session,
        station_definition="bench",
        role=role,
        acquired_at=datetime.now(UTC),
    )


@pytest.fixture
def server(tmp_path, monkeypatch) -> Iterator[InstrumentServer]:
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path / "home"))
    resource = f"M::{uuid4().hex}"
    built = InstrumentServer(
        {"s1": _Mux(), "s2": _Mux()},
        resources={"s1": resource, "s2": resource},
        concurrent_roles={"s1", "s2"},
    )
    built.start()
    yield built
    built.stop(force=True)


def _proxy(server: InstrumentServer, role: str) -> RemoteInstrumentProxy:
    assert server.address is not None
    return RemoteInstrumentProxy(server.address, role)


def test_closing_one_connection_keeps_the_whole_switch_held_by_the_other(
    server: InstrumentServer,
) -> None:
    session = uuid4()
    first, second = _proxy(server, "s1"), _proxy(server, "s2")
    first.reserve(0, holder=_meta("s1", session))
    second.reserve(0, holder=_meta("s2", session))
    second.disconnect()
    # The server frees a closed connection's share by itself; wait until it has.
    wait_until(
        lambda: not server._conn_owners.get(2),
        timeout=5,
        what="the closed connection to be forgotten",
    )
    other = _proxy(server, "s1")
    with pytest.raises(RouteConflictError):
        other.reserve(0, holder=_meta("s1", uuid4()))
    first.release_reservation()
    other.reserve(0, holder=_meta("s1", uuid4()))  # now it is free


def test_closing_one_connection_keeps_a_reserved_channel_held_by_the_other(
    server: InstrumentServer,
) -> None:
    session = uuid4()
    first, second = _proxy(server, "s1"), _proxy(server, "s2")
    first.reserve_channels(["1"], _meta("s1", session), timeout=0)
    second.reserve_channels(["1"], _meta("s2", session), timeout=0)
    second.disconnect()
    wait_until(lambda: not server._conn_owners.get(2), timeout=5, what="the connection to go")
    other = _proxy(server, "s1")
    with pytest.raises(RouteConflictError):
        other.reserve_channels(["1"], _meta("s1", uuid4()), timeout=0)
    first.release_channels(["1"])
    other.reserve_channels(["1"], _meta("s1", uuid4()), timeout=0)
