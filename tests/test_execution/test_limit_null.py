"""``name: null`` under ``limits:`` records the value and does not judge it (Y124)."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from testerkit.cli.validate import validate
from testerkit.config_errors import ConfigError
from testerkit.execution.profile_steps import override_step
from testerkit.execution.sequence import CodeLayers, effective_step
from testerkit.models.project import ProfileStep
from testerkit.models.sequence import SequenceConfig, SequenceStep
from testerkit.models.test_config import MeasurementLimitConfig
from tests.test_execution.test_limit_states import _run
from tests.test_execution.test_sequence_run import write_project

pytest_plugins = ["pytester"]


def _sequence(step: dict[str, object] | None = None, **top: object) -> SequenceConfig:
    entry = {"name": "a", "test": "tests/test_a.py::test_a", **(step or {})}
    return SequenceConfig.model_validate({"id": "s", "steps": [entry], **top})


def _first(sequence: SequenceConfig) -> SequenceStep:
    step = sequence.main[0]
    assert isinstance(step, SequenceStep)
    return step


@pytest.mark.parametrize(
    "sequence",
    [
        _sequence(step={"limits": {"v": None}}),
        _sequence(limits={"v": None}),
        _sequence(limits={"v": None}, step={"limits": {"v": None}}),
    ],
    ids=["step", "top", "both"],
)
def test_null_with_nothing_below_is_a_removal(sequence: SequenceConfig) -> None:
    effective = effective_step(sequence, _first(sequence))
    assert effective.removed_limits == ["v"]
    assert effective.entry.limits == {}


def test_a_code_null_is_a_removal_in_a_sequence() -> None:
    sequence = _sequence()
    code = CodeLayers(limits={"v": None})
    effective = effective_step(sequence, _first(sequence), code)
    assert effective.removed_limits == ["v"]
    assert effective.entry.limits == {}


def test_a_later_layer_limit_wins_over_a_code_null() -> None:
    sequence = _sequence(limits={"v": {"high": 3}})
    effective = effective_step(sequence, _first(sequence), CodeLayers(limits={"v": None}))
    assert effective.removed_limits == []
    assert effective.entry.limits["v"] == MeasurementLimitConfig(high=3)


def test_a_profile_null_removes_a_limit_only_the_step_sets() -> None:
    sequence = _sequence(step={"limits": {"v": {"high": 3}}})
    step = override_step(_first(sequence), ProfileStep.model_validate({"limits": {"v": None}}))
    assert isinstance(step, SequenceStep)
    assert effective_step(sequence, step).removed_limits == ["v"]


@pytest.mark.parametrize("field", ["params", "prompts"])
def test_null_that_removes_nothing_stays_an_error_elsewhere(field: str) -> None:
    sequence = _sequence(step={field: {"v": None}})
    with pytest.raises(ConfigError, match="removes an entry but the base has no 'v'"):
        effective_step(sequence, _first(sequence))


def test_validate_accepts_a_code_null(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text(
        "import pytest\n\n@pytest.mark.testerkit_limits(v=None)\ndef test_a(verify): ...\n"
    )
    (tmp_path / "sequences").mkdir()
    (tmp_path / "sequences" / "s.yaml").write_text(
        "steps:\n  - {name: a, test: 'tests/test_a.py::test_a'}\n"
    )
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(validate, [])
    assert result.exit_code == 0, result.output


_PART = """\
name: Widget
revision: A
part_number: PN-NULL
characteristics:
  v_part:
    function: dc_voltage
    direction: output
    unit: V
    pin: TP1
    bands:
      - nominal: 3.3
pins:
  TP1: {designator: TP1, net: VOUT}
"""


def test_a_run_records_null_names_without_judging(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        "limits:\n  v_top: null\nsteps:\n  - name: nl\n"
        "    test: tests/test_rail.py::test_rail\n"
        "    limits:\n      v_null: null\n      v_part: null\n"
        "  - name: code\n    test: tests/test_rail.py::test_code\n",
        sequence_id="nl",
        test_src=(
            "import pytest\n\n"
            "def test_rail(verify):\n"
            '    verify("v_null", 3.3)\n'
            '    verify("v_top", 3.3)\n'
            '    verify("v_part", 9.0)\n'
            '    verify("v_nul", 3.3)\n\n'
            "@pytest.mark.testerkit_limits(v_code=None)\n"
            "def test_code(verify):\n"
            '    verify("v_code", 3.3)\n'
        ),
    )
    (pytester.path / "parts").mkdir()
    (pytester.path / "parts" / "widget.yaml").write_text(_PART)
    (pytester.path / "testerkit.yaml").write_text(
        "name: demo\nphases:\n  development:\n    verify_limit_configured: false\n"
    )
    result, run, steps = _run(pytester, "--sequence=nl", "--uut-part-number=PN-NULL", want=2)
    assert [s.outcome for s in steps] == ["done", "done"], result.stdout.str()
    assert run.outcome == "done"
    out = result.stdout.str()
    assert "Did you mean 'v_null', which is null under limits:?" in out
    assert out.count("has no limit, so it was recorded without judging") == 1  # v_nul only
