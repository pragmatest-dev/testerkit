"""``testerkit profile list`` and ``profile show``."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from testerkit.cli import main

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


def test_show_names_each_limits_layer_and_the_skip(project: Path) -> None:
    out = CliRunner().invoke(main, ["profile", "show", "prod"]).output
    assert "limit v_rail: 3.25 to 3.35 V  [profile]" in out
    assert "limit v_rail: 3.2 to 3.4 V  [sequence default]" in out
    assert "[skipped]" in out
    assert "rail  -> rail" in out


def test_show_unknown_exits_1(project: Path) -> None:
    result = CliRunner().invoke(main, ["profile", "show", "nope"])
    assert result.exit_code == 1
