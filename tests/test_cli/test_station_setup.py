"""``testerkit station setup``: scan, ask only what a scan cannot know, write via the store."""

from __future__ import annotations

import socket
from pathlib import Path

import pytest
from click.testing import CliRunner

from testerkit.cli import main
from testerkit.instruments.discovery import FixtureDiscovery, InstrumentDiscovery
from testerkit.models.instrument import InstrumentInfo
from testerkit.store import load_asset, load_station


class _FakeScan(InstrumentDiscovery):
    name = "fakescan"
    found: dict[str, InstrumentInfo | None] = {}

    def discover(self) -> list[str]:
        return list(self.found)

    def get_info(self, resource_name: str) -> InstrumentInfo | None:
        return self.found[resource_name]


class _FakeFixtureScan(FixtureDiscovery):
    name = "fakefixturescan"

    def discover(self) -> list[str]:
        return ["JIG::1"]

    def get_info(self, resource_name: str) -> InstrumentInfo | None:
        return InstrumentInfo(manufacturer="Jig Co", model="J1", serial_number="J-1")


_PSU = InstrumentInfo(manufacturer="Acme", model="PSU-1", serial_number="S1")
_DMM = InstrumentInfo(manufacturer="Acme", model="DMM-9", serial_number="S2")


@pytest.fixture(autouse=True)
def scan(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(_FakeScan, "found", {"FAKE::1": _PSU, "FAKE::2": _DMM})
    return _FakeScan


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path / "home"))
    return tmp_path


def _setup(input_text: str, *extra: str):
    return CliRunner().invoke(
        main, ["station", "setup", "--protocol", "fakescan", *extra], input=input_text
    )


# Station id, then per instrument: role, type (only for a model with no definition),
# calibration due (blank skips); then the confirmation.
_FIRST_RUN = "bench_01\npsu\npsu\n2027-01-31\ndmm\ndmm\n\ny\n"


def test_setup_writes_station_definitions_and_asset(project: Path) -> None:
    result = _setup(_FIRST_RUN)

    assert result.exit_code == 0, result.output
    station = load_station(project / "stations" / "bench_01.yaml")
    assert station.instruments["psu"].definition == "acme_psu_1"
    assert station.instruments["psu"].resource_name == "FAKE::1"
    assert station.instruments["psu"].type == "psu"
    assert (project / "instruments" / "acme_psu_1.yaml").read_text().count("PSU-1") == 1
    asset = load_asset(project / "assets" / "acme_psu_1_S1.yaml")
    assert asset.serial_number == "S1"  # type: ignore[union-attr]
    assert str(asset.cal_due) == "2027-01-31"  # type: ignore[union-attr]
    assert not (project / "assets" / "acme_dmm_9_S2.yaml").exists()  # no date given


def test_every_file_setup_writes_passes_validate(project: Path) -> None:
    _setup(_FIRST_RUN)

    result = CliRunner().invoke(main, ["validate"])

    assert result.exit_code == 0, result.output


def test_a_model_with_a_definition_is_not_asked_for_a_type(project: Path) -> None:
    (project / "instruments").mkdir()
    (project / "instruments" / "acme_psu_1.yaml").write_text(
        "manufacturer: Acme\nmodel: PSU-1\ntype: psu\n"
    )

    # station, psu role, cal (no type prompt), dmm role, dmm type, cal, confirm
    result = _setup("bench_01\npsu\n\ndmm\ndmm\n\ny\n")

    assert result.exit_code == 0, result.output
    assert load_station(project / "stations" / "bench_01.yaml").instruments["psu"].type == "psu"
    assert "Type of Acme PSU-1" not in result.output


def test_a_rerun_with_nothing_new_writes_nothing(project: Path) -> None:
    _setup(_FIRST_RUN)
    before = (project / "stations" / "bench_01.yaml").read_text()

    result = _setup("bench_01\n\n\n")

    assert result.exit_code == 0, result.output
    assert "No changes" in result.output
    assert (project / "stations" / "bench_01.yaml").read_text() == before


def test_a_rerun_shows_and_writes_only_the_difference(project: Path, scan) -> None:
    _setup(_FIRST_RUN)
    scan.found = {"FAKE::1": _PSU, "FAKE::7": _DMM}

    # station; psu matches its role (cal blank); the dmm at the new address is named dmm
    # (it has a definition now: no type), cal blank; then the confirmation.
    result = _setup("bench_01\n\ndmm\n\nn\n")
    declined = (project / "stations" / "bench_01.yaml").read_text()
    result_yes = _setup("bench_01\n\ndmm\n\ny\n")

    assert "change role dmm: resource_name FAKE::2 -> FAKE::7" in result.output
    assert "change role psu" not in result.output
    assert "FAKE::2" in declined  # declining wrote nothing
    assert result_yes.exit_code == 0, result_yes.output
    station = load_station(project / "stations" / "bench_01.yaml")
    assert station.instruments["dmm"].resource_name == "FAKE::7"
    assert station.instruments["psu"].resource_name == "FAKE::1"


