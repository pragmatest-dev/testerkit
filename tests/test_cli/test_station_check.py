"""``testerkit station check``: the connect-time checks without tests (L6-9)."""

from __future__ import annotations

import socket
import sys
from pathlib import Path

import pytest
from click.testing import CliRunner

from testerkit.cli import main

# These tests are not about calibration: a role with no record warns, which is not the point.
pytestmark = pytest.mark.filterwarnings(
    "ignore:.*(no calibration record|identity_source. none):testerkit.config_errors.ConfigWarning"
)


class _Driver:
    """A fake driver that reports its identity through typed attributes."""

    def __init__(self, model="PSU-1", serial="S1") -> None:
        self.manufacturer = "Acme"
        self.model = model
        self.serial = serial

    def disconnect(self) -> None:
        pass


@pytest.fixture
def connected(monkeypatch: pytest.MonkeyPatch) -> dict:
    """Drivers by role; ``resources`` records the resource_name each role connected to."""
    state: dict = {"drivers": {}, "resources": {}}

    def fake_connect(record, **kwargs):
        state["resources"][record.role] = record.resource_name
        driver = state["drivers"][record.role]
        if isinstance(driver, Exception):
            raise driver
        return driver

    monkeypatch.setattr("testerkit.instruments.pool.load_and_connect", fake_connect)
    monkeypatch.setattr("testerkit.instruments.pool._resolve_driver_class", lambda *a: None)
    return state


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path / "home"))
    for folder in ("instruments", "stations", "assets"):
        (tmp_path / folder).mkdir()
    (tmp_path / "instruments" / "acme_psu_1.yaml").write_text(
        "manufacturer: Acme\nmodel: PSU-1\ntype: psu\n"
    )
    (tmp_path / "stations" / "bench.yaml").write_text(
        "instruments:\n"
        "  psu: {type: psu, definition: acme_psu_1, resource_name: R1, serial_number: S1}\n"
        "  dmm: {type: dmm, definition: acme_psu_1, resource_name: R2, serial_number: S2}\n"
    )
    (tmp_path / "assets" / "acme_psu_1_S1.yaml").write_text(
        "instrument: acme_psu_1\nserial_number: S1\ncal_due: 2099-01-01\n"
    )
    return tmp_path


def _check(*args: str):
    return CliRunner().invoke(main, ["station", "check", *args])


def test_each_role_reports_reachability_identity_asset_and_calibration(project, connected):
    connected["drivers"] = {"psu": _Driver(serial="S1"), "dmm": _Driver(serial="S2")}

    result = _check()

    assert result.exit_code == 0, result.output
    assert "station: bench" in result.output
    assert "psu: reachable; identity reported; calibration config, due 2099-01-01" in result.output
    assert "dmm: reachable; identity reported; calibration none, no date" in result.output


def test_a_wrong_model_fails_the_check_and_exits_1(project, connected):
    connected["drivers"] = {"psu": _Driver(model="OTHER"), "dmm": _Driver(serial="S2")}

    result = _check("bench")

    assert result.exit_code == 1
    assert "psu: identity mismatch" in result.output
    assert "dmm: reachable" in result.output  # one failing role does not hide the others


def test_an_unreachable_role_is_reported_and_the_rest_still_run(project, connected):
    connected["drivers"] = {"psu": OSError("no answer"), "dmm": _Driver(serial="S2")}

    result = _check("bench")

    assert result.exit_code == 1
    assert "psu: not reachable: no answer" in result.output
    assert "dmm: reachable" in result.output


def test_the_projects_own_driver_is_found_as_a_run_finds_it(project):
    """It said ``No module named`` for a driver that both pytest and ``validate`` found."""
    (project / "testerkit.yaml").write_text("name: demo\n")
    (project / "bench_drivers_x").mkdir()
    (project / "bench_drivers_x" / "acme.py").write_text(
        "class Psu:\n"
        "    manufacturer, model, serial = 'Acme', 'PSU-1', 'S1'\n"
        "    def __init__(self, resource): pass\n"
        "    def disconnect(self): pass\n"
    )
    (project / "stations" / "bench.yaml").write_text(
        "instruments:\n"
        "  psu: {type: psu, definition: acme_psu_1, resource_name: R1, serial_number: S1,"
        " driver: bench_drivers_x.acme.Psu}\n"
    )

    result = _check()

    assert result.exit_code == 0, result.output
    assert "psu: reachable" in result.output
    assert "bench_drivers_x.acme" not in sys.modules


def test_a_station_copy_by_serial_lays_its_resource_names_over_the_roles(project, connected):
    (project / "assets" / "bench_02.yaml").write_text(
        "station: bench\nserial_number: '02'\ninstruments:\n"
        "  psu: {resource_name: R9}\n  dmm: {resource_name: R2}\n"
    )
    connected["drivers"] = {"psu": _Driver(), "dmm": _Driver(serial="S2")}

    result = _check("--station-serial-number", "02")

    assert result.exit_code == 0, result.output
    assert connected["resources"]["psu"] == "R9"
    assert connected["resources"]["dmm"] == "R2"


