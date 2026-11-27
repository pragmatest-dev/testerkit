"""Sequence file kind in the store: loaders, kind detection, schema export, validate."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from testerkit.cli.validate import validate
from testerkit.config_errors import ConfigError
from testerkit.models.test_config import GeneratorCall, ParamRef
from testerkit.schema_export import GLOB_MAP, SCHEMA_MAP
from testerkit.store import (
    FILE_LOADERS,
    detect_file_type,
    get_sequence,
    list_sequences,
    load_sequence,
)

GOOD = """\
params: {vin: 5.0, vmin: 0.0, temps: [25, 85]}
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    params: {vin: {param: vin}}
    sweeps:
      - load: {linear: {start: {param: vmin}, stop: 1, count: 3}}
      - temp: {param: temps}
    limits: {v_rail: {characteristic: rail_3v3}}
"""


@pytest.fixture
def project(tmp_path: Path) -> Path:
    (tmp_path / "sequences").mkdir()
    (tmp_path / "sequences" / "buck.yaml").write_text(GOOD)
    return tmp_path


def test_load_sequence_takes_id_from_file_name_and_keeps_generators(project: Path):
    seq = load_sequence(project / "sequences" / "buck.yaml")
    assert seq.id == "buck"
    sweeps = seq.steps[0].sweeps
    assert isinstance(sweeps[0].root["load"], GeneratorCall)
    assert sweeps[1].root["temp"] == ParamRef(param="temps")


def test_a_generator_without_param_arguments_expands_when_the_file_is_read(tmp_path: Path):
    (tmp_path / "sequences").mkdir()
    (tmp_path / "sequences" / "buck.yaml").write_text(
        "steps:\n  - name: rail\n    test: t.py::t\n"
        "    sweeps:\n      - load: {linear: {start: 0, stop: 1, count: 3}}\n"
    )
    seq = load_sequence(tmp_path / "sequences" / "buck.yaml")
    assert seq.steps[0].sweeps[0].root["load"] == [0.0, 0.5, 1.0]


def test_a_held_generator_checks_its_name_and_argument_names(tmp_path: Path):
    (tmp_path / "sequences").mkdir()
    path = tmp_path / "sequences" / "buck.yaml"
    path.write_text(
        "steps:\n  - name: rail\n    test: t.py::t\n"
        "    sweeps:\n      - load: {linear: {start: {param: a}, stop: 1, num: 3}}\n"
    )
    with pytest.raises(ConfigError, match="linear has no argument 'num'"):
        load_sequence(path)


def test_id_key_is_an_error(project: Path):
    path = project / "sequences" / "bad.yaml"
    path.write_text("id: bad\nsteps: []\n")
    with pytest.raises(ConfigError, match="no id key"):
        load_sequence(path)


def test_get_and_list(project: Path):
    assert get_sequence("buck", project_root=project) is not None
    assert get_sequence("nope", project_root=project) is None
    assert [s.id for s in list_sequences(project_root=project)] == ["buck"]


def test_list_with_a_broken_file_raises(project: Path):
    (project / "sequences" / "broken.yaml").write_text("steps: [{name: a}]\n")
    with pytest.raises(ConfigError):
        list_sequences(project_root=project)


def test_detect_file_type_and_registries(project: Path):
    assert detect_file_type(project / "sequences" / "buck.yaml", project_root=project) == "sequence"
    assert "sequence" in FILE_LOADERS
    assert "sequence" in SCHEMA_MAP
    assert GLOB_MAP["sequence"] == ["sequences/**/*.yaml"]


def test_validate_reports_model_errors_with_file_and_field(project: Path, monkeypatch):
    bad = project / "sequences" / "bad.yaml"
    bad.write_text("steps:\n  - name: a\n    test: t.py::t\n    gate: {}\n")
    monkeypatch.chdir(project)
    result = CliRunner().invoke(validate, ["sequences/"])
    assert result.exit_code == 1
    assert "sequences/buck.yaml OK" in result.output
    assert "sequences/bad.yaml FAIL" in result.output
    assert "gate" in result.output
    assert "use a `prompt:` step" in result.output


def test_validate_without_paths_scans_sequences(project: Path, monkeypatch):
    monkeypatch.chdir(project)
    result = CliRunner().invoke(validate, [])
    assert "sequences/buck.yaml OK" in result.output
