"""A switch the instrument server serves is protected by the server (Y199, Y218 (11), (57)).

In-process: a fake switch behind a real ``InstrumentServer`` and one ``RemoteInstrumentProxy``
per site. The server keeps the channel owners, the command gate and the whole-switch hold in
memory; the lock files a served switch takes are held by the server.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

import pytest

from testerkit.execution import site_runner
from testerkit.execution.site_runner import _recover_served_switch_orphans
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
from testerkit.instruments.route_manager import RouteManager
from testerkit.instruments.server import (
    InstrumentServer,
    RemoteInstrumentProxy,
    RouteRefusal,
)
from testerkit.instruments.switch import (
    RouteConflictError,
    SwitchRecords,
    channel_key,
    open_all_refused_message,
)
from testerkit.models.station import StationInstrumentConfig
from testerkit.models.test_config import FixtureConnection, SwitchRoute
from tests.polling import wait_until
from tests.test_instruments.test_switch_protection import _killed_owner

pytestmark = [
    pytest.mark.xdist_group("test_served_switch"),
    pytest.mark.usefixtures("route_workers"),
]


class _Switch:
    """A switch that records its calls; ``fail_open`` makes ``open_channels`` raise."""

    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []
        self.fail_open = False

    def close_channels(self, channels: list[str]) -> None:
        self.calls.append(("close", list(channels)))

    def open_channels(self, channels: list[str]) -> None:
        if self.fail_open:
            raise TimeoutError("VISA timeout")
        self.calls.append(("open", list(channels)))

    def open_all(self) -> None:
        self.calls.append(("open_all",))


class _Dmm:
    """The routed instrument: no switch methods."""


class _ServedPool:
    """The slice of ``InstrumentPool`` a ``RouteManager`` uses, for a switch served remotely."""

    def __init__(self, proxies: dict[str, RemoteInstrumentProxy]) -> None:
        self._proxies = proxies
        self.active = dict(proxies)
        self.switch_records = SwitchRecords()

    def remote_proxy(self, role: str) -> RemoteInstrumentProxy | None:
        return self._proxies.get(role)

    def reserve(self, role: str, **kwargs: Any) -> None:
        pass

    def holds_reservation(self, role: str) -> bool:
        return True

    def release_reservation(self, role: str, **kwargs: Any) -> None:
        pass


def _holder(site: str, connection: str) -> ResourceMeta:
    return ResourceMeta(
        pid=4812,
        session_id=uuid4(),
        station_definition="bench_07",
        role="mux",
        acquired_at=datetime.now(tz=UTC),
        site=site,
        connection=connection,
    )


def _left() -> ResourceMeta:
    return _holder("left", "rail_5v0")


def _right() -> ResourceMeta:
    return _holder("right", "rail_3v3")


class _Rig:
    def __init__(self) -> None:
        self.switch = _Switch()
        self.resource = f"FAKE::{uuid4().hex}::INSTR"
        self.server = InstrumentServer(
            {"mux": self.switch}, resources={"mux": self.resource}, concurrent_roles={"mux"}
        )
        self.server.start()
        self.proxies: list[RemoteInstrumentProxy] = []

    def site(self) -> RemoteInstrumentProxy:
        assert self.server.address is not None
        proxy = RemoteInstrumentProxy(self.server.address, "mux")
        self.proxies.append(proxy)
        return proxy

    def manager(self, proxy: RemoteInstrumentProxy, *connections: str) -> RouteManager:
        table = {
            "rail_a": ("101", "PIN_A"),
            "rail_b": ("102", "PIN_B"),
        }
        built = {
            name: FixtureConnection(
                name=name,
                instrument_role="dmm",
                instrument_channel=channel,
                uut_pin=pin,
                route=SwitchRoute(switch_role="mux", channels=[channel]),
            )
            for name, (channel, pin) in table.items()
            if name in connections
        }
        return RouteManager(
            connections=built,
            instruments={"dmm": _Dmm(), "mux": proxy},
            pool=cast(InstrumentPool, _ServedPool({"mux": proxy})),
            station_definition="bench_07",
            lock_timeout=0.5,
        )

    def wait_for(self, condition: Callable[[], bool]) -> None:
        wait_until(condition, what="the server to get there")

    def close(self) -> None:
        for proxy in self.proxies:
            proxy.disconnect()
        self.server.stop(force=True)


@pytest.fixture
def rig(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[_Rig]:
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path / "home"))
    built = _Rig()
    try:
        yield built
    finally:
        built.close()


def test_a_served_route_holds_its_channel_lock_file_until_it_opens(rig: _Rig) -> None:
    manager = rig.manager(rig.site(), "rail_a")
    manager.close("rail_a")
    assert [m.channel for m in owned_keys(f"{rig.resource}#ch#")] == ["101"]
    assert rig.switch.calls == [("close", ["101"])]
    manager.open("rail_a")
    assert rig.switch.calls[-1] == ("open", ["101"])
    assert orphaned_keys(f"{rig.resource}#ch#") == []


def test_a_conflicting_served_route_waits_then_fails_with_the_local_text(rig: _Rig) -> None:
    owner = rig.manager(rig.site(), "rail_a")
    owner.close("rail_a")
    other_site = rig.site()
    refusal = other_site.close_route(["101"], _right(), 0.0)
    assert isinstance(refusal, RouteRefusal) and refusal.kind == "channel"
    waiter = rig.manager(other_site, "rail_a")
    started = time.monotonic()
    with pytest.raises(RouteConflictError) as error:
        waiter.close("rail_a")
    assert time.monotonic() - started >= 0.5
    assert str(error.value) == waiter._owned_message("rail_a", rig.resource, "101", refusal.holder)
    assert refusal.holder is not None and refusal.holder.channel == "101"
    assert refusal.holder.key == channel_key(rig.resource, "101")
    owner.open("rail_a")


def test_served_routes_on_different_channels_close_at_once(rig: _Rig) -> None:
    first = rig.manager(rig.site(), "rail_a")
    second = rig.manager(rig.site(), "rail_b")
    started = time.monotonic()
    first.close("rail_a")
    second.close("rail_b")
    assert time.monotonic() - started < 0.5
    first.open("rail_a")
    second.open("rail_b")


def test_a_route_takes_its_channels_all_or_nothing(rig: _Rig) -> None:
    site_a, site_b = rig.site(), rig.site()
    assert site_b.close_route(["102"], _right(), 0.0) is None
    refusal = site_a.close_route(["101", "102"], _left(), 0.1)
    assert refusal is not None and refusal.channel == "102"
    # 101 was not taken: another client closes it at once
    assert site_b.close_route(["101"], _right(), 0.0) is None


def test_a_departed_sites_channels_open_at_once_and_the_log_names_it(
    rig: _Rig, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger="testerkit.instruments.server")
    site_a, site_b = rig.site(), rig.site()
    assert site_a.close_route(["101"], _left(), 1.0) is None
    site_a.disconnect()
    # The line is written after the switch opened, on the server's thread: wait for the line.
    rig.wait_for(lambda: any("which disconnected" in r.getMessage() for r in caplog.records))
    assert ("open", ["101"]) in rig.switch.calls
    text = "\n".join(record.getMessage() for record in caplog.records)
    assert "101" in text and rig.resource in text
    assert "site left" in text and "which disconnected" in text
    # The server may still hold the switch's gate just after the line: a route waits for it.
    assert site_b.close_route(["101"], _right(), 1.0) is None


def test_a_failed_automatic_open_stays_orphaned_and_the_next_route_retries_it(
    rig: _Rig, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger="testerkit.instruments.server")
    site_a, site_b = rig.site(), rig.site()
    assert site_a.close_route(["101"], _left(), 1.0) is None
    rig.switch.fail_open = True
    site_a.disconnect()
    rig.wait_for(lambda: any("stays orphaned" in r.getMessage() for r in caplog.records))
    rig.switch.fail_open = False
    assert site_b.close_route(["102"], _right(), 1.0) is None
    assert rig.switch.calls[-2:] == [("open", ["101"]), ("close", ["102"])]
    assert any("Opened orphaned channel 101" in r.getMessage() for r in caplog.records)


def test_a_served_close_that_raises_is_recorded_orphaned_and_the_client_gets_the_error(
    rig: _Rig,
) -> None:
    site_a, site_b = rig.site(), rig.site()

    working = rig.switch.close_channels

    def refuse(channels: list[str]) -> None:
        rig.switch.close_channels = working  # type: ignore[method-assign]
        raise OSError("relay driver fault")

    rig.switch.close_channels = refuse  # type: ignore[method-assign]
    with pytest.raises(RuntimeError, match="relay driver fault"):
        site_a.close_route(["101"], _left(), 1.0)
    # The half-closed relay is opened at once, and its channel is free.
    assert rig.switch.calls[-1] == ("open", ["101"])
    assert site_b.close_route(["102"], _right(), 1.0) is None
    assert ("open", ["101"]) in rig.switch.calls


def test_a_served_close_and_open_that_raise_keep_the_relay_findable(rig: _Rig) -> None:
    site_a, site_b = rig.site(), rig.site()
    working = rig.switch.close_channels

    def refuse(channels: list[str]) -> None:
        rig.switch.close_channels = working  # type: ignore[method-assign]
        raise OSError("relay driver fault")

    rig.switch.close_channels = refuse  # type: ignore[method-assign]
    rig.switch.fail_open = True
    with pytest.raises(RuntimeError, match="the relay may still be closed"):
        site_a.close_route(["101"], _left(), 1.0)
    rig.switch.fail_open = False
    assert site_b.close_route(["102"], _right(), 1.0) is None
    assert rig.switch.calls[-2:] == [("open", ["101"]), ("close", ["102"])]


def test_no_served_route_closes_beside_a_channel_that_could_not_be_opened(rig: _Rig) -> None:
    site_a, site_b = rig.site(), rig.site()
    assert site_a.close_route(["101"], _left(), 1.0) is None
    rig.switch.fail_open = True
    with pytest.raises(RuntimeError):
        site_a.open_route(["101"], 1.0)

    with pytest.raises(RuntimeError, match="101"):
        site_b.close_route(["102"], _right(), 1.0)
    assert ("close", ["102"]) not in rig.switch.calls

    rig.switch.fail_open = False
    assert site_b.close_route(["102"], _right(), 1.0) is None
    assert rig.switch.calls[-2:] == [("open", ["101"]), ("close", ["102"])]


def test_open_all_is_refused_while_another_site_owns_a_channel(rig: _Rig) -> None:
    site_a, site_b = rig.site(), rig.site()
    holder = _left()
    assert site_a.close_route(["101"], holder, 1.0) is None
    with pytest.raises(RouteConflictError) as error:
        site_b.open_all()
    key = channel_key(rig.resource, "101")
    note = lock_holder(key)  # "since" is when the channel was granted, not when it was asked for
    assert note is not None
    owned = holder.model_copy(
        update={"channel": "101", "key": key, "acquired_at": note.acquired_at}
    )
    assert str(error.value) == open_all_refused_message(rig.resource, "mux", [owned])
    assert ("open_all",) not in rig.switch.calls
    site_a.open_route(["101"], 1.0)
    site_b.open_all()
    assert ("open_all",) in rig.switch.calls


def test_whole_switch_use_is_refused_while_channels_are_owned_and_blocks_routes(
    rig: _Rig,
) -> None:
    site_a, site_b = rig.site(), rig.site()
    assert site_a.close_route(["101"], _left(), 1.0) is None
    with pytest.raises(RouteConflictError):
        site_b.reserve(0, holder=_right())
    site_a.open_route(["101"], 1.0)
    site_b.reserve(0, holder=_right())
    refusal = site_a.close_route(["101"], _left(), 0.3)
    assert refusal is not None and refusal.kind == "whole"
    site_b.release_reservation()
    assert site_a.close_route(["101"], _left(), 0.3) is None


def test_a_stopping_server_opens_routes_still_closed(
    rig: _Rig, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger="testerkit.instruments.server")
    site_a = rig.site()
    assert site_a.close_route(["101"], _left(), 1.0) is None
    rig.server.stop(force=True)
    assert ("open", ["101"]) in rig.switch.calls
    assert any("Opened channel 101" in r.getMessage() for r in caplog.records)


def test_a_client_that_ends_as_the_server_stops_leaves_its_routes_to_the_stop(rig: _Rig) -> None:
    """So the routes are open when ``stop`` returns, not some time after it."""
    site_a = rig.site()
    assert site_a.close_route(["101"], _left(), 1.0) is None
    ((owner, _),) = rig.server._channel_owners.values()
    rig.server._stopping.set()
    rig.server._open_departed_routes(owner)
    assert ("open", ["101"]) not in rig.switch.calls
    rig.server.stop(force=True)
    assert rig.switch.calls.count(("open", ["101"])) == 1


def test_a_stopping_server_also_opens_an_orphaned_channel(
    rig: _Rig, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger="testerkit.instruments.server")
    site_a = rig.site()
    assert site_a.close_route(["101"], _left(), 1.0) is None
    rig.switch.fail_open = True
    site_a.disconnect()
    rig.wait_for(lambda: any("stays orphaned" in r.getMessage() for r in caplog.records))
    rig.switch.fail_open = False
    rig.server.stop(force=True)
    assert ("open", ["101"]) in rig.switch.calls


def test_the_orchestrator_opens_a_local_orphan_before_serving(tmp_path: Path, rig: _Rig) -> None:
    resource = f"FAKE::{uuid4().hex}::INSTR"
    _killed_owner(tmp_path, resource)
    assert [m.channel for m in orphaned_keys(f"{resource}#ch#")] == ["101"]
    switch = _Switch()
    _recover_served_switch_orphans(
        {"mux": switch},
        {"mux": StationInstrumentConfig(type="switch", resource_name=resource)},
        uuid4(),
        "bench_07",
    )
    assert switch.calls == [("open", ["101"])]
    assert orphaned_keys(f"{resource}#ch#") == []


class _LoadedSwitch(_Switch):
    """The class a station's ``driver:`` path loads; the connected instances are kept."""

    instances: list[_LoadedSwitch] = []

    def __init__(self, resource_name: str = "") -> None:
        super().__init__()
        self.instances.append(self)


