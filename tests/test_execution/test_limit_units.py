"""Two units that meet: converted when only the prefix differs, refused otherwise (Y306)."""

from __future__ import annotations

from typing import Any

import pyarrow.parquet as pq
import pytest

from testerkit.execution.limits import derive_limit, limit_in_unit
from testerkit.execution.sidecar import resolve_limit_config
from testerkit.models.enums import Comparator
from testerkit.models.part import PartDefinition
from testerkit.models.test_config import Limit, MeasurementLimitConfig, PromptConfig
from testerkit.parts.context import PartContext
from testerkit.ui.pages.parts.editor_data import window
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_limit_states import _project, _run
from tests.test_execution.test_sequence_run import write_project

pytest_plugins = ["pytester"]


def _char(band: dict[str, Any], unit: str = "V") -> Any:
    part = {
        "id": "demo",
        "name": "demo",
        "pins": {"VOUT": {"designator": "J1"}},
        "characteristics": {
            "rail": {
                "function": "dc_voltage",
                "direction": "output",
                "unit": unit,
                "pin": "VOUT",
                "bands": [band],
            }
        },
    }
    return PartDefinition.model_validate(part)


@pytest.mark.parametrize(
    "band",
    [
        {"nominal": 3.3, "accuracy": {"absolute": 50, "unit": "mV"}},
        {"nominal": 3300, "accuracy": {"absolute": 50}, "unit": "mV"},
        {"low": 3250, "high": 3350, "unit": "mV"},
        {"nominal": 3.3, "accuracy": {"absolute": 0.05}},
    ],
)
def test_a_part_band_is_read_in_the_characteristics_unit(band: dict) -> None:
    limit = derive_limit(_char(band).characteristics["rail"])
    assert limit is not None
    assert (limit.low, limit.high, limit.unit) == (3.25, 3.35, "V")


@pytest.mark.parametrize(
    "band",
    [
        {"nominal": 3.3, "accuracy": {"absolute": 50, "unit": "mA"}},
        {"low": 3, "high": 4, "unit": "degC"},
    ],
)
def test_a_part_unit_that_does_not_convert_is_refused(band: dict) -> None:
    with pytest.raises(ValueError, match="convert"):
        _char(band)


def _resolve(entry: dict[str, Any], part: dict | None = None, **params: Any) -> Limit:
    context = PartContext(_char(part)) if part else None
    cfg = MeasurementLimitConfig.model_validate(entry)
    limit = resolve_limit_config(cfg, spec_ctx=context, params=params)
    assert limit is not None
    return limit


@pytest.mark.parametrize(
    ("entry", "ends"),
    [
        ({"tolerance_abs": 50, "unit": "mV"}, (3.25, 3.35)),
        ({"tolerance_pct": 10, "guardband_abs": 30, "unit": "mV"}, (3.0, 3.6)),
        ({"guardband_abs": 10, "unit": "mV"}, (3.11, 3.49)),
    ],
)
def test_an_amount_beside_a_characteristic_is_converted(entry: dict, ends: tuple) -> None:
    limit = _resolve(
        entry | {"characteristic": "rail"}, part={"nominal": 3.3, "low": 3.1, "high": 3.5}
    )
    assert (limit.low, limit.high) == pytest.approx(ends)
    assert limit.unit == "V"


def test_a_tolerance_in_another_quantity_is_refused() -> None:
    with pytest.raises(ValueError, match="do not convert"):
        _resolve(
            {"characteristic": "rail", "tolerance_abs": 1, "unit": "mA"}, part={"nominal": 3.3}
        )


def test_a_band_in_another_prefix_converts_what_it_takes() -> None:
    limit = _resolve(
        {"low": 3, "high": 4, "unit": "V", "bands": [{"unit": "mV", "high": 3500}]},
    )
    assert (limit.low, limit.high, limit.unit) == (3000, 3500, "mV")


def test_a_band_under_the_part_in_another_prefix() -> None:
    limit = _resolve(
        {"characteristic": "rail", "bands": [{"unit": "mV", "high": 3500}]},
        part={"low": 3.2, "high": 3.4},
    )
    assert (limit.low, limit.high, limit.unit) == (3200, 3500, "mV")


def test_a_band_that_takes_a_value_of_another_quantity_is_refused() -> None:
    with pytest.raises(ValueError, match="does not convert"):
        MeasurementLimitConfig.model_validate(
            {"low": 3, "unit": "V", "bands": [{"unit": "mA", "high": 5}]}
        )


@pytest.mark.parametrize("comparator", [Comparator.GELE, Comparator.EQ])
def test_a_reading_exactly_on_the_limit_has_one_verdict_in_either_prefix(
    comparator: Comparator,
) -> None:
    for thousandth in range(1, 2000, 7):
        written = Limit(low=thousandth, nominal=thousandth, unit="mV", comparator=comparator)
        if comparator is Comparator.EQ:
            written = Limit(nominal=thousandth, unit="mV", comparator=comparator)
        assert thousandth / 1000 in limit_in_unit(written, "V")


