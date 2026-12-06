"""``testerkit profile list`` and ``profile show``."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from testerkit.api.config_lists import profile_detail
from testerkit.cli import main
from testerkit.store import authoring_dump

_SEQUENCE = """\
limits:
  v_rail: {low: 3.2, high: 3.4, unit: V}
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
  - name: idle
    test: tests/test_rail.py::test_idle
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "sequences").mkdir()
    (tmp_path / "sequences" / "buck.yaml").write_text(_SEQUENCE)
    (tmp_path / "profiles").mkdir()
    (tmp_path / "profiles" / "prod.yaml").write_text(
        "test_phase: production\nsequence: buck\nsteps:\n  rail:\n"
        "    limits:\n      v_rail: {low: 3.25, high: 3.35, unit: V}\n  idle: {skip: true}\n"
    )
    (tmp_path / "profiles" / "dev.yaml").write_text("description: loose\n")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_list_names_phase_and_sequence(project: Path) -> None:
    out = CliRunner().invoke(main, ["profile", "list"]).output
    assert "prod  phase=production  sequence=buck  steps=2" in out
    assert "dev  phase=-  sequence=-  steps=0" in out


def test_list_filters_by_phase_and_sequence(project: Path) -> None:
    runner = CliRunner()
    assert runner.invoke(main, ["profile", "list", "--test-phase", "production"]).output.startswith(
        "prod "
    )
    only = runner.invoke(main, ["profile", "list", "--sequence", "buck"]).output
    assert "prod" in only
    assert "dev" not in only


def _config(name: str):
    detail = profile_detail(name)
    assert detail is not None
    return detail.config


def test_show_prints_the_profile_as_written(project: Path) -> None:
    result = CliRunner().invoke(main, ["profile", "show", "prod"])

    assert result.exit_code == 0
    assert result.output == "profile: prod\n" + authoring_dump(_config("prod"))
    assert "[sequence default]" not in result.output
    assert "keys:" not in result.output


def test_show_a_profile_with_no_sequence_also_lists_its_keys(project: Path) -> None:
    (project / "profiles" / "loose.yaml").write_text(
        "steps:\n  rail:\n    limits:\n      v_rail: {low: 3.25, high: 3.35, unit: V}\n"
    )

    out = CliRunner().invoke(main, ["profile", "show", "loose"]).output

    assert out.startswith("profile: loose\n" + authoring_dump(_config("loose")))
    assert "keys:" in out


def test_show_json_is_the_resolved_detail(project: Path) -> None:
    result = CliRunner().invoke(main, ["profile", "show", "prod", "--json"])

    assert result.exit_code == 0
    body = json.loads(result.output)
    assert body["id"] == "prod"
    assert body["steps"]


def test_show_unknown_exits_1(project: Path) -> None:
    result = CliRunner().invoke(main, ["profile", "show", "nope"])
    assert result.exit_code == 1
