"""``where`` value matching (docs/48 2026-12-13, MCP measurement surface, decision 3):
pure logic over input-sets catalog rows."""

from __future__ import annotations

import json
import math
from typing import Any

import pytest

from testerkit.data.input_value_match import WhereRefused, describe_input_set, match_input_sets
from testerkit.data.read_models import InputSetsCatalogRow


def _entry(name: str, value: Any, unit: str | None = "V", pin: str | None = None) -> dict:
    if isinstance(value, bool):
        typed = {"value_type": "scalar:bool", "value_bool": value}
    elif isinstance(value, int):
        typed = {"value_type": "scalar:int", "value_int": value}
    elif isinstance(value, float):
        typed = {"value_type": "scalar:float", "value_double": value}
    else:
        typed = {"value_type": "scalar:text", "value_text": value}
    return {"name": name, "uut_pin": pin, "unit": unit, **typed}


def _set(code: str, *entries: dict) -> InputSetsCatalogRow:
    return InputSetsCatalogRow(
        step_path="s",
        measurement_name="m",
        input_set_code=code,
        input_set=json.dumps(list(entries)),
    )


SETS = [
    _set("int5", _entry("vin", 5)),
    _set("flt5", _entry("vin", 5.0)),
    _set("flt12", _entry("vin", 12.0), _entry("mode", "fast", None)),
    _set("nan", _entry("vin", math.nan)),
    _set("novin", _entry("mode", "slow", None)),
]


def test_five_is_five_point_zero_and_both_sets_are_chosen() -> None:
    assert match_input_sets(SETS, {"vin": 5}) == ["int5", "flt5"]
    assert match_input_sets(SETS, {"vin": 5.0}) == ["int5", "flt5"]


def test_no_tolerance() -> None:
    with pytest.raises(WhereRefused, match="no value 4.9999"):
        match_input_sets(SETS, {"vin": 4.9999})


def test_nan_matches_nan() -> None:
    assert match_input_sets(SETS, {"vin": math.nan}) == ["nan"]


def test_a_list_is_or_and_inputs_are_and() -> None:
    assert match_input_sets(SETS, {"vin": [5, 12]}) == ["int5", "flt5", "flt12"]
    assert match_input_sets(SETS, {"vin": [5, 12], "mode": "fast"}) == ["flt12"]


def test_sets_lacking_the_input_are_excluded() -> None:
    assert "novin" not in match_input_sets(SETS, {"vin": [5, 12, math.nan]})


def test_a_string_with_a_unit_is_read_as_the_recorded_type() -> None:
    assert match_input_sets(SETS, {"vin": "5 V"}) == ["int5", "flt5"]
    assert match_input_sets(SETS, {"vin": "5V"}) == ["int5", "flt5"]
    assert match_input_sets(SETS, {"vin": "12"}) == ["flt12"]


def test_unit_text_is_exact_no_conversion() -> None:
    with pytest.raises(WhereRefused, match="no value"):
        match_input_sets(SETS, {"vin": "5000 mV"})
    with pytest.raises(WhereRefused, match="no value"):
        match_input_sets(SETS, {"vin": "5 v"})


def test_no_unit_with_several_recorded_refuses_and_lists_the_forms() -> None:
    sets = [_set("a", _entry("vin", 5, "V")), _set("b", _entry("vin", 5000, "mV"))]
    with pytest.raises(WhereRefused, match="'V'.*'mV'|'mV'.*'V'"):
        match_input_sets(sets, {"vin": 5})
    assert match_input_sets(sets, {"vin": "5 V"}) == ["a"]
    assert match_input_sets(sets, {"vin": "5000 mV"}) == ["b"]


def test_text_and_bool_values_are_exact() -> None:
    assert match_input_sets(SETS, {"mode": "fast"}) == ["flt12"]
    sets = [_set("t", _entry("on", True, None)), _set("f", _entry("on", False, None))]
    assert match_input_sets(sets, {"on": True}) == ["t"]
    assert match_input_sets(sets, {"on": "false"}) == ["f"]


def test_a_number_never_matches_a_bool_or_text() -> None:
    sets = [_set("t", _entry("on", True, None))]
    with pytest.raises(WhereRefused):
        match_input_sets(sets, {"on": 1})


def test_unknown_input_lists_the_recorded_ones() -> None:
    with pytest.raises(WhereRefused, match="recorded inputs: mode, vin"):
        match_input_sets(SETS, {"vout": 1})


def test_pinned_input_needs_its_pin_when_several() -> None:
    sets = [
        _set("p1", _entry("vin", 5, pin="P1")),
        _set("p2", _entry("vin", 5, pin="P2")),
    ]
    with pytest.raises(WhereRefused, match="vin · P1, vin · P2"):
        match_input_sets(sets, {"vin": 5})
    assert match_input_sets(sets, {"vin · P2": 5}) == ["p2"]
    only = [_set("p1", _entry("vin", 5, pin="P1"))]
    assert match_input_sets(only, {"vin": 5}) == ["p1"]


def test_describe_input_set() -> None:
    assert describe_input_set(SETS[2]) == "mode=fast, vin=12 V"
    assert describe_input_set(_set("e")) == "(no inputs)"