@pytest.mark.parametrize(
    "entry",
    [
        {"callable": "limits.f", "unit": "V"},
        {"characteristic": "rail", "unit": "V"},
    ],
)
def test_a_unit_with_no_effect_is_refused(entry: dict) -> None:
    with pytest.raises(ValueError, match="unit"):
        MeasurementLimitConfig.model_validate(entry)


def test_a_prompt_limit_in_another_quantity_is_refused() -> None:
    with pytest.raises(ValueError, match="convert"):
        PromptConfig.model_validate(
            {
                "message": "m",
                "prompt_type": "number",
                "unit": "V",
                "limit": {"high": 1, "unit": "A"},
            }
        )


# -- in a run -------------------------------------------------------------------

_MARK = 'import pytest\n\n@pytest.mark.testerkit_limits(v={{"high": 50, "unit": "mV"}})\n'


@pytest.mark.parametrize(
    ("call", "outcome", "row"),
    [
        ('verify("v", 0.04, unit="V")', "passed", (0.04, "V", 0.05)),
        ('verify("v", 0.06, unit="V")', "failed", (0.06, "V", 0.05)),
        ('verify("v", 40)', "passed", (40, "mV", 50)),
        ('verify("v", 0.04, unit="A")', "errored", (0.04, "A", None)),
        ('verify("v", 0.04, unit="Vv")', "errored", (0.04, "Vv", None)),
        ('measure("v", 0.06, unit="V")', "done", (0.06, "V", 0.05)),
        ('measure("v", 0.06, unit="A")', "errored", (0.06, "A", None)),
    ],
)
def test_a_reading_against_a_marker_limit(
    pytester: pytest.Pytester, call: str, outcome: str, row: tuple
) -> None:
    verb = call.split("(")[0]
    _project(pytester, _MARK.format() + f"def test_rail({verb}):\n    {call}\n")
    result, _, steps = _run(pytester)
    records = pq.read_table(steps[0].file_path).to_pylist()
    [found] = [m for r in records for m in r["measurements"] or () if m["name"] == "v"]
    assert (found["outcome"], found["value"], found["unit"], found["limit_high"]) == (
        outcome,
        *row,
    ), result.stdout.str()


def test_two_units_and_a_reading_without_one_is_an_error(pytester: pytest.Pytester) -> None:
    mark = 'import pytest\n\n@pytest.mark.testerkit_limits(v={"high": 50, "unit": "mA"})\n'
    _project(
        pytester,
        mark + 'def test_rail(verify):\n    verify("v", 5, limit={"high": 10, "unit": "uA"})\n'
        'def test_bare(verify):\n    verify("v", 5)\n',
    )
    result, _, _ = _run(pytester, want=2)
    result.assert_outcomes(passed=1, failed=1)


def test_a_function_that_returns_an_unknown_unit_is_an_error(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        """
        import pytest
        from testerkit.models.test_config import Limit

        def limit(context):
            return Limit(high=5, unit="Vv")

        @pytest.mark.testerkit_limits(v={"callable": "test_rail.limit"})
        def test_rail(verify):
            verify("v", 1.0)
        """,
    )
    result, _, _ = _run(pytester)
    result.stdout.fnmatch_lines(["*unknown unit 'Vv'*"])


def test_the_unit_of_the_call_stays_when_a_file_replaces_the_limit(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        "steps:\n  - name: a\n    test: tests/test_rail.py::test_a\n"
        "    limits: {cur: {high: 8, unit: uA}}\n",
        sequence_id="s",
        test_src='def test_a(verify):\n    verify("cur", 5, limit={"high": 10, "unit": "mA"})\n',
    )
    result = run_pytest(pytester, "--sequence=s")
    result.stdout.fnmatch_lines(["*cur = 5.0 mA fails limit cur ≤ 0.008 mA*"])


def test_the_answer_of_a_number_prompt_is_in_the_unit_of_the_prompt(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        "steps:\n  - name: read\n    prompt: {message: m, prompt_type: number, unit: V,\n"
        "      limit: {high: 50, unit: mV}}\n    auto_answer: 0.06\n",
        sequence_id="s",
        test_src="",
    )
    result = run_pytest(pytester, "--sequence=s", "--use-auto-answers")
    result.stdout.fnmatch_lines(["*0.06 V fails limit*"])


def test_the_part_editor_judges_a_row_in_the_unit_of_the_spec() -> None:
    row = {"nominal": 3300, "accuracy": {"absolute": 0.05, "unit": "V"}, "unit": "mV"}
    assert window(row, "V") == (3.25, 3.35)
    assert window({"low": 3250, "high": 3350, "unit": "mV"}, "V") == (3.25, 3.35)
