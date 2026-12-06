"""``testerkit part list`` and ``part show <name>`` (Y136)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from testerkit.cli import main

_BASE = """\
name: Base board
revision: A
pins:
  VOUT:
    designator: J1.1
    net: VOUT_3V3
characteristics:
  vout:
    function: dc_voltage
    direction: output
    unit: V
    pin: VOUT
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "testerkit.yaml").write_text("name: demo\n")
    parts = tmp_path / "parts"
    parts.mkdir()
    (parts / "base_board.yaml").write_text(_BASE)
    (parts / "variant.yaml").write_text("name: Variant\nbase: base_board\n")
    return tmp_path


def _invoke(*args: str):
    return CliRunner().invoke(main, list(args))


def test_list_prints_one_id_per_line(project: Path) -> None:
    result = _invoke("part", "list")

    assert result.exit_code == 0
    assert result.output.splitlines() == ["base_board (base of variant)", "variant"]


def test_list_json_has_parts_and_problems(project: Path) -> None:
    (project / "parts" / "broken.yaml").write_text("name: [unclosed\n")

    result = _invoke("part", "list", "--json")

    assert result.exit_code == 0
    body = json.loads(result.output)
    assert sorted(p["id"] for p in body["parts"]) == ["base_board", "variant"]
    assert [p["id"] for p in body["problems"]] == ["broken"]


def test_list_with_no_parts_says_how_to_add_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    result = _invoke("part", "list")

    assert result.exit_code == 0
    assert "parts/<name>.yaml" in result.output


def test_show_prints_the_resolved_definition(project: Path) -> None:
    result = _invoke("part", "show", "variant")

    assert result.exit_code == 0
    assert result.output.startswith("part: variant")
    assert 'name: "Variant"' in result.output
    assert 'designator: "J1.1"' in result.output
    assert "part_number" not in result.output  # equal to the id: left out
    lines = result.output.splitlines()
    assert "# variant (parts/variant.yaml), built on base_board (parts/base_board.yaml)" in lines
    assert not any(line.startswith("base:") for line in lines)


def test_show_a_part_built_on_nothing_prints_no_comment_line(project: Path) -> None:
    result = _invoke("part", "show", "base_board")

    assert result.exit_code == 0
    assert not any(line.startswith("# ") for line in result.output.splitlines())


def test_show_unknown_part_exits_1(project: Path) -> None:
    result = _invoke("part", "show", "nope")

    assert result.exit_code == 1
    assert "Part not found: nope" in result.output
