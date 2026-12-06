"""``testerkit fixture list`` and ``fixture show <name>`` (Y136)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from testerkit.cli import main

_BASE = """\
name: Bench
parts: [buck]
connections:
  vout:
    uut_pin: TP_VOUT
    instrument_role: dmm
    instrument_channel: "1"
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "testerkit.yaml").write_text("name: demo\n")
    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()
    (fixtures / "bench.yaml").write_text(_BASE)
    (fixtures / "bench_hv.yaml").write_text("name: HV bench\nbase: bench\n")
    return tmp_path


def _invoke(*args: str):
    return CliRunner().invoke(main, list(args))


def test_list_prints_one_id_per_line(project: Path) -> None:
    result = _invoke("fixture", "list")

    assert result.exit_code == 0
    assert result.output.splitlines() == ["bench (base of bench_hv)", "bench_hv"]


def test_list_json_has_fixtures_and_problems(project: Path) -> None:
    (project / "fixtures" / "broken.yaml").write_text("name: [unclosed\n")

    result = _invoke("fixture", "list", "--json")

    assert result.exit_code == 0
    body = json.loads(result.output)
    assert sorted(f["id"] for f in body["fixtures"]) == ["bench", "bench_hv"]
    assert body["fixtures"][0]["parts"] == ["buck"]
    assert body["fixtures"][0]["files"]["chain"][0]["id"] == body["fixtures"][0]["id"]
    assert [p["id"] for p in body["problems"]] == ["broken"]


def test_list_with_no_fixtures_says_how_to_add_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    result = _invoke("fixture", "list")

    assert result.exit_code == 0
    assert "fixtures/<name>.yaml" in result.output


def test_show_prints_the_resolved_definition(project: Path) -> None:
    result = _invoke("fixture", "show", "bench_hv")

    assert result.exit_code == 0
    assert result.output.startswith("fixture: bench_hv")
    assert 'instrument_role: "dmm"' in result.output
    lines = result.output.splitlines()
    assert "# bench_hv (fixtures/bench_hv.yaml), built on bench (fixtures/bench.yaml)" in lines
    assert not any(line.startswith("base:") for line in lines)


def test_show_a_fixture_built_on_nothing_prints_no_comment_line(project: Path) -> None:
    result = _invoke("fixture", "show", "bench")

    assert result.exit_code == 0
    assert not any(line.startswith("# ") for line in result.output.splitlines())


def test_show_unknown_fixture_exits_1(project: Path) -> None:
    result = _invoke("fixture", "show", "nope")

    assert result.exit_code == 1
    assert "Fixture not found: nope" in result.output
