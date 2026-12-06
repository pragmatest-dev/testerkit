"""``testerkit station list`` and ``station show <name>`` (Y56, Y136)."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from testerkit.cli import main

_FAMILY = """\
name: Family
instruments:
  psu:
    type: psu
    definition: generic_psu
    resource_name: ASRL1::INSTR
    mock: true
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "testerkit.yaml").write_text("name: demo\n")
    stations = tmp_path / "stations"
    stations.mkdir()
    (tmp_path / "instruments").mkdir()
    (tmp_path / "instruments" / "generic_psu.yaml").write_text(
        "manufacturer: Acme\nmodel: PSU-1\ntype: psu\n"
    )
    (stations / "family.yaml").write_text(_FAMILY)
    (stations / "bench_a.yaml").write_text("name: A\nbase: family\n")
    (stations / "bench_b.yaml").write_text("name: B\nbase: family\n")
    (stations / "solo.yaml").write_text("name: Solo\n")
    return tmp_path


def _invoke(*args: str):
    return CliRunner().invoke(main, list(args))


def test_list_prints_ids_and_what_builds_on_a_base(project: Path) -> None:
    result = _invoke("station", "list")

    assert result.exit_code == 0
    assert result.output.splitlines() == [
        "bench_a",
        "bench_b",
        "family (base of bench_a, bench_b)",
        "solo",
    ]


def test_list_with_no_definitions_says_how_to_add_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    result = _invoke("station", "list")

    assert result.exit_code == 0
    assert "No station definitions found" in result.output
    assert "stations/<name>.yaml" in result.output


def test_show_prints_the_resolved_roles(project: Path) -> None:
    result = _invoke("station", "show", "bench_a")

    assert result.exit_code == 0
    lines = result.output.splitlines()
    assert "station: bench_a" in lines
    assert not any(line.startswith("base:") for line in lines)
    assert "# bench_a (stations/bench_a.yaml), built on family (stations/family.yaml)" in lines
    assert f"# paths relative to the project folder {project.resolve()}" in lines
    assert "instruments:" in lines
    assert any('definition: "generic_psu"' in line for line in lines)


def test_show_a_station_built_on_nothing_prints_no_comment_line(project: Path) -> None:
    result = _invoke("station", "show", "solo")

    assert result.exit_code == 0
    assert not any(line.startswith("# ") for line in result.output.splitlines())
    assert not any(line.startswith("# paths relative to") for line in result.output.splitlines())


def test_show_an_unknown_name_exits_1(project: Path) -> None:
    result = _invoke("station", "show", "nope")

    assert result.exit_code == 1
    assert "Station not found: nope" in result.output


def test_stations_is_an_unknown_command() -> None:
    result = _invoke("stations", "list")

    assert result.exit_code == 2
    assert "No such command 'stations'" in result.output


def test_list_shows_good_stations_and_the_broken_file_as_a_problem(project: Path) -> None:
    (project / "stations" / "broken.yaml").write_text("name: Broken\nbogus: 1\n")

    result = _invoke("station", "list")

    assert result.exit_code == 0
    lines = result.output.splitlines()
    assert lines[:4] == [
        "bench_a",
        "bench_b",
        "family (base of bench_a, bench_b)",
        "solo",
    ]
    problems = [line for line in lines if "broken" in line]
    assert len(problems) == 1
    assert "bogus" in problems[0]
