"""A field of a limit that would have no effect is refused when the file is loaded."""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit.cli.validate import validate_project
from testerkit.models.sequence import SequenceConfig
from testerkit.models.test_config import MeasurementLimitConfig

_F = "limits.f"


@pytest.mark.parametrize(
    ("entry", "field"),
    [
        ({"callable": _F, "high": 5}, "high"),
        ({"callable": _F, "low": 0}, "low"),
        ({"callable": _F, "nominal": 3}, "nominal"),
        ({"callable": _F, "tolerance_pct": 1}, "tolerance_pct"),
        ({"callable": _F, "characteristic": "rail"}, "characteristic"),
        ({"callable": _F, "comparator": "LE"}, "comparator"),
        ({"nominal": 3, "low": 1, "high": 2, "comparator": "EQ"}, "low"),
        ({"nominal": 3, "high": 2, "comparator": "NE"}, "high"),
        ({"nominal": 3, "tolerance_pct": 1, "comparator": "EQ"}, "tolerance_pct"),
        ({"nominal": 3, "guardband_abs": 1, "comparator": "EQ"}, "guardband_abs"),
        ({"low": 0, "bands": [{"when": {"t": 1}, "callable": _F, "high": 5}]}, "bands\\[0\\].high"),
        (
            {"bands": [{"when": {"t": 1}, "callable": _F, "characteristic": "rail"}]},
            "bands\\[0\\].characteristic",
        ),
    ],
)
def test_it_is_refused_and_named(entry: dict, field: str) -> None:
    with pytest.raises(ValueError, match=field):
        MeasurementLimitConfig.model_validate(entry)


@pytest.mark.parametrize(
    "entry",
    [
        {"callable": _F, "guardband_pct": 1},
        {"nominal": 3.3, "low": 3, "high": 4},
        {"characteristic": "rail", "comparator": "EQ"},
        {"comparator": "LE", "high": 5, "bands": [{"when": {"t": 1}, "callable": _F}]},
    ],
)
def test_a_field_with_an_effect_loads(entry: dict) -> None:
    SequenceConfig.model_validate({"id": "s", "steps": [], "limits": {"v": entry}})


def test_validate_reports_it(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text("def test_a(verify): ...\n")
    (tmp_path / "sequences").mkdir()
    (tmp_path / "sequences" / "s.yaml").write_text(
        "steps:\n  - name: a\n    test: tests/test_a.py::test_a\n"
        "    limits: {v: {callable: limits.f, high: 5}}\n"
    )
    report = validate_project(tmp_path)
    errors = "\n".join(error for result in report.files for error in result.errors)
    assert "high" in errors and "callable" in errors
