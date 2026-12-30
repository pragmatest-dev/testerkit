"""Every row under ``bands:`` is a complete limit; only ``unit`` holds for the whole one (Y347)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from testerkit.cli.validate import validate_project
from testerkit.execution.sidecar import resolve_limit_config
from testerkit.models.part import PartDefinition
from testerkit.models.test_config import Limit, MeasurementLimitConfig
from testerkit.parts.context import PartContext
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import INI

pytest_plugins = ["pytester"]


def _characteristic(band: dict[str, Any], **more: Any) -> dict[str, Any]:
    base = {"function": "dc_voltage", "direction": "output", "unit": "V", "pin": "VOUT"}
    return base | {"bands": [band]} | more


_PART = {
    "id": "demo",
    "name": "demo",
    "characteristics": {
        "rail": _characteristic({"nominal": 3.3, "low": 3.2, "high": 3.4}),
        "ripple": _characteristic({"high": 0.05}),
    },
    "pins": {"VOUT": {"designator": "J1"}},
}


def _config(above: dict[str, Any], band: dict[str, Any]) -> MeasurementLimitConfig:
    return MeasurementLimitConfig.model_validate(above | {"bands": [{"when": {"t": 85}} | band]})


def _limit(
    above: dict[str, Any], band: dict[str, Any], t: int = 85, char: str | None = None
) -> Limit:
    limit = resolve_limit_config(
        _config(above, band),
        spec_ctx=PartContext(PartDefinition.model_validate(_PART)),
        params={"t": t},
        test_char=char,
    )
    assert limit is not None
    return limit


_RAIL = {"unit": "V", "low": 3.2, "high": 3.4}


@pytest.mark.parametrize(("t", "ends"), [(85, (None, 3.5)), (25, (3.2, 3.4))])
def test_a_row_without_a_low_has_no_low(t: int, ends: tuple) -> None:
    limit = _limit(_RAIL, {"high": 3.5}, t)
    assert (limit.low, limit.high, limit.unit) == (*ends, "V")


def test_a_written_null_is_the_same_as_leaving_it_out() -> None:
    assert _limit(_RAIL, {"low": None, "high": 3.5}) == _limit(_RAIL, {"high": 3.5})


@pytest.mark.parametrize(
    ("above", "band", "ends"),
    [
        ({"low": 3.2, "high": 3.4}, {"low": 3.1}, (3.1, None)),
        ({"nominal": 3.3, "tolerance_pct": 1}, {"high": 3.5}, (None, 3.5)),
        ({"low": 3, "high": 4, "guardband_abs": 0.1}, {"high": 3.5}, (None, 3.5)),
        ({"low": 3, "high": 4, "guardband_pct": 20}, {"low": 3, "high": 4}, (3, 4)),
        ({"low": 3, "high": 4, "comparator": "GTLT"}, {"high": 3.5}, (None, 3.5)),
        ({"characteristic": "rail"}, {"high": 3.5}, (None, 3.5)),
        ({"characteristic": "rail", "guardband_abs": 0.01}, {"low": 3.0}, (3.0, None)),
    ],
)
def test_a_row_takes_nothing_from_beside_bands(above: dict, band: dict, ends: tuple) -> None:
    limit = _limit(above, band)
    assert (limit.low, limit.high) == ends
    assert (limit.characteristic, limit.spec_ref, limit.comparator.value) == (None, None, "GELE")


def test_a_row_takes_no_specification_reference_and_no_comparator() -> None:
    limit = _limit({"low": 1, "high": 2, "spec_ref": "4.2", "comparator": "GTLT"}, {"high": 3})
    assert (limit.spec_ref, limit.comparator.value) == (None, "GELE")


@pytest.mark.parametrize(
    "above",
    [
        {"low": 3, "high": 4},
        {"nominal": 3.3, "tolerance_pct": 1},
        {"nominal": 3.3, "tolerance_abs": 0.1},
        {"characteristic": "rail"},
        {"callable": "limits.nope"},
        {"low": 3, "guardband_pct": 5},
    ],
)
@pytest.mark.parametrize(
    "row", [{}, {"guardband_pct": 5}, {"comparator": "LE"}, {"spec_ref": "1"}, {"unit": "V"}]
)
def test_a_row_that_states_nothing_to_judge_by_is_refused(above: dict, row: dict) -> None:
    with pytest.raises(ValueError, match="takes nothing from the fields beside `bands`"):
        _config(above, row)


@pytest.mark.parametrize(
    ("above", "row"),
    [
        ({"nominal": 3.3, "tolerance_pct": 1}, {"nominal": 5}),
        ({"low": 3, "nominal": 3.3}, {"comparator": "EQ"}),
        ({"low": 3, "high": 4}, {"nominal": 5}),
    ],
)
def test_a_row_that_is_incomplete_says_that_it_takes_nothing(above: dict, row: dict) -> None:
    with pytest.raises(ValueError, match=r"bands\[0\][\s\S]*takes nothing from the fields beside"):
        _config(above, row)


@pytest.mark.parametrize("above", [{"nominal": 3.3, "tolerance_pct": 1}, {"low": 1, "high": 2}])
def test_a_row_with_only_a_tolerance_reads_the_characteristic_of_the_test(above: dict) -> None:
    limit = _limit(above, {"tolerance_pct": 10}, char="rail")
    assert (limit.low, limit.high) == pytest.approx((2.97, 3.63))


def test_a_row_with_only_a_tolerance_and_no_characteristic_is_an_error() -> None:
    with pytest.raises(ValueError, match="no `nominal` and no `characteristic:`"):
        _limit({"nominal": 3.3, "tolerance_pct": 1}, {"tolerance_pct": 5})


@pytest.mark.parametrize("above", [{}, {"unit": "V"}, {"unit": "mV"}])
def test_a_row_with_a_characteristic_is_the_parts_limit(above: dict) -> None:
    limit = _limit(above, {"characteristic": "ripple"})
    assert (limit.low, limit.high, limit.unit) == (None, 0.05, "V")


def test_a_margin_of_the_row_applies_to_the_parts_limit_in_the_unit_beside_bands() -> None:
    limit = _limit({"unit": "mV"}, {"characteristic": "ripple", "guardband_abs": 10})
    assert (limit.low, limit.high, limit.unit) == (None, pytest.approx(0.04), "V")


def test_a_row_without_a_unit_is_in_the_unit_beside_bands() -> None:
    assert _limit(_RAIL, {"high": 3.5}).unit == "V"


def test_the_unit_of_a_row_holds_for_the_numbers_of_the_row_only() -> None:
    above = _RAIL
    band = {"unit": "mV", "high": 3500}
    assert (_limit(above, band).high, _limit(above, band).unit) == (3500, "mV")
    assert (_limit(above, band, 25).high, _limit(above, band, 25).unit) == (3.4, "V")


def test_a_row_in_another_kind_of_unit_is_refused() -> None:
    with pytest.raises(ValueError, match=r"bands\[0\]\.unit"):
        _config(_RAIL, {"unit": "A", "high": 1})


def test_the_fields_beside_bands_apply_only_when_no_row_fits() -> None:
    above = {"low": 1, "high": 2, "guardband_abs": 0.1}
    outside, inside = _limit(above, {"high": 9}, 25), _limit(above, {"high": 9})
    assert (outside.low, outside.high) == pytest.approx((1.1, 1.9))
    assert (inside.low, inside.high) == (None, 9)


def test_without_a_fallback_no_fitting_row_is_an_error() -> None:
    with pytest.raises(ValueError, match="no limit band holds"):
        _limit({"unit": "V"}, {"high": 9}, 25)


@pytest.mark.parametrize(
    "beside",
    [
        {"guardband_pct": 5},
        {"guardband_abs": 0.1},
        {"spec_ref": "4.2"},
        {"comparator": "LE"},
        {"comparator": "EQ"},
        {"comparator": "GELE"},
        {"nominal": 3.3},
        {"low": 1, "comparator": "LE"},
    ],
)
def test_fields_beside_bands_that_cannot_judge_are_refused(beside: dict) -> None:
    with pytest.raises(ValueError, match="hold only for the fallback, not for the rows"):
        _config({"unit": "V"} | beside, {"high": 9})


@pytest.mark.parametrize(
    "beside",
    [{"tolerance_pct": 5}, {"tolerance_abs": 0.1}],
)
def test_a_tolerance_beside_bands_is_a_fallback_as_without_bands(beside: dict) -> None:
    assert _limit(beside, {"high": 9}).high == 9
    with pytest.raises(ValueError, match="no `nominal` and no `characteristic:`"):
        _limit(beside, {"high": 9}, 25)


def test_validate_names_the_file_and_the_limit_of_a_fallback_that_cannot_judge(
    tmp_path: Path,
) -> None:
    _project(tmp_path, "high: 3.5")
    path = tmp_path / "sequences" / "s.yaml"
    path.write_text(path.read_text().replace("low: 3.2, high: 3.4", "guardband_pct: 5"))
    report = validate_project(tmp_path)
    said = "\n".join(line for file in report.files for line in file.errors)
    assert report.failed == 1
    for text in ("s.yaml", "limits.rail", "hold only for the fallback"):
        assert text in said


def bare(context: Any) -> Limit:
    return Limit(high=3000)


def in_volts(context: Any) -> Limit:
    return Limit(low=1, high=3, unit="V")


def in_amperes(context: Any) -> Limit:
    return Limit(high=3, unit="A")


def _calculated(function: str, **more: Any) -> dict[str, Any]:
    return {"callable": f"{__name__}.{function}"} | more


@pytest.mark.parametrize("t", [85, 25])
@pytest.mark.parametrize(("function", "ends"), [("bare", (None, 3000)), ("in_volts", (1000, 3000))])
def test_the_unit_beside_bands_holds_for_a_returned_limit(
    t: int, function: str, ends: tuple
) -> None:
    """In a row (at 85) and in the fallback (at 25)."""
    above, row = {"unit": "mV", "high": 3.4}, _calculated(function)
    if t == 25:
        above, row = _calculated(function, unit="mV"), {"high": 3.5}
    limit = _limit(above, row, t)
    assert (limit.low, limit.high, limit.unit) == (*ends, "mV")


def test_a_margin_beside_a_returned_limit_is_in_the_shared_unit() -> None:
    limit = _limit({"unit": "mV"}, _calculated("in_volts", guardband_abs=10))
    assert (limit.low, limit.high) == pytest.approx((1010, 2990))


def test_a_returned_limit_in_another_kind_of_unit_is_an_error() -> None:
    with pytest.raises(ValueError, match="returns a limit in A and the limit is in mV"):
        _limit({"unit": "mV"}, _calculated("in_amperes"))


def test_bands_inside_a_band_are_refused() -> None:
    with pytest.raises(ValueError, match=r"bands\[0\]\.bands[\s\S]*can't have bands of its own"):
        _config({}, {"high": 1, "bands": [{"when": {"t": 1}, "high": 2}]})


def test_a_unit_of_another_kind_is_not_said_to_be_left_out() -> None:
    with pytest.raises(ValueError, match="write the band in V") as error:
        _config(_RAIL, {"unit": "A", "high": 1})
    assert "takes nothing" not in str(error.value)


def test_a_guardband_beside_bands_is_to_be_written_in_the_bands() -> None:
    with pytest.raises(ValueError, match="write `guardband_pct` in the bands"):
        _config({"guardband_pct": 5}, {"high": 9})


def _warned(root: Path, above: str, row: str) -> str:
    _project(root, row)
    path = root / "sequences" / "s.yaml"
    path.write_text(path.read_text().replace("low: 3.2, high: 3.4", above))
    report = validate_project(root)
    assert report.failed == 0
    return "\n".join(
        line for file in report.files for line in (w.line() for w in file.step_warnings)
    )


@pytest.mark.parametrize(
    ("above", "row"), [("tolerance_pct: 5", "high: 3.5"), ("low: 1", "tolerance_pct: 5")]
)
def test_validate_warns_about_a_bare_tolerance_with_no_part(
    tmp_path: Path, above: str, row: str
) -> None:
    assert "states a tolerance but no `nominal`" in _warned(tmp_path, above, row)


def test_validate_takes_a_rows_characteristic_for_its_tolerance(tmp_path: Path) -> None:
    assert "tolerance" not in _warned(tmp_path, "low: 1", "characteristic: rail, tolerance_pct: 5")


_SEQUENCE = """\
steps:
  - name: a
    test: tests/test_a.py::test_rail
    sweeps:
      - {temperature: [25, 85]}
    limits:
      rail: {unit: V, low: 3.2, high: 3.4, bands: [{ROW, when: {temperature: 85}}]}
