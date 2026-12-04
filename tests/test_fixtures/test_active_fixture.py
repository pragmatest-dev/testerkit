"""Active fixtures (L6-7): a fixture with a driver and/or built-in instruments (Y70, Y66, Y41)."""

from __future__ import annotations

import textwrap
from pathlib import Path
from typing import cast
from uuid import uuid4

import pytest
from pydantic import ValidationError

from testerkit.config_errors import ConfigError
from testerkit.data.event_log import EventLog
from testerkit.instruments.lifecycle import IdentityMismatch
from testerkit.instruments.pool import InstrumentPool
from testerkit.models.asset import FixtureAsset
from testerkit.models.instrument import InstrumentRecord
from testerkit.models.station import StationDefinition
from testerkit.models.test_config import FixtureDefinition
from testerkit.store import (
    check_assets,
    check_fixture_fit,
    fixture_roles,
    overlay_fixture_asset,
    station_with_fixture,
)

pytest_plugins = ["pytester"]

_INI = textwrap.dedent(
    """
    [pytest]
    addopts = -p no:testerkit -p testerkit.pytest_plugin
    asyncio_default_fixture_loop_scope = function
    """
)


def _fixture(**data) -> FixtureDefinition:
    return FixtureDefinition.model_validate(
        {
            "id": "jig",
            "connections": {"vout": {"uut_pin": "TP_VOUT", "instrument_role": "dmm"}},
            "instruments": {"mux": {"type": "switch", "mock": True}},
            **data,
        }
    )


def _station(*roles: str) -> StationDefinition:
    return StationDefinition.model_validate(
        {"id": "bench_01", "instruments": {r: {"type": "dmm", "mock": True} for r in roles}}
    )


def test_a_fixture_takes_a_driver_a_resource_name_and_instruments() -> None:
    fixture = _fixture(driver="my.Controller", resource_name="COM9")

    assert fixture.driver == "my.Controller"
    assert fixture.resource_name == "COM9"
    assert set(fixture.instruments) == {"mux"}


def test_a_fixture_role_needs_a_type_or_a_definition_like_a_station_role() -> None:
    with pytest.raises(ValidationError, match="type"):
        _fixture(instruments={"mux": {"mock": True}})


def test_an_active_fixture_with_sites_is_rejected_up_front() -> None:
    with pytest.raises(ValidationError, match="can't be shared across sites yet"):
        _fixture(sites=[{"name": "left"}, {"name": "right"}])


def test_a_passive_fixture_with_sites_is_still_fine() -> None:
    fixture = _fixture(instruments={}, sites=[{"name": "left"}, {"name": "right"}])

    assert len(fixture.sites) == 2


def test_a_connection_may_name_a_role_the_fixture_owns() -> None:
    fixture = _fixture(
        connections={"sel": {"uut_pin": "TP1", "instrument_role": "mux"}},
    )

    check_fixture_fit(fixture, [], _station("dmm"))  # mux is on the fixture, dmm is not wired here


def test_a_role_on_neither_station_nor_fixture_is_an_error_naming_the_roles() -> None:
    fixture = _fixture(connections={"sel": {"uut_pin": "TP1", "instrument_role": "scope"}})

    with pytest.raises(ConfigError, match=r"scope.*dmm.*mux"):
        check_fixture_fit(fixture, [], _station("dmm"))


def test_a_role_on_both_station_and_fixture_is_a_load_error_naming_both() -> None:
    with pytest.raises(ConfigError, match=r"'mux'.*station 'bench_01'.*fixture 'jig'"):
        check_fixture_fit(_fixture(), [], _station("dmm", "mux"))


def test_the_fixtures_own_driver_is_a_role_named_by_the_fixture_id() -> None:
    fixture = _fixture(driver="my.Controller", resource_name="COM9", instruments={})

    roles = fixture_roles(fixture, serial="C-1")

    assert set(roles) == {"jig"}
    assert roles["jig"].driver == "my.Controller"
    assert roles["jig"].resource_name == "COM9"
    assert roles["jig"].serial_number == "C-1"


def test_a_station_role_named_like_the_fixture_collides_with_its_driver() -> None:
    fixture = _fixture(driver="my.Controller", instruments={})

    with pytest.raises(ConfigError, match=r"'jig'.*station 'bench_01'.*fixture 'jig'"):
        station_with_fixture(_station("jig"), fixture)


def test_the_station_with_the_fixture_has_both_sets_of_roles() -> None:
    combined = station_with_fixture(_station("dmm"), _fixture())

    assert set(combined.instruments) == {"dmm", "mux"}


def test_a_passive_fixture_adds_no_roles() -> None:
    combined = station_with_fixture(_station("dmm"), _fixture(instruments={}))

    assert set(combined.instruments) == {"dmm"}


def test_the_asset_overrides_the_fixtures_resource_names() -> None:
    fixture = _fixture(
        driver="my.Controller",
        resource_name="COM9",
        instruments={"mux": {"type": "switch", "resource_name": "COM1"}},
    )
    asset = FixtureAsset.model_validate(
        {
            "id": "jig_07",
            "fixture": "jig",
            "serial_number": "07",
            "resource_name": "COM10",
            "instruments": {"mux": {"resource_name": "COM2", "serial_number": "M-7"}},
        }
    )

    over = overlay_fixture_asset(fixture, asset)

    assert over.resource_name == "COM10"
    assert over.instruments["mux"].resource_name == "COM2"
    assert over.instruments["mux"].serial_number == "M-7"


