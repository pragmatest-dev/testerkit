"""``testerkit fixture setup`` and ``fixture check`` (L6-9)."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from testerkit.cli import main
from testerkit.instruments.discovery import FixtureDiscovery, InstrumentDiscovery
from testerkit.models.instrument import InstrumentInfo
from testerkit.store import get_fixture

# These tests are not about calibration: a role with no record warns, which is not the point.
pytestmark = pytest.mark.filterwarnings(
    "ignore:.*(no calibration record|identity_source. none):testerkit.config_errors.ConfigWarning"
)


class _Controller(FixtureDiscovery):
    name = "fixctl"

    def discover(self) -> list[str]:
        return ["JIG::1"]

    def get_info(self, resource_name: str) -> InstrumentInfo | None:
        return InstrumentInfo(manufacturer="Jig Co", model="J1", serial_number="J-1")


class _Instruments(InstrumentDiscovery):
    name = "fixinst"

    def discover(self) -> list[str]:
        return ["FAKE::9"]

    def get_info(self, resource_name: str) -> InstrumentInfo | None:
        return InstrumentInfo(manufacturer="Acme", model="PSU-1", serial_number="S1")


class _Driver:
    def __init__(self, model="J1", serial="J-1") -> None:
        self.manufacturer = "Jig Co"
        self.model = model
        self.serial = serial

    def disconnect(self) -> None:
        pass


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path / "home"))
    (tmp_path / "fixtures").mkdir()
    (tmp_path / "parts").mkdir()
    (tmp_path / "parts" / "buck.yaml").write_text("pins:\n  VOUT: {designator: TP1}\n")
    return tmp_path


@pytest.fixture
def driver(monkeypatch: pytest.MonkeyPatch) -> dict:
    state: dict = {"driver": _Driver()}
    monkeypatch.setattr(
        "testerkit.instruments.pool.load_and_connect", lambda record, **kw: state["driver"]
    )
    monkeypatch.setattr("testerkit.instruments.pool._resolve_driver_class", lambda *a: None)
    return state


def _run(*args: str, input_text: str | None = None):
    return CliRunner().invoke(main, ["fixture", *args], input=input_text)


def test_setup_writes_the_controller_and_the_built_in_instruments(project):
    (project / "fixtures" / "jig.yaml").write_text("name: Jig\n")

    # controller number, its driver; the instrument belongs here, its role, its type
    # (no definition yet), calibration (blank); confirm.
    result = _run(
        "setup", "jig", "--protocol", "fixinst", input_text="1\nmy.Ctl\ny\npsu\npsu\n\ny\n"
    )

    assert result.exit_code == 0, result.output
    jig = get_fixture("jig")
    assert jig is not None
    assert (jig.driver, jig.resource_name) == ("my.Ctl", "JIG::1")
    assert (jig.manufacturer, jig.model) == ("Jig Co", "J1")
    assert jig.instruments["psu"].resource_name == "FAKE::9"
    assert (project / "instruments" / "acme_psu_1.yaml").exists()


def test_setup_leaves_out_an_instrument_that_is_not_built_in(project):
    (project / "fixtures" / "jig.yaml").write_text("name: Jig\n")

    result = _run("setup", "jig", "--protocol", "fixinst", input_text="\nn\ny\n")

    assert result.exit_code == 0, result.output
    jig = get_fixture("jig")
    assert jig is not None and not jig.instruments


def test_setup_of_an_unknown_fixture_is_an_error(project):
    result = _run("setup", "nope")

    assert result.exit_code == 1


def test_check_of_a_passive_fixture_reads_the_files_only(project):
    (project / "fixtures" / "jig.yaml").write_text(
        "connections:\n  v: {uut_pin: VOUT, instrument_role: dmm}\nparts: [buck]\n"
    )
    (project / "stations").mkdir()
    (project / "stations" / "bench.yaml").write_text(
        "instruments:\n  dmm: {type: dmm, mock: true}\n"
    )

    result = _run("check", "jig", "--station-definition", "bench")

    assert result.exit_code == 0, result.output
    assert "wiring: fits station bench" in result.output
    assert "passive fixture: no hardware to check" in result.output


def test_check_reports_a_pin_the_part_lacks(project):
    (project / "fixtures" / "jig.yaml").write_text(
        "connections:\n  v: {uut_pin: NOPE, instrument_role: dmm}\nparts: [buck]\n"
    )

    result = _run("check", "jig")

    assert result.exit_code == 1
    assert "NOPE" in result.output


def test_check_connects_an_active_fixture_and_checks_its_model(project, driver):
    (project / "fixtures" / "jig.yaml").write_text(
        "driver: my.Ctl\nresource_name: JIG::1\nmanufacturer: Jig Co\nmodel: J1\n"
    )

    ok = _run("check", "jig")
    driver["driver"] = _Driver(model="J2")
    bad = _run("check", "jig")

    assert ok.exit_code == 0, ok.output
    assert "jig: reachable; identity reported" in ok.output
    assert bad.exit_code == 1
    assert "identity mismatch" in bad.output


@pytest.mark.parametrize(
    ("old", "new"), [("--station", "--station-definition"), ("--part", "--part-definition")]
)
def test_check_gives_the_new_name_of_an_old_option(old: str, new: str):
    result = _run("check", "jig", old, "x")

    assert result.exit_code == 2
    assert f"{old} is now {new}" in result.output
