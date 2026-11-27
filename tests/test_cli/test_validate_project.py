"""``testerkit validate`` on a project checks the project, not only each file (Y64, Y143)."""

from __future__ import annotations

from pathlib import Path

import click
from click.testing import CliRunner

import testerkit
from testerkit.cli.validate import validate

_SHIPPED = Path(testerkit.__file__).parent / "instruments" / "generic_dmm.yaml"


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def _validate(root: Path, monkeypatch) -> tuple[int, str]:
    monkeypatch.chdir(root)
    result = CliRunner().invoke(validate, [])
    return result.exit_code, result.output


def test_two_station_files_with_one_id_fail(tmp_path, monkeypatch):
    first = _write(tmp_path, "stations/bench.yaml", "name: bench\n")
    second = _write(tmp_path, "stations/lab/bench.yaml", "name: bench\n")

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1
    assert "stations/bench.yaml FAIL" in output
    assert "stations/lab/bench.yaml FAIL" in output
    assert "also defined in" in output
    assert "Fix:" in output
    assert first.name in output and second.parent.name in output


def test_project_catalog_file_shadowing_a_shipped_definition_fails(tmp_path, monkeypatch):
    _write(tmp_path, "instruments/generic_dmm.yaml", _SHIPPED.read_text())

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1
    assert "instruments/generic_dmm.yaml FAIL" in output
    assert "also defined in" in output


def test_unselected_bad_profile_fails_and_names_the_profile_file(tmp_path, monkeypatch):
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "profiles/ok.yaml", "description: fine\n")
    _write(tmp_path, "profiles/child.yaml", "extends: nope\n")

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1
    assert "testerkit.yaml FAIL" in output
    assert "profiles/child.yaml" in output
    assert "extends unknown profile 'nope'" in output


def test_unique_ids_still_pass(tmp_path, monkeypatch):
    _write(tmp_path, "stations/bench.yaml", "name: bench\n")
    _write(tmp_path, "stations/lab/other.yaml", "name: other\n")

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 0
    assert "2 passed, 0 failed" in output


def test_validate_reports_each_file_under_its_folders_kind(tmp_path, monkeypatch):
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "profiles/dev.yaml", "description: dev\n")
    _write(tmp_path, "parts/widget.yaml", "name: Widget\ncharacteristics: {}\n")

    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(validate, [str(tmp_path / "profiles"), str(tmp_path / "parts")])

    assert result.exit_code == 0, result.output
    assert "2 passed" in result.output


def test_station_shaped_file_in_parts_fails_as_a_part(tmp_path, monkeypatch):
    _write(tmp_path, "parts/bench.yaml", "name: bench\ninstruments: {}\n")

    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(validate, [str(tmp_path / "parts")])

    assert result.exit_code == 1
    assert "instruments" in result.output


def test_validate_type_choices_use_the_kind_names():
    param = next(p for p in validate.params if p.name == "file_type")
    assert isinstance(param.type, click.Choice)
    assert list(param.type.choices) == [
        "instrument",
        "part",
        "station",
        "fixture",
        "asset",
        "profile",
        "project",
        "sequence",
    ]


def test_profile_file_with_unknown_parent_fails(tmp_path, monkeypatch):
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "profiles/dev.yaml", "extends: nope\n")

    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(validate, [str(tmp_path / "profiles" / "dev.yaml")])

    assert result.exit_code == 1
    assert "nope" in result.output
