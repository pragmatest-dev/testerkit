"""A limit value that can never be right is refused when the limit is loaded (Y262)."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from testerkit.cli.validate import validate
from testerkit.config_errors import ConfigError
from testerkit.execution.sidecar import resolve_limit_config
from testerkit.models.test_config import MeasurementLimitConfig
from testerkit.store import load_profile, load_sequence, load_strict
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import INI

pytest_plugins = ["pytester"]

_TOO_HIGH = "`low` (2.0) is above `high` (1.0)"


@pytest.mark.parametrize(
    ("limit", "field", "problem"),
    [
        ({"low": 2, "high": 1}, "low", _TOO_HIGH),
        (
            {"nominal": 3.3, "tolerance_pct": -1},
            "tolerance_pct",
            "`tolerance_pct` is -1.0; a tolerance cannot be negative",
        ),
        (
            {"nominal": 3.3, "tolerance_abs": -0.1},
            "tolerance_abs",
            "`tolerance_abs` is -0.1; a tolerance cannot be negative",
        ),
        (
            {"nominal": 3.3, "tolerance_pct": 1, "tolerance_abs": 0.001},
            "tolerance_abs",
            "`tolerance_pct` and `tolerance_abs` are both set",
        ),
        (
            {"low": 1, "high": 2, "guardband_pct": -100},
            "guardband_pct",
            "`guardband_pct` is -100.0; a margin below 0 widens the limit",
        ),
        (
            {"low": 1, "high": 2, "guardband_pct": 150},
            "guardband_pct",
            "`guardband_pct` is 150.0; above 100 the low limit passes the high limit",
        ),
        (
            {"nominal": 3.3, "tolerance_pct": 5, "guardband_pct": 101},
            "guardband_pct",
            "above 100",
        ),
        ({"characteristic": "vout", "guardband_pct": 150}, "guardband_pct", "above 100"),
        ({"bands": [{"when": {"vin": 5}, "low": 2, "high": 1}]}, "low", _TOO_HIGH),
        (
            {"low": 0, "high": 1, "bands": [{"when": {"vin": 5}, "tolerance_abs": -1}]},
            "tolerance_abs",
            "cannot be negative",
        ),
    ],
)
def test_a_value_that_can_never_be_right_is_refused(limit: dict, field: str, problem: str) -> None:
    with pytest.raises(ValueError) as exc:
        MeasurementLimitConfig.model_validate(limit)
    assert problem in str(exc.value)
    assert f"{field}: " in str(exc.value)


@pytest.mark.parametrize(
    "limit",
    [
        {"low": 1, "high": 1},
        {"low": 1, "high": 1, "guardband_pct": 150},
        {"low": 1, "high": 2, "guardband_pct": 100},
        {"high": 2, "comparator": "LE", "guardband_pct": 150},
        {"nominal": 1, "tolerance_pct": 0},
    ],
)
def test_values_that_can_be_meant_load(limit: dict) -> None:
    MeasurementLimitConfig.model_validate(limit)


def test_a_percentage_around_a_negative_nominal_keeps_low_below_high() -> None:
    cfg = MeasurementLimitConfig(nominal=-5, tolerance_pct=10)
    limit = resolve_limit_config(cfg, spec_ctx=None, params={})
    assert limit is not None
    assert (limit.low, limit.high) == (-5.5, -4.5)


@pytest.mark.parametrize(
    ("loader", "text", "field"),
    [
        (
            load_sequence,
            "limits:\n  v: {low: 2, high: 1}\nsteps:\n  - {name: a, test: 't.py::t'}\n",
            "limits.v.low",
        ),
        (
            load_profile,
            "test_phase: development\nsteps:\n  a:\n    limits:\n      v: {low: 2, high: 1}\n",
            "steps.a.limits.v.low",
        ),
    ],
    ids=["sequence", "profile"],
)
def test_a_file_names_itself_the_measurement_and_the_field(
    tmp_path: Path, loader, text: str, field: str
) -> None:
    path = tmp_path / "s.yaml"
    path.write_text(text)
    with pytest.raises(ConfigError) as exc:
        load_strict(loader, path)
    assert (exc.value.file, exc.value.field) == (path, field)
    assert exc.value.problem == _TOO_HIGH


def _validate(root: Path, monkeypatch: pytest.MonkeyPatch, sequence: str, test: str) -> str:
    (root / "tests").mkdir()
    (root / "tests" / "test_a.py").write_text(test)
    (root / "sequences").mkdir()
    (root / "sequences" / "s.yaml").write_text(sequence)
    monkeypatch.chdir(root)
    result = CliRunner().invoke(validate, [])
    assert result.exit_code == 1, result.output
    return result.output


def test_validate_reports_a_bad_marker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    output = _validate(
        tmp_path,
        monkeypatch,
        "steps:\n  - {name: a, test: 'tests/test_a.py::test_a'}\n",
        "import pytest\n\n@pytest.mark.testerkit_limits(v={'low': 2, 'high': 1})\n"
        "def test_a(verify): ...\n",
    )
    assert f"tests/test_a.py::test_a: limits.v.low: {_TOO_HIGH}" in output


def test_validate_reports_a_bad_value_read_from_a_param(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = _validate(
        tmp_path,
        monkeypatch,
        "params: {top: 1}\nsteps:\n  - name: a\n    test: tests/test_a.py::test_a\n"
        "    limits:\n      v: {low: 2, high: {param: top}}\n",
        "def test_a(verify): ...\n",
    )
    assert f"steps.a.limits.v.low: {_TOO_HIGH}" in output


def test_a_bad_marker_stops_a_plain_run_before_any_test(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI)
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    pytester.makepyfile(
        test_a=(
            "import pytest\n\n"
            "@pytest.mark.testerkit_limits("
            "v={'nominal': 3.3, 'tolerance_pct': 1, 'tolerance_abs': 0.001})\n"
            "def test_two_tolerances(verify):\n    verify('v', 3.32)\n"
        )
    )
    result = run_pytest(pytester)
    out = "\n".join(result.outlines + result.errlines)
    assert result.ret == pytest.ExitCode.USAGE_ERROR, out
    assert "test_a.py::test_two_tolerances: limits.v.tolerance_abs: " in out
    assert "`tolerance_pct` and `tolerance_abs` are both set" in out
