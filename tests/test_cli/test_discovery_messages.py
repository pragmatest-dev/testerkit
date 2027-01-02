"""Discovery, ``station check`` and ``station setup`` say what is wrong (#135, #146, #147, #304).

No instrument and no VISA library is needed: PyVISA, zeroconf and pyserial are stand-ins.
"""

from __future__ import annotations

import json
import sys
import tomllib
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import pyvisa
import serial.tools.list_ports
import zeroconf
from click.testing import CliRunner
from pyvisa import rname
from pyvisa.resources import MessageBasedResource

from testerkit.cli import _setup, main
from testerkit.config_errors import ConfigError
from testerkit.instruments.discovery import (
    check_import,
    discover,
    get_info,
    get_protocol,
    lxi,
)
from testerkit.instruments.visa_library import connect_error_text, explain_connect_error
from testerkit.mcp.tools import discover_tool
from testerkit.models.instrument import InstrumentInfo, SearchProblem
from testerkit.models.station import StationInstrumentConfig
from testerkit.pytest_plugin import run_instruments

pytestmark = pytest.mark.filterwarnings(
    "ignore:.*(calibration record|could not query instrument identity|identity_source)"
)


def _run(*args: str):
    return CliRunner().invoke(main, list(args))


@pytest.fixture
def bench(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A project with one role that has an address and no driver."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path / "home"))
    (tmp_path / "stations").mkdir()
    (tmp_path / "stations" / "bench.yaml").write_text(
        "instruments:\n  dmm: {type: dmm, resource_name: 'TCPIP::127.0.0.1::59999::SOCKET'}\n"
    )
    return tmp_path


@pytest.fixture
def no_visa_library(monkeypatch: pytest.MonkeyPatch) -> None:
    """PyVISA's own search finds neither a VISA library nor pyvisa-py."""

    monkeypatch.delenv("PYVISA_LIBRARY", raising=False)
    monkeypatch.setattr(
        "pyvisa.ctwrapper.IVIVisaLibrary.get_library_paths", staticmethod(lambda: ())
    )
    monkeypatch.setitem(sys.modules, "pyvisa_py", None)  # as if it were not installed
    monkeypatch.delitem(pyvisa.highlevel._WRAPPERS, "py", raising=False)


def _silent(*args):
    raise TimeoutError("nothing came")


def _resource(monkeypatch: pytest.MonkeyPatch, query, read_bytes=_silent) -> MagicMock:
    """Every address opens, as a closed port does with pyvisa-py; *query* answers or raises."""
    resource = MagicMock(spec=MessageBasedResource)
    resource.query.side_effect = query
    resource.read_bytes.side_effect = read_bytes
    manager = MagicMock()
    manager.return_value.open_resource.return_value = resource
    monkeypatch.setattr(pyvisa, "ResourceManager", manager)
    return resource


def _station(bench: Path, role: str) -> None:
    (bench / "stations" / "bench.yaml").write_text(
        f"instruments:\n  dmm: {{resource_name: 'GPIB::1::INSTR', {role}}}\n"
    )


def test_station_check_fails_an_address_where_nothing_answers(bench, monkeypatch) -> None:
    _resource(monkeypatch, ConnectionRefusedError("Connection refused"))

    result = _run("station", "check", "bench")

    assert result.exit_code == 1, result.output
    assert "dmm: not reachable: nothing answered *IDN? at 'TCPIP::127.0.0.1" in result.output


def test_station_check_passes_an_instrument_that_answers_without_identity(
    bench, monkeypatch
) -> None:
    _resource(monkeypatch, lambda command: "ready")

    result = _run("station", "check", "bench")

    assert result.exit_code == 0, result.output
    assert "dmm: reachable; identity none" in result.output


@pytest.mark.parametrize("role", ["type: dmm", "type: switch"])
def test_station_check_fails_a_role_without_a_driver_that_never_answers(
    bench, monkeypatch, role
) -> None:
    _station(bench, role)
    _resource(monkeypatch, _silent)

    result = _run("station", "check", "bench")

    assert result.exit_code == 1, result.output
    assert "dmm: not reachable: nothing answered *IDN?" in result.output


@pytest.mark.parametrize("where", ["role", "definition"])
def test_station_check_only_warns_for_a_driver_that_reports_no_identity(
    bench, monkeypatch, where
) -> None:
    module = f"silent_drivers_{where}"
    (bench / f"{module}.py").write_text(
        "import pyvisa\n\n\ndef Dmm(address):\n"
        "    return pyvisa.ResourceManager().open_resource(address)\n"
    )
    if where == "role":
        _station(bench, f"type: dmm, driver: {module}.Dmm")
    else:
        (bench / "instruments").mkdir()
        (bench / "instruments" / "acme_dmm.yaml").write_text(
            f"manufacturer: Acme\nmodel: DMM\ntype: dmm\ndriver: {module}.Dmm\n"
        )
        _station(bench, "type: dmm, definition: acme_dmm")
    _resource(monkeypatch, _silent)

    result = _run("station", "check", "bench")

    assert result.exit_code == 0, result.output
    assert "dmm: reachable" in result.output


def test_station_check_asks_as_the_scan_does(bench, monkeypatch) -> None:
    def line_feed_only(command):
        if resource.write_termination != "\n":
            raise TimeoutError("no reply to CR LF")
        return "ready"

    resource = _resource(monkeypatch, line_feed_only)

    result = _run("station", "check", "bench")

    assert result.exit_code == 0, result.output


def test_station_check_takes_bytes_without_a_line_as_an_answer(bench, monkeypatch) -> None:
    _resource(monkeypatch, _silent, read_bytes=lambda count: b"A")

    result = _run("station", "check", "bench")

    assert result.exit_code == 0, result.output


@pytest.mark.parametrize(
    ("library", "missing", "fix"),
    [
        ("@py", "asks for pyvisa-py (`@py`), which is not installed", "Fix: run `pip install"),
        ("@ivi", "instrument maker's VISA library (`@ivi`), and none is", "Fix: install your"),
    ],
)
@pytest.mark.parametrize(
    "command",
    [
        ["discover", "--protocol", "visa"],
        ["station", "setup", "--protocol", "visa"],
        ["station", "check", "bench"],
    ],
    ids=["discover", "setup", "check"],
)
def test_a_chosen_library_that_is_not_installed_is_named(
    bench, no_visa_library, monkeypatch, library, missing, fix, command
) -> None:
    monkeypatch.setenv("PYVISA_LIBRARY", library)

    result = _run(*command)

    # Another library may be installed, so not "no VISA library is installed".
    assert missing in result.output, result.output
    assert fix in result.output
    assert "no visa library" not in result.output.lower()
    assert "Check the connections" not in result.output


@pytest.mark.parametrize(
    ("error", "missing"),
    [
        ("ValueError: Could not locate a VISA implementation. Install ...", "no VISA library"),
        ("ValueError: Wrapper not found: No package named pyvisa_py", "(`@py`)"),
        ("OSError: Could not open VISA library:\n", "(`@ivi`)"),
    ],
)
def test_the_instrument_servers_error_names_the_missing_library(error, missing) -> None:
    assert missing in explain_connect_error(RuntimeError(error), "cabling")[0]


@pytest.mark.parametrize(
    "error",
    [
        ValueError("Wrapper not found: No package named pyvisa_sim"),
        ImportError("No module named 'pyvisa_py'"),
        RuntimeError("ValueError: bad range"),
        OSError("Could not open VISA library:\n/opt/visa.so: wrong ELF class"),
    ],
)
def test_another_error_is_never_a_missing_library(error) -> None:
    assert explain_connect_error(error, "cabling") == (str(error), "cabling")


def test_a_shared_instrument_names_the_missing_library(no_visa_library) -> None:
    with pytest.raises(ValueError) as error:
        pyvisa.ResourceManager()

    text = connect_error_text(error.value)

    assert text.startswith("no VISA library is installed. Fix: ")


@pytest.mark.parametrize("known", ["visa", "lxi"])
def test_setup_asks_once_for_an_address_two_scans_return(bench, monkeypatch, known) -> None:
    psu = InstrumentInfo(manufacturer="Acme", model="PSU", serial_number="S1")
    results = {
        "visa": [("TCPIP0::192.0.2.7::inst0::INSTR", psu if known == "visa" else None)],
        "lxi": [("TCPIP::192.0.2.7::INSTR", psu if known == "lxi" else None)],
    }
    if known == "visa":
        results["lxi"] = [("TCPIP::192.0.2.7::INSTR", psu)]
    monkeypatch.setattr(_setup, "discover_and_identify", lambda *args, **_: results)

    answered = _setup.scan(())

    spelling = "TCPIP0::192.0.2.7::inst0::INSTR" if known == "visa" else "TCPIP::192.0.2.7::INSTR"
    assert answered == [(spelling, psu)]


def test_setup_says_what_the_scan_could_not_do_as_discover_does(monkeypatch, capsys) -> None:
    def scanned(*_: object, problems: dict[str, SearchProblem]) -> dict:
        problems["acme"] = SearchProblem(searched=True, message="Not identified. No such field")
        return {"acme": [("LB::1", None)]}

    monkeypatch.setattr(_setup, "discover_and_identify", scanned)

    assert _setup.scan(()) == []
    assert "ACME: Not identified. No such field" in capsys.readouterr().out


def test_setup_keeps_one_name_from_two_plugins_unless_it_is_a_visa_address(
    monkeypatch,
) -> None:
    daq = InstrumentInfo(manufacturer="NI", model="USB-6009")
    relay = InstrumentInfo(manufacturer="Acme", model="Relay")
    results = {"ni": [("Dev1", daq)], "acme": [("Dev1", relay)]}
    monkeypatch.setattr(_setup, "discover_and_identify", lambda *args, **_: results)

    assert _setup.scan(()) == [("Dev1", daq), ("Dev1", relay)]


def test_setup_keeps_a_role_whose_address_is_spelled_another_way(monkeypatch) -> None:
    roles = {
        "psu": StationInstrumentConfig(
            type="psu", definition="acme_psu", resource_name="TCPIP0::192.0.2.7::inst0::INSTR"
        )
    }
    found = MagicMock(id="acme_psu", type="psu")
    monkeypatch.setattr(_setup, "find_by_model", lambda *args: found)
    psu = InstrumentInfo(manufacturer="Acme", model="PSU")

    plan = _setup.plan_instrument_setup([("TCPIP::192.0.2.7::INSTR", psu)], roles)

    assert plan.lines == []


def test_discover_says_that_no_visa_library_is_installed(no_visa_library) -> None:
    result = _run("discover", "--protocol", "visa")

    assert "VISA: No VISA library is installed" in result.output
    assert "pip install pyvisa-py" in result.output
    assert "No instruments found" not in result.output


def test_station_setup_says_that_no_visa_library_is_installed(bench, no_visa_library) -> None:
    result = _run("station", "setup", "--protocol", "visa")

    assert "No VISA library is installed" in result.output
    assert "Check the connections" not in result.output


def test_station_check_says_that_no_visa_library_is_installed(bench, no_visa_library) -> None:
    result = _run("station", "check", "bench")

    assert result.exit_code == 1
    assert "not reachable: no VISA library is installed" in result.output


def test_a_run_names_the_missing_library_instead_of_the_cabling(
    no_visa_library, monkeypatch
) -> None:
    for name in ("load_run_station", "take_fixture_driver", "role_file"):
        monkeypatch.setattr(run_instruments, name, lambda *args: None)
    pool = MagicMock()
    pool.connect.side_effect = lambda *args, **kwargs: pyvisa.ResourceManager()
    record = MagicMock(resource_name="GPIB::1::INSTR")

    with pytest.raises(ConfigError) as error:
        run_instruments._connect(MagicMock(), pool, "dmm", record)

    assert "could not connect: no VISA library is installed" in str(error.value)
    assert "pip install pyvisa-py" in str(error.value)
    assert "cabling" not in str(error.value)


@pytest.mark.parametrize(
    "command",
    [["discover"], ["station", "setup"], ["fixture", "setup", "jig"]],
    ids=["discover", "station-setup", "fixture-setup"],
)
def test_an_unknown_protocol_is_refused_before_the_scan(command) -> None:
    result = _run(*command, "--protocol", "vsia")

    assert result.exit_code == 2
    assert "unknown protocol 'vsia'" in result.output
    assert "visa, " in result.output or ", visa" in result.output
    assert "Scanning" not in result.output


def test_a_serial_scan_gives_visa_addresses_and_no_adapter_model(monkeypatch) -> None:
    ports = [MagicMock(device="/dev/ttyUSB0"), MagicMock(device="COM3")]
    monkeypatch.setattr(serial.tools.list_ports, "comports", lambda: ports)

    found = discover(["serial"])["serial"]

    assert found == ["ASRL/dev/ttyUSB0::INSTR", "ASRL3::INSTR"]
    assert get_info("serial", found[0]) is None


def test_an_lxi_scan_gives_visa_addresses(monkeypatch) -> None:
    class Announced:
        def __init__(self) -> None:
            self.info = MagicMock(port=8080)
            self.info.parsed_addresses.return_value = ["192.0.2.7"]

        def get_service_info(self, type_, name):
            return self.info

        def close(self) -> None:
            pass

    monkeypatch.setattr(zeroconf, "Zeroconf", Announced)
    monkeypatch.setattr(
        zeroconf, "ServiceBrowser", lambda zc, type_, listener: listener.add_service(zc, type_, "x")
    )
    fetched = MagicMock(side_effect=OSError("stand-in"))
    monkeypatch.setattr(lxi, "urlopen", fetched)

    found = lxi.discover_lxi(timeout=0)
    lxi.get_info_lxi(found[0])

    assert found == ["TCPIP::192.0.2.7::INSTR"]
    rname.parse_resource_name(found[0])
    assert fetched.call_args.args[0] == "http://192.0.2.7:8080/lxi/identification"


def test_the_ni_extra_installs_the_ni_scan() -> None:
    project = Path(__file__).parents[2] / "pyproject.toml"
    extras = tomllib.loads(project.read_text())["project"]["optional-dependencies"]

    assert any(requirement.startswith("nisyscfg") for requirement in extras["ni"])


@pytest.mark.parametrize("identify", ["--identify", "--no-identify"])
def test_a_scan_without_zeroconf_says_that_lxi_was_not_searched(monkeypatch, identify) -> None:
    monkeypatch.setitem(sys.modules, "zeroconf", None)  # as if it were not installed

    result = _run("discover", "--protocol", "lxi", identify)

    assert "LXI: Not searched." in result.output, result.output
    assert "pip install zeroconf" in result.output
    assert "No instruments found" not in result.output
    as_json = _run("discover", "--protocol", "lxi", identify, "--json")
    assert json.loads(as_json.stdout) == {"lxi": []}
    assert "pip install zeroconf" in as_json.stderr
    reply = discover_tool(["lxi"])
    assert reply["problems"]["lxi"]["searched"] is False
    assert "pip install zeroconf" in reply["problems"]["lxi"]["message"]


@pytest.mark.parametrize(
    ("library", "said"), [("pyvisa_py.highlevel", True), ("pyvisa.ctwrapper.highlevel", False)]
)
def test_pyvisa_py_without_zeroconf_says_what_it_did_not_search(monkeypatch, library, said) -> None:
    monkeypatch.setitem(sys.modules, "zeroconf", None)
    visalib = type("Library", (), {"__module__": library})()
    manager = MagicMock()
    manager.return_value.visalib = visalib
    manager.return_value.list_resources.return_value = []
    monkeypatch.setattr(pyvisa, "ResourceManager", manager)

    result = _run("discover", "--protocol", "visa")

    assert "VISA: No instruments found" in result.output, result.output
    assert ("HiSLIP" in result.output) is said


def test_a_search_that_finds_nothing_has_no_problem(monkeypatch) -> None:
    monkeypatch.setattr(serial.tools.list_ports, "comports", list)

    result = _run("discover", "--protocol", "serial", "--json")

    assert json.loads(result.stdout) == {"serial": []}


def test_a_package_that_fails_to_import_shows_its_own_error(tmp_path, monkeypatch) -> None:
    (tmp_path / "broken_vendor.py").write_text("import a_module_that_is_not_there\n")
    monkeypatch.syspath_prepend(str(tmp_path))

    with pytest.raises(ModuleNotFoundError, match="a_module_that_is_not_there"):
        check_import("broken_vendor", "pip install broken_vendor")
    with pytest.raises(ImportError, match="pip install absent_vendor"):
        check_import("absent_vendor.tools", "pip install absent_vendor")


def test_ni_without_its_own_software_is_not_searched(monkeypatch) -> None:
    errors = MagicMock()
    errors.LibraryNotInstalledError = type("LibraryNotInstalledError", (Exception,), {})
    nisyscfg = MagicMock(errors=errors)
    nisyscfg.Session.side_effect = errors.LibraryNotInstalledError("NI is not installed")
    monkeypatch.setitem(sys.modules, "nisyscfg", nisyscfg)
    monkeypatch.setitem(sys.modules, "nisyscfg.errors", errors)

    reply = discover_tool(["ni"])

    assert reply["problems"]["ni"] == {
        "searched": False,
        "message": "Not searched. NI is not installed",
    }


def test_an_identity_that_needs_a_missing_package_keeps_what_was_found(monkeypatch) -> None:
    monkeypatch.setattr(serial.tools.list_ports, "comports", lambda: [MagicMock(device="COM3")])

    def missing(self, resource_name):
        raise ImportError("pip install vendor")

    monkeypatch.setattr(type(get_protocol("serial")), "get_info", missing)

    reply = discover_tool(["serial"])

    assert [found["resource_name"] for found in reply["resources"]] == ["ASRL3::INSTR"]
    assert reply["problems"]["serial"] == {
        "searched": True,
        "message": "Not identified. pip install vendor",
    }