def test_an_asset_role_the_fixture_lacks_is_an_error() -> None:
    asset = FixtureAsset.model_validate(
        {"id": "jig_07", "fixture": "jig", "serial_number": "07", "instruments": {"x": {}}}
    )

    with pytest.raises(ConfigError, match="'x'.*fixture 'jig'"):
        overlay_fixture_asset(_fixture(), asset)


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path / "home"))
    return tmp_path


def test_an_asset_naming_a_role_the_fixture_lacks_fails_the_asset_check(project: Path) -> None:
    (project / "fixtures").mkdir()
    (project / "fixtures" / "jig.yaml").write_text("name: Jig\n")
    (project / "assets").mkdir()
    (project / "assets" / "jig_07.yaml").write_text(
        "fixture: jig\nserial_number: '07'\ninstruments:\n  x: {resource_name: COM1}\n"
    )

    with pytest.raises(ConfigError, match="'x' is not a role of fixture 'jig'"):
        check_assets()


class _Controller:
    """A fixture controller that reports its identity through typed attributes."""

    def __init__(self, model="JIG-1", serial="C-1") -> None:
        self.manufacturer = "Acme"
        self.model = model
        self.serial = serial

    def disconnect(self) -> None:
        pass


class _Log:
    def __init__(self) -> None:
        self.events: list = []

    def emit(self, event) -> None:
        self.events.append(event)


def _connect_fixture(monkeypatch, driver, *, pin=None):
    monkeypatch.setattr("testerkit.instruments.pool.load_and_connect", lambda *a, **kw: driver)
    monkeypatch.setattr("testerkit.instruments.pool._resolve_driver_class", lambda *a: None)
    pool = InstrumentPool(session_id=uuid4(), event_log=cast(EventLog, _Log()), channel_store=None)
    record = InstrumentRecord(
        role="jig",
        instrument_id="jig",
        resource_name="COM9",
        driver="my.Controller",
        serial_number=pin,
        declared_model="JIG-1",
    )
    return pool, record


@pytest.mark.filterwarnings("ignore:.*no calibration record:testerkit.config_errors.ConfigWarning")
def test_the_fixtures_reported_model_is_checked_and_recorded(monkeypatch) -> None:
    pool, record = _connect_fixture(monkeypatch, _Controller(model="JIG-1"))

    pool.connect("jig", record)

    assert record.info.model == "JIG-1"
    assert record.info.serial == "C-1"


def test_a_wrong_fixture_model_stops_the_run(monkeypatch) -> None:
    pool, record = _connect_fixture(monkeypatch, _Controller(model="JIG-2"))

    with pytest.raises(IdentityMismatch, match="JIG-1"):
        pool.connect("jig", record)


def test_a_given_serial_must_match_the_reported_one(monkeypatch) -> None:
    pool, record = _connect_fixture(monkeypatch, _Controller(serial="C-1"), pin="C-9")

    with pytest.raises(IdentityMismatch, match="C-9"):
        pool.connect("jig", record)


def test_a_fixture_owned_role_is_a_test_argument_once_the_fixture_is_chosen(
    pytester: pytest.Pytester,
) -> None:
    pytester.makeini(_INI)
    pytester.mkdir("stations")
    (pytester.path / "stations" / "bench.yaml").write_text(
        "instruments:\n  dmm: {type: dmm, mock: true}\n"
    )
    pytester.mkdir("fixtures")
    (pytester.path / "fixtures" / "jig.yaml").write_text(
        "instruments:\n  mux: {type: switch, mock: true}\n"
    )
    pytester.makepyfile(
        test_one="""
        def test_uses_the_fixture_role(mux, dmm):
            assert mux is not None and dmm is not None
        """
    )

    result = pytester.runpytest("--mock-instruments", "--fixture", "jig")

    result.assert_outcomes(passed=1)


def test_a_fixture_owned_role_is_not_found_when_no_fixture_is_chosen(
    pytester: pytest.Pytester,
) -> None:
    pytester.makeini(_INI)
    pytester.mkdir("stations")
    (pytester.path / "stations" / "bench.yaml").write_text(
        "instruments:\n  dmm: {type: dmm, mock: true}\n"
    )
    pytester.mkdir("fixtures")
    (pytester.path / "fixtures" / "jig.yaml").write_text(
        "instruments:\n  mux: {type: switch, mock: true}\n"
    )
    pytester.makepyfile(test_one="def test_uses_the_fixture_role(mux):\n    pass\n")

    result = pytester.runpytest("--mock-instruments")

    assert result.ret != 0
    # our error names the fixture that provides the role, not pytest's "fixture not found"
    output = result.stdout.str() + result.stderr.str()
    assert "role 'mux' belongs to fixture jig, which this run did not choose" in output
    assert "pass --fixture jig" in output
    assert "fixture 'mux' not found" not in output