def test_skip_leaves_an_instrument_out(project: Path) -> None:
    result = _setup("bench_01\nskip\ndmm\ndmm\n\ny\n")

    assert result.exit_code == 0, result.output
    assert set(load_station(project / "stations" / "bench_01.yaml").instruments) == {"dmm"}


def test_no_wrapper_keys_or_scaffold_flag_are_written(project: Path) -> None:
    _setup(_FIRST_RUN)

    text = (project / "stations" / "bench_01.yaml").read_text()

    for forbidden in ("station:", "resources:", "scaffold"):
        assert forbidden not in text


@pytest.mark.parametrize("old", ["init", "update"])
def test_the_old_commands_are_unknown(old: str) -> None:
    result = CliRunner().invoke(main, ["station", old])

    assert result.exit_code != 0
    assert "No such command" in result.output


def test_an_instrument_discovery_plugin_appears_in_discover(project: Path) -> None:
    result = CliRunner().invoke(main, ["discover", "--no-identify"])

    assert "FAKESCAN" in result.output
    assert "FAKEFIXTURESCAN" not in result.output


def _on_host(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    monkeypatch.setattr(socket, "gethostname", lambda: name)


def test_the_first_bench_keeps_its_hostname_and_addresses_in_the_station_file(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ruling 3 (decisions 19a/19b): one bench's facts live in its station file."""
    _on_host(monkeypatch, "pc-one")

    result = _setup(_FIRST_RUN)

    assert result.exit_code == 0, result.output
    station = load_station(project / "stations" / "bench_01.yaml")
    assert station.hostname == "pc-one"
    assert station.instruments["dmm"].resource_name == "FAKE::2"
    assert not (project / "assets").exists() or not list((project / "assets").glob("bench_*"))


def test_a_further_bench_writes_an_asset_record_and_never_the_shared_station_file(
    project: Path, scan, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Y62/Y68: per-copy facts go in an asset record once the station has a copy."""
    _on_host(monkeypatch, "pc-one")
    _setup(_FIRST_RUN)
    shared = (project / "stations" / "bench_01.yaml").read_text()

    _on_host(monkeypatch, "pc-two")
    scan.found = {"FAKE::9": _PSU, "FAKE::2": _DMM}  # dmm: the same address as on pc-one
    # station; the serial of this copy; psu and dmm match their roles by definition (no
    # question); two calibration prompts (blank); confirm.
    result = _setup("bench_01\n02\n\n\ny\n")

    assert result.exit_code == 0, result.output
    assert (project / "stations" / "bench_01.yaml").read_text() == shared
    asset = load_asset(project / "assets" / "bench_01_02.yaml")
    assert asset.station == "bench_01"  # type: ignore[union-attr]
    assert asset.hostname == "pc-two"  # type: ignore[union-attr]
    assert asset.serial_number == "02"
    roles = asset.instruments  # type: ignore[union-attr]
    assert roles["psu"].resource_name == "FAKE::9"
    assert roles["dmm"].resource_name == "FAKE::2"
    assert CliRunner().invoke(main, ["validate"]).exit_code == 0

    # run again on the same machine: the copy matches the scan, nothing to write
    again = _setup("bench_01\n\n\n")
    assert "No changes" in again.output


def test_a_further_bench_is_told_which_role_the_scan_missed(
    project: Path, scan, monkeypatch: pytest.MonkeyPatch
) -> None:
    _on_host(monkeypatch, "pc-one")
    _setup(_FIRST_RUN)
    _on_host(monkeypatch, "pc-two")
    scan.found = {"FAKE::9": _PSU}

    first, again = _setup("bench_01\n02\n\ny\n"), _setup("bench_01\n\n")

    assert "Written" in first.output and "no address for `dmm`" in first.output
    assert "No changes" in again.output and "no address for `dmm`" in again.output


def test_the_first_bench_with_an_asset_need_not_repeat_its_addresses(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _on_host(monkeypatch, "pc-one")
    _setup(_FIRST_RUN)
    (project / "assets" / "one.yaml").write_text(
        "station: bench_01\nserial_number: '01'\nhostname: pc-one\n"
    )

    assert "No changes" in _setup("bench_01\n\n\n").output


def test_a_further_bench_cannot_reuse_another_copys_serial(
    project: Path, scan, monkeypatch: pytest.MonkeyPatch
) -> None:
    _on_host(monkeypatch, "pc-one")
    _setup(_FIRST_RUN)
    _on_host(monkeypatch, "pc-two")
    _setup("bench_01\n02\n\n\ny\n")

    _on_host(monkeypatch, "pc-three")
    result = _setup("bench_01\n02\n")

    assert result.exit_code == 1
    assert "already a copy of station 'bench_01'" in result.output
