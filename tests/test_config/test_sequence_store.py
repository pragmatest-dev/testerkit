"""Sequence file kind in the store: loaders, kind detection, schema export, validate."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner
from pydantic import ValidationError

from testerkit.cli.validate import validate
from testerkit.config_errors import ConfigError
from testerkit.models.config_problem import config_error_from_validation
from testerkit.models.project import ProfileConfig
from testerkit.models.sequence import PromptStep, SequenceConfig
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
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_rail.py").write_text(
        "def test_rail(vin=5.0, load=0.0, temp=25):\n    pass\n"
    )
    return tmp_path


def test_load_sequence_takes_id_from_file_name_and_keeps_generators(project: Path):
    seq = load_sequence(project / "sequences" / "buck.yaml")
    assert seq.id == "buck"
    sweeps = seq.main[0].sweeps
    assert isinstance(sweeps[0].root["load"], GeneratorCall)
    assert sweeps[1].root["temp"] == ParamRef(param="temps")


def test_a_generator_in_sweeps_is_held_as_written_when_the_file_is_read(tmp_path: Path):
    (tmp_path / "sequences").mkdir()
    (tmp_path / "sequences" / "buck.yaml").write_text(
        "steps:\n  - name: rail\n    test: t.py::t\n"
        "    sweeps:\n      - load: {linear: {start: 0, stop: 1, count: 3}}\n"
    )
    seq = load_sequence(tmp_path / "sequences" / "buck.yaml")
    held = seq.main[0].sweeps[0].root["load"]
    assert isinstance(held, GeneratorCall)
    assert (held.name, held.args) == ("linear", {"start": 0, "stop": 1, "count": 3})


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


def test_a_top_level_list_is_a_config_error(project: Path):
    path = project / "sequences" / "listy.yaml"
    path.write_text("- name: rail\n  test: tests/test_rail.py::test_rail\n")
    with pytest.raises(ConfigError, match="top level is a list") as caught:
        load_sequence(path)
    assert caught.value.file == path
    assert caught.value.fix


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
    assert "sequences/buck.yaml passed" in result.output
    assert "sequences/bad.yaml failed" in result.output
    assert "gate" in result.output
    assert "use a `prompt:` step" in result.output


def test_validate_without_paths_scans_sequences(project: Path, monkeypatch):
    monkeypatch.chdir(project)
    result = CliRunner().invoke(validate, [])
    assert "sequences/buck.yaml passed" in result.output


def test_a_range_string_sweep_gives_the_removal_text(tmp_path: Path):
    (tmp_path / "sequences").mkdir()
    path = tmp_path / "sequences" / "buck.yaml"
    path.write_text(
        'steps:\n  - name: rail\n    test: t.py::t\n    sweeps:\n      - vin: "0:1:0.5"\n'
    )
    with pytest.raises(ConfigError, match="range strings were removed") as caught:
        load_sequence(path)
    assert "{linear: {start, stop, step}}" in str(caught.value)


def test_a_plain_string_in_a_sweep_does_not_claim_a_range(tmp_path: Path):
    (tmp_path / "sequences").mkdir()
    path = tmp_path / "sequences" / "buck.yaml"
    path.write_text("steps:\n  - name: rail\n    test: t.py::t\n    sweeps:\n      - mode: fast\n")
    with pytest.raises(ConfigError) as caught:
        load_sequence(path)
    assert "range strings" not in str(caught.value)


def _validate(project: Path, monkeypatch, *args: str) -> str:
    monkeypatch.chdir(project)
    return CliRunner().invoke(validate, list(args)).output


def test_validate_reports_a_test_that_does_not_resolve(project: Path, monkeypatch):
    (project / "sequences" / "bad.yaml").write_text(
        "steps:\n  - name: a\n    test: tests/test_rail.py::test_missing\n"
    )
    out = _validate(project, monkeypatch, "sequences/bad.yaml")
    assert ".yaml failed\n" in out
    assert "which does not resolve" in out
    assert "steps.a.test" in out


def test_validate_refuses_a_step_that_names_a_class(project: Path, monkeypatch):
    (project / "tests" / "test_cls.py").write_text(
        "class TestGroup:\n    def test_bad(self):\n        pass\n"
    )
    (project / "sequences" / "bad.yaml").write_text(
        "steps:\n  - name: group\n    test: tests/test_cls.py::TestGroup\n"
    )
    out = _validate(project, monkeypatch, "sequences/bad.yaml")
    assert ".yaml failed\n" in out
    assert "steps.group.test" in out
    assert "is a class, not a test" in out
    assert "tests/test_cls.py::TestGroup::test_bad" in out


def test_validate_reports_requires_naming_no_step(project: Path, monkeypatch):
    (project / "sequences" / "bad.yaml").write_text(
        "steps:\n  - name: a\n    test: tests/test_rail.py::test_rail\n    requires: [ghost]\n"
    )
    out = _validate(project, monkeypatch, "sequences/bad.yaml")
    assert ".yaml failed\n" in out
    assert "requires 'ghost', which is not a step" in out


def test_validate_reports_a_param_the_test_has_no_argument_for(project: Path, monkeypatch):
    (project / "sequences" / "bad.yaml").write_text(
        "steps:\n  - name: a\n    test: tests/test_rail.py::test_rail\n    params: {gain: 2}\n"
    )
    out = _validate(project, monkeypatch, "sequences/bad.yaml")
    assert ".yaml failed\n" in out
    assert "has no argument `gain`" in out


def test_validate_reports_a_roles_target_the_station_lacks(project: Path, monkeypatch):
    (project / "testerkit.yaml").write_text("name: demo\ndefault_station: bench\n")
    (project / "stations").mkdir()
    (project / "stations" / "bench.yaml").write_text(
        "name: Bench\ninstruments:\n  dmm:\n    type: dmm\n    mock: true\n"
    )
    (project / "sequences" / "bad.yaml").write_text(
        "steps:\n  - name: a\n    test: tests/test_rail.py::test_rail\n"
        "    roles: {dmm: dmm_other}\n"
    )
    out = _validate(project, monkeypatch, "sequences/bad.yaml")
    assert ".yaml failed\n" in out
    assert "`dmm_other` is not a role of the station" in out


def test_validate_reports_an_unknown_default_sequence(project: Path, monkeypatch):
    (project / "testerkit.yaml").write_text("name: demo\ndefault_sequence: nope\n")
    out = _validate(project, monkeypatch)
    assert "testerkit.yaml failed" in out
    assert "default_sequence" in out
    assert "buck" in out


def test_validate_previews_the_sweeps_a_test_carries_in_code(project: Path, monkeypatch):
    (project / "tests" / "test_rail.py").write_text(
        "import pytest\n\n"
        '@pytest.mark.testerkit_sweeps([{"vin": [3.3, 5.0, 5.5]}])\n'
        "def test_rail(vin, load=0.0, temp=25):\n    pass\n"
    )
    (project / "sequences" / "code.yaml").write_text(
        "steps:\n  - name: rail\n    test: tests/test_rail.py::test_rail\n"
    )
    out = _validate(project, monkeypatch, "sequences/code.yaml")
    assert "sequences/code.yaml passed" in out
    assert "rail: vin(3) = [3.3, 5.0, 5.5]" in out
    assert "rail: 3 vectors = vin(3)" in out


def test_the_design_prompt_example_with_a_lux_unit_loads(tmp_path: Path):
    (tmp_path / "sequences").mkdir()
    (tmp_path / "sequences" / "lit.yaml").write_text(
        "steps:\n"
        '  - {name: lid, prompt: "Close the lid"}\n'
        "  - name: lux\n"
        '    prompt: {message: "Read lux", prompt_type: number, unit: lx, '
        "limit: {low: 90, high: 110}}\n"
        "    auto_answer: 100\n"
    )
    seq = load_sequence(tmp_path / "sequences" / "lit.yaml")
    lux = seq.main[1]
    assert isinstance(lux, PromptStep)
    assert lux.prompt.unit == "lx"
    assert lux.prompt.limit is not None
    assert lux.prompt.limit.unit == "lx"


@pytest.mark.parametrize(
    ("model", "content", "field", "nearest", "takes"),
    [
        (SequenceConfig, {"retry": {"max_retrys": 2}}, "retry.max_retrys", "max_retries", "retry"),
        (SequenceConfig, {"limits": {"v": {"lo": 1}}}, "limits.v.lo", "low", "limits.v"),
        (
            SequenceConfig,
            {"prompts": {"p": {"message": "go", "timeot_seconds": 1}}},
            "prompts.p.timeot_seconds",
            "timeout_seconds",
            "prompts.p",
        ),
        (SequenceConfig, {"discription": "x"}, "discription", "description", None),
        (ProfileConfig, {"discription": "x"}, "discription", "description", None),
        (
            ProfileConfig,
            {"steps": {"a": {"retry": {"max_retrys": 2}}}},
            "steps.a.retry.max_retrys",
            "max_retries",
            "steps.a.retry",
        ),
        (ProfileConfig, {"steps": {"a": {"parms": {}}}}, "steps.a.parms", "params", "steps.a"),
    ],
)
def test_an_unknown_key_outside_a_step_names_the_nearest_key(
    model, content: dict, field: str, nearest: str, takes: str | None
):
    base = {"id": "s", "steps": []} if model is SequenceConfig else {}
    with pytest.raises(ValidationError) as refused:
        model.model_validate({**base, **content})
    error = config_error_from_validation(refused.value, None)
    owner = (
        f"`{takes}:`"
        if takes
        else {SequenceConfig: "a sequence", ProfileConfig: "a profile"}[model]
    )
    assert error.field == field
    assert f"did you mean '{nearest}'?" in (error.fix or "")
    assert f"{owner} takes: " in (error.fix or "")