@pytest.mark.filterwarnings("ignore::testerkit.config_errors.ConfigWarning")
def test_a_lazily_connected_switch_has_local_orphans_opened_before_it_is_served(
    tmp_path: Path,
) -> None:
    resource = f"FAKE::{uuid4().hex}::INSTR"
    _killed_owner(tmp_path, resource)
    assert [m.channel for m in orphaned_keys(f"{resource}#ch#")] == ["101"]
    _LoadedSwitch.instances.clear()
    config = StationInstrumentConfig(
        type="switch", resource_name=resource, driver=f"{__name__}._LoadedSwitch"
    )
    connector = site_runner._connector_for("mux", config, uuid4(), "bench_07")
    server = InstrumentServer({}, connectors={"mux": connector}, concurrent_roles={"mux"})
    server.start()
    try:
        assert _LoadedSwitch.instances == []  # nothing connects before a site asks
        assert server.address is not None
        proxy = RemoteInstrumentProxy(server.address, "mux")
        proxy.connect()  # the first ask connects the role
        proxy.open_all()  # a request the first site makes
        proxy.disconnect()
    finally:
        server.stop(force=True)
    (switch,) = _LoadedSwitch.instances
    # The orphan opens before the request the site made is served.
    assert switch.calls == [("open", ["101"]), ("open_all",)]
    assert orphaned_keys(f"{resource}#ch#") == []


@pytest.mark.parametrize("gone", ["held by another run", "note gone"])
def test_a_leftover_that_is_no_longer_one_is_not_opened(rig: _Rig, gone: str) -> None:
    site_a, site_b = rig.site(), rig.site()
    assert site_a.close_route(["101"], _left(), 1.0) is None
    rig.switch.fail_open = True
    with pytest.raises(RuntimeError):
        site_a.open_route(["101"], 1.0)
    rig.switch.fail_open = False

    key = channel_key(rig.resource, "101")
    if gone == "note gone":
        clear_holder(key)
        assert site_b.close_route(["102"], _right(), 1.0) is None
    else:  # another run opened the leftover and closed the channel for itself
        other = _holder("elsewhere", "rail").model_copy(update={"session_id": uuid4()})
        lock = acquire_resource(key, other)
        try:
            assert site_b.close_route(["102"], _right(), 1.0) is None
        finally:
            release_resource(key, lock)
        assert site_b.close_route(["103"], _right(), 1.0) is None  # forgotten for good

    assert ("open", ["101"]) not in rig.switch.calls