def test_a_mocked_role_reports_no_hardware(project, connected):
    (project / "stations" / "bench.yaml").write_text(
        "instruments:\n  psu: {type: psu, mock: true}\n"
    )
    connected["drivers"] = {"psu": _Driver()}  # a mock is built by the same call

    result = _check("bench")

    assert result.exit_code == 0, result.output
    assert "psu: mocked: no hardware checked" in result.output


def test_strict_is_rejected_and_validate_is_unknown(project):
    assert _check("--strict").exit_code != 0
    result = CliRunner().invoke(main, ["station", "validate"])
    assert result.exit_code != 0
    assert "No such command" in result.output


def test_an_unknown_station_is_an_error(project):
    result = _check("nope")

    assert result.exit_code == 1
    assert "nope" in result.output


def _on_host(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    monkeypatch.setattr(socket, "gethostname", lambda: name)


def test_the_check_chooses_a_station_file_by_its_hostname_as_a_run_does(
    project, connected, monkeypatch
):
    """The same rules as `pytest` (testerkit.copies.choose_station), not a second copy."""
    _on_host(monkeypatch, "pc-9")
    (project / "stations" / "other.yaml").write_text(
        "hostname: pc-9\ninstruments:\n"
        "  psu: {type: psu, definition: acme_psu_1, resource_name: Z1}\n"
    )
    connected["drivers"] = {"psu": _Driver()}

    result = _check()

    assert result.exit_code == 0, result.output
    assert "station: other (hostname pc-9)" in result.output
    assert connected["resources"]["psu"] == "Z1"


def test_the_check_says_which_copy_a_hostname_asset_selected(project, connected, monkeypatch):
    _on_host(monkeypatch, "pc-2")
    (project / "assets" / "bench_02.yaml").write_text(
        "station: bench\nserial_number: '02'\nhostname: pc-2\n"
        "instruments:\n  psu: {resource_name: R9}\n  dmm: {resource_name: R2}\n"
    )
    connected["drivers"] = {"psu": _Driver(), "dmm": _Driver(serial="S2")}

    result = _check()

    assert result.exit_code == 0, result.output
    assert "station: bench, copy 02 (hostname pc-2, asset bench_02)" in result.output
    assert connected["resources"]["psu"] == "R9"


def test_a_serial_on_two_station_assets_is_an_error_not_the_first_match(project, connected):
    (project / "stations" / "other.yaml").write_text("instruments: {}\n")
    (project / "assets" / "a.yaml").write_text("station: bench\nserial_number: '02'\n")
    (project / "assets" / "b.yaml").write_text("station: other\nserial_number: '02'\n")

    result = _check("--station-serial-number", "02")

    assert result.exit_code == 1
    assert "more than one station asset" in result.output
    assert "a (station bench)" in result.output and "b (station other)" in result.output


def test_an_unknown_serial_is_an_error_even_with_a_station_name(project, connected):
    result = _check("bench", "--station-serial-number", "NEW")

    assert result.exit_code == 1
    assert "no station asset has serial 'NEW'" in result.output


def test_a_template_name_is_refused_like_a_run_refuses_it(project, connected):
    (project / "stations" / "family.yaml").write_text("instruments: {}\n")
    (project / "stations" / "bench.yaml").write_text(
        "base: family\nhostname: pc-1\n"
        "instruments:\n  psu: {type: psu, definition: acme_psu_1, resource_name: R1}\n"
    )

    result = _check("family")

    assert result.exit_code == 1
    assert "is a station template" in result.output


def test_two_roles_of_one_definition_with_nothing_to_tell_them_apart_is_an_error(
    project, connected
):
    (project / "stations" / "bench.yaml").write_text(
        "instruments:\n"
        "  a: {type: psu, definition: acme_psu_1}\n"
        "  b: {type: psu, definition: acme_psu_1}\n"
    )

    result = _check("bench")

    assert result.exit_code == 1
    assert "are the same model 'PSU-1'" in result.output


def test_station_names_the_station_as_pytest_does(project, connected):
    assert _check("--station-definition", "bench").output == _check("bench").output
    assert "two stations named" in _check("bench", "--station-definition", "other").output


def test_an_unquoted_serial_is_not_suggested_back_as_the_number_read(project, connected):
    (project / "assets" / "acme_psu_1_S1.yaml").write_text(
        "instrument: acme_psu_1\nserial_number: 0123\n"
    )
    output = _check("bench").output
    assert "as you wrote it" in output
    assert '"83"' not in output


def test_a_command_imports_what_pytest_imports(project, connected, monkeypatch):
    monkeypatch.setattr(sys, "path", list(sys.path))
    (project / "pyproject.toml").write_text('[tool.pytest.ini_options]\npythonpath = ["."]\n')
    _check("bench")
    assert str(project.resolve()) in sys.path


def test_the_old_serial_option_gives_the_new_one():
    result = _check("--station-serial", "02")

    assert result.exit_code == 2
    assert "--station-serial is now --station-serial-number" in result.output


def test_the_old_station_option_gives_the_new_one():
    result = _check("--station", "bench")

    assert result.exit_code == 2
    assert "--station is now --station-definition" in result.output
    assert "column name" not in result.output
