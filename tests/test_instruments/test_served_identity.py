"""A served role's identity is checked once, where it connects; each site records it (Y197)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import cast
from uuid import uuid4

import pytest

from testerkit.config_errors import ConfigError
from testerkit.data.event_log import EventLog
from testerkit.data.events import IdentityVerified, InstrumentConnected
from testerkit.execution.site_runner import _check_shared_identity
from testerkit.instruments.lifecycle import IdentityMismatch, IdentityUnanswered
from testerkit.instruments.pool import InstrumentPool
from testerkit.instruments.server import InstrumentServer
from testerkit.models.instrument import SERVED_IDENTITIES, InstrumentRecord, ServedIdentity
from testerkit.models.station import StationInstrumentConfig

_DEFINITION = "manufacturer: Acme\nmodel: M1\ntype: dmm\n"
_RESOURCE = "GPIB::16::INSTR"

pytestmark = pytest.mark.filterwarnings(
    "ignore:.*(no calibration record|identity_source. none):testerkit.config_errors.ConfigWarning"
)


class _Log:
    def __init__(self) -> None:
        self.events: list = []

    def emit(self, event) -> None:
        self.events.append(event)


class _Driver:
    """A driver that reports its identity through typed attributes."""

    def __init__(self, manufacturer="Acme", model="M1", serial="SN1") -> None:
        self.manufacturer = manufacturer
        self.model = model
        self.serial = serial
        self.disconnected = False

    def disconnect(self) -> None:
        self.disconnected = True


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path / "home"))
    (tmp_path / "instruments").mkdir()
    (tmp_path / "instruments" / "acme_m1.yaml").write_text(_DEFINITION)
    return tmp_path


class _LocalDriver(_Driver):
    """The class a local connect loads by its ``driver:`` path (the real load path)."""

    identity: dict[str, str] = {}

    def __init__(self, resource_name: str = "") -> None:
        super().__init__(**self.identity)


def _patched(monkeypatch: pytest.MonkeyPatch, driver: _Driver) -> None:
    """A local connect loads ``_LocalDriver``, which reports what *driver* reports."""
    monkeypatch.setattr(
        _LocalDriver,
        "identity",
        {"manufacturer": driver.manufacturer, "model": driver.model, "serial": driver.serial},
    )


def _record(definition: str | None = "acme_m1") -> InstrumentRecord:
    return InstrumentRecord(
        role="dmm",
        resource_name=_RESOURCE,
        definition=definition,
        driver=f"{__name__}._LocalDriver",
    )


def _pool(log: _Log) -> InstrumentPool:
    return InstrumentPool(session_id=uuid4(), event_log=cast(EventLog, log), channel_store=None)


def _identity_events(log: _Log) -> list[IdentityVerified]:
    return [e for e in log.events if isinstance(e, IdentityVerified)]


def _handed(driver: _Driver, definition: str | None = "acme_m1") -> ServedIdentity:
    """What the orchestrator checks where the shared role connects."""
    return _check_shared_identity(
        InstrumentRecord(role="dmm", resource_name=_RESOURCE),
        StationInstrumentConfig(type="dmm", definition=definition, resource_name=_RESOURCE),
        driver,
    )


@pytest.fixture
def served(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[InstrumentServer, _Driver]]:
    """A server serving ``dmm``; the env a multi-site site gets (identity handed over)."""
    driver = _Driver()
    server = InstrumentServer({"dmm": driver})
    server.start()
    monkeypatch.setenv("_TESTERKIT_INSTRUMENT_SERVER", server.address_str)
    monkeypatch.setenv("_TESTERKIT_SHARED_ROLES", "dmm")
    try:
        yield server, driver
    finally:
        server.stop(force=True)


def _hand_over(monkeypatch: pytest.MonkeyPatch, identity: ServedIdentity) -> None:
    monkeypatch.setenv(
        "_TESTERKIT_SHARED_IDENTITY", SERVED_IDENTITIES.dump_json({"dmm": identity}).decode()
    )


def test_a_served_role_records_the_same_identity_event_as_a_local_one(project, served, monkeypatch):
    _, driver = served
    local_log = _Log()
    _patched(monkeypatch, driver)
    monkeypatch.delenv("_TESTERKIT_INSTRUMENT_SERVER")
    local = _pool(local_log)
    local.connect("dmm", _record())
    monkeypatch.setenv("_TESTERKIT_INSTRUMENT_SERVER", served[0].address_str)
    _hand_over(monkeypatch, _handed(driver))

    served_log = _Log()
    pool = _pool(served_log)
    pool.connect("dmm", _record())

    (local_event,) = _identity_events(local_log)
    (served_event,) = _identity_events(served_log)
    assert (
        served_event.expected,
        served_event.actual,
        served_event.matches,
        served_event.mismatches,
    ) == (
        local_event.expected,
        local_event.actual,
        local_event.matches,
        local_event.mismatches,
    )
    connected = [e for e in served_log.events if isinstance(e, InstrumentConnected)]
    assert connected[-1].model == "M1"
    assert connected[-1].serial_number == "SN1"
    assert connected[-1].identity_source == "reported"
    pool.disconnect_all()


def test_a_served_mismatch_stops_the_site_with_the_local_text(project, served, monkeypatch):
    _, driver = served
    driver.model = "OTHER"
    identity = _handed(driver)
    assert identity.mismatches  # the check returns the mismatch, it does not raise
    _patched(monkeypatch, driver)
    monkeypatch.delenv("_TESTERKIT_INSTRUMENT_SERVER")
    with pytest.raises(IdentityMismatch) as local_error:
        _pool(_Log()).connect("dmm", _record())
    monkeypatch.setenv("_TESTERKIT_INSTRUMENT_SERVER", served[0].address_str)
    _hand_over(monkeypatch, identity)

    log = _Log()
    pool = _pool(log)
    with pytest.raises(IdentityMismatch) as served_error:
        pool.connect("dmm", _record())

    assert str(served_error.value) == str(local_error.value)
    (event,) = _identity_events(log)
    assert event.matches is False
    assert "dmm" not in pool.active


def test_a_served_role_with_nothing_declared_records_an_unchecked_event(
    project, served, monkeypatch
):
    _, driver = served
    _hand_over(monkeypatch, _handed(driver, definition=None))

    log = _Log()
    pool = _pool(log)
    pool.connect("dmm", _record(definition=None))

    (event,) = _identity_events(log)
    assert event.expected == {}
    assert event.matches is True
    assert event.actual["model"] == "M1"
    pool.disconnect_all()


def test_a_served_role_without_a_handed_identity_records_nothing(project, served):
    log = _Log()
    pool = _pool(log)
    pool.connect("dmm", _record())

    assert _identity_events(log) == []
    connected = [e for e in log.events if isinstance(e, InstrumentConnected)]
    assert connected[-1].model is None
    pool.disconnect_all()


def test_a_site_disconnecting_a_served_role_leaves_the_shared_driver_connected(
    project, served, monkeypatch
):
    server, driver = served
    first = _pool(_Log())
    second = _pool(_Log())
    first.connect("dmm", _record())
    second.connect("dmm", _record())

    first.disconnect_all()  # one site finishes

    assert driver.disconnected is False
    assert second.active["dmm"].model == "M1"  # the other site still uses the instrument
    second.disconnect_all()
    assert driver.disconnected is False  # only the process that owns the server disconnects it


def test_a_role_the_server_connects_on_its_first_ask_is_checked_then(project, monkeypatch):
    driver = _Driver(model="OTHER")
    calls: list[str] = []

    def connect() -> tuple[_Driver, ServedIdentity]:
        calls.append("connect")
        return driver, _handed(driver)

    server = InstrumentServer({}, connectors={"dmm": connect})
    server.start()
    monkeypatch.setenv("_TESTERKIT_INSTRUMENT_SERVER", server.address_str)
    monkeypatch.setenv("_TESTERKIT_SHARED_ROLES", "dmm")
    try:
        assert calls == []  # not connected before a site asks
        log = _Log()
        pool = _pool(log)
        with pytest.raises(IdentityMismatch):
            pool.connect("dmm", _record())
        assert calls == ["connect"]
        with pytest.raises(IdentityMismatch):  # the next site gets the same answer, once checked
            _pool(_Log()).connect("dmm", _record())
        assert calls == ["connect"]
        (event,) = _identity_events(log)
        assert event.matches is False
    finally:
        server.stop(force=True)


class _Silent(_Driver):
    """Reports its identity only through ``*IDN?``, and the question times out."""

    def __init__(self) -> None:
        self.disconnected = False

    def query(self, command: str) -> str:
        raise TimeoutError("timed out")


def test_a_served_instrument_that_does_not_answer_stops_the_site(project, served, monkeypatch):
    config = StationInstrumentConfig(type="dmm", definition="acme_m1", resource_name=_RESOURCE)
    identity = _check_shared_identity(
        InstrumentRecord(role="dmm", resource_name=_RESOURCE),
        config,
        _Silent(),
        require_answer=True,
    )
    _hand_over(monkeypatch, identity)

    log = _Log()
    with pytest.raises(IdentityUnanswered) as error:
        _pool(log).connect("dmm", _record())

    assert f"the instrument at '{_RESOURCE}' did not answer" in str(error.value)
    assert "TimeoutError: timed out" in str(error.value)
    assert "Expected model 'M1'." in str(error.value)
    (event,) = _identity_events(log)
    assert event.matches is False


def test_a_malformed_handed_identity_names_the_variable_not_a_validation_error(
    project, served, monkeypatch
):
    monkeypatch.setenv("_TESTERKIT_SHARED_IDENTITY", '{"dmm": {"expected": 5, "bogus": true}}')
    pool = _pool(_Log())
    with pytest.raises(ConfigError, match="_TESTERKIT_SHARED_IDENTITY"):
        pool.connect("dmm", _record())
    assert "dmm" not in pool.active


def test_an_unparseable_handed_identity_names_the_variable(project, served, monkeypatch):
    monkeypatch.setenv("_TESTERKIT_SHARED_IDENTITY", "not json")
    with pytest.raises(ConfigError, match="_TESTERKIT_SHARED_IDENTITY"):
        _pool(_Log()).connect("dmm", _record())