"""
_TEST = """\
def test_rail(temperature, verify):
    verify("rail", 0.5)
"""


def _project(root: Path, row: str) -> None:
    files = {
        "testerkit.yaml": "name: complete\n",
        "tests/test_a.py": _TEST,
        "sequences/s.yaml": _SEQUENCE.replace("ROW", row),
    }
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")


def test_validate_and_a_run_judge_a_row_alike(pytester: pytest.Pytester) -> None:
    _project(pytester.path, "high: 3.5")
    pytester.makeini(INI)
    assert validate_project(pytester.path).failed == 0
    result = run_pytest(pytester, "--sequence=s")
    result.assert_outcomes(passed=1, failed=1)  # 0.5 V passes "at most 3.5", not 3.2 to 3.4


def test_validate_and_a_run_name_the_file_the_limit_and_the_row(pytester: pytest.Pytester) -> None:
    _project(pytester.path, "guardband_pct: 5")
    pytester.makeini(INI)
    report = validate_project(pytester.path)
    said = "\n".join(line for file in report.files for line in file.errors)
    ran = run_pytest(pytester, "--sequence=s")
    assert report.failed == 1
    assert ran.ret != 0
    for text in (said, "\n".join(ran.outlines + ran.errlines)):
        for part in ("s.yaml", "limits.rail.bands", "takes nothing from the fields beside"):
            assert part in text
