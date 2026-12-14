"""``where`` value matching (docs/48 2026-12-13, MCP measurement surface, decision 3):
pure logic over input-sets catalog rows."""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from typing import Any

import pytest

from testerkit.data.input_value_match import WhereRefused, describe_input_set, match_input_sets
from testerkit.data.read_models import InputSetsCatalogRow


def _entry(name: str, value: Any, unit: str | None = "V", pin: str | None = None) -> dict:
    if isinstance(value, bool):
        typed = {"value_type": "scalar:bool", "value_bool": value}
    elif isinstance(value, dict | list):
        typed = {
            "value_type": "dict" if isinstance(value, dict) else "list",
            "value_json": json.dumps(value),
        }
    elif isinstance(value, datetime):
        typed = {
            "value_type": "scalar:datetime",
            "value_timestamp": value.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        }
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


# --- parse by the recorded value type (decision 3) ---------------------------------------------


def test_a_datetime_is_compared_as_an_instant_in_utc() -> None:
    at = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    sets = [
        _set("t", _entry("start", at, None)),
        _set("u", _entry("start", at.replace(hour=13), None)),
    ]
    for text in (
        "2026-01-01T12:00:00Z",
        "2026-01-01T12:00:00",  # no offset means UTC
        "2026-01-01T12:00:00.000000+00:00",
        "2026-01-01T05:00:00-07:00",  # the same instant at another offset
        "2026-01-01 12:00:00Z",
    ):
        assert match_input_sets(sets, {"start": text}) == ["t"], text
    with pytest.raises(WhereRefused, match="no value"):
        match_input_sets(sets, {"start": "not a time"})
    with pytest.raises(WhereRefused, match="no value"):
        match_input_sets(sets, {"start": 5})


def test_a_list_or_dict_is_compared_as_canonical_json() -> None:
    sets = [
        _set("d", _entry("cfg", {"b": 1, "a": [1, 2]}, None)),
        _set("l", _entry("seq", [3, 1], None)),
    ]
    assert match_input_sets(sets, {"cfg": '{"a": [1,2], "b": 1}'}) == ["d"]  # order, spacing
    assert match_input_sets(sets, {"seq": "[3,  1]"}) == ["l"]
    with pytest.raises(WhereRefused, match="no value"):
        match_input_sets(sets, {"seq": "[1, 3]"})  # a list is ordered
    with pytest.raises(WhereRefused, match="no value"):
        match_input_sets(sets, {"cfg": "{not json"})


def test_a_bool_is_its_lowercase_text_for_a_text_input() -> None:
    sets = [_set("t", _entry("mode", "true", None)), _set("f", _entry("mode", "false", None))]
    assert match_input_sets(sets, {"mode": True}) == ["t"]
    assert match_input_sets(sets, {"mode": False}) == ["f"]
    assert match_input_sets(sets, {"mode": "true"}) == ["t"]


def test_large_integers_compare_exactly_not_through_a_float() -> None:
    big = 2**53
    sets = [_set("a", _entry("n", big, None)), _set("b", _entry("n", big + 1, None))]
    assert match_input_sets(sets, {"n": big}) == ["a"]
    assert match_input_sets(sets, {"n": big + 1}) == ["b"]
    assert match_input_sets(sets, {"n": str(big + 1)}) == ["b"]  # typed text is read exactly too
    assert match_input_sets(sets, {"n": float(big)}) == ["a"]


def test_an_empty_list_is_refused_up_front() -> None:
    with pytest.raises(WhereRefused, match="empty list"):
        match_input_sets(SETS, {"vin": []})


def test_the_recorded_values_listed_are_those_the_earlier_inputs_kept() -> None:
    with pytest.raises(WhereRefused) as refused:
        match_input_sets(SETS, {"vin": 12, "mode": "slow"})  # slow is recorded, not with vin 12
    text = str(refused.value)
    assert "recorded values: fast." in text  # not "fast, slow": slow is on a set vin=12 dropped


def test_several_pins_hint_names_valid_keys() -> None:
    sets = [_set("p1", _entry("vin", 5, pin="P1")), _set("p2", _entry("vin", 5, pin="P2"))]
    with pytest.raises(WhereRefused) as refused:
        match_input_sets(sets, {"vin": 5})
    assert "(no pin)" not in str(refused.value)
