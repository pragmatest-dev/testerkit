"""Bands as covered subsets (Y34), the bound shape in ``when:`` (Y22/Y24) and gaps (Y23)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from testerkit.config_errors import ConfigError
from testerkit.execution.limits import derive_limit
from testerkit.models.capability import (
    PartBand,
    RangeSpec,
    SpecBand,
    band_matches,
    band_nesting_notes,
    select_band,
)
from testerkit.models.enums import Comparator
from testerkit.models.part import PartCharacteristic


def _char(*rows: dict) -> PartCharacteristic:
    return PartCharacteristic.model_validate(
        {
            "function": "dc_voltage",
            "direction": "output",
            "unit": "V",
            "pin": "VOUT",
            "bands": list(rows),
        }
    )


def _value(band: PartBand | None) -> float | str | None:
    assert band is not None
    return band.nominal


def _row(when: dict, value: float = 3.3) -> dict:
    return {"when": when, "nominal": value}


def test_min_max_in_when_error_with_the_replacement() -> None:
    with pytest.raises(ValidationError, match="(?s)'min' is not a range key.*use 'low'"):
        SpecBand.model_validate({"when": {"temperature": {"min": 0, "max": 10}}})


def test_range_default_comparator_includes_both_ends() -> None:
    band = SpecBand.model_validate({"when": {"temperature": {"low": 0, "high": 10}}})
    assert band_matches(band, {"temperature": 0})
    assert band_matches(band, {"temperature": 10})
    assert not band_matches(band, {"temperature": 10.1})


def test_range_comparator_decides_the_edges() -> None:
    band = SpecBand.model_validate(
        {"when": {"temperature": {"low": 0, "high": 10, "comparator": "GTLT"}}}
    )
    assert not band_matches(band, {"temperature": 0})
    assert band_matches(band, {"temperature": 5})
    assert not band_matches(band, {"temperature": 10})


def test_one_sided_comparator_takes_only_its_bound() -> None:
    assert RangeSpec(low=5, comparator=Comparator.GT).low == 5
    with pytest.raises(ValidationError, match="uses only 'high'"):
        RangeSpec(low=5, comparator=Comparator.LT)


def test_when_entry_forms_a_bound_a_value_a_list() -> None:
    assert band_matches(SpecBand.model_validate({"when": {"load": 0.5}}), {"load": 0.5})
    assert band_matches(
        SpecBand.model_validate({"when": {"coupling": ["ac", "dc"]}}), {"coupling": "dc"}
    )
    assert not band_matches(
        SpecBand.model_validate({"when": {"coupling": "ac"}}), {"coupling": "dc"}
    )


def test_when_bound_in_another_unit_is_compared_in_the_standard_unit() -> None:
    band = SpecBand.model_validate({"when": {"frequency": {"low": 1, "high": 5, "unit": "kHz"}}})
    assert band_matches(band, {"frequency": 2000})
    assert not band_matches(band, {"frequency": 6000})


def test_nested_rows_the_innermost_wins_in_either_order() -> None:
    outer = _row({"temperature": {"low": 0, "high": 100}}, 1.0)
    inner = _row({"temperature": {"low": 20, "high": 30}}, 2.0)
    for rows in ([outer, inner], [inner, outer]):
        char = _char(*rows)
        assert _value(char.get_spec_at({"temperature": 25})) == 2.0
        assert _value(char.get_spec_at({"temperature": 50})) == 1.0


def test_nesting_notes_name_the_nested_rows_beside_the_row_that_holds_them() -> None:
    char = _char(
        _row({"temperature": {"low": 0, "high": 100}}, 1.0),
        _row({"temperature": {"low": 20, "high": 30}}, 2.0),
        _row({"temperature": {"low": 200, "high": 300}}, 3.0),
    )
    assert band_nesting_notes(char) == {("bands", 0): "minus bands[1]"}


def test_nesting_notes_name_only_the_outermost_rows_inside() -> None:
    char = _char(
        _row({"temperature": {"low": 0, "high": 100}}, 1.0),
        _row({"temperature": {"low": 20, "high": 60}}, 2.0),
        _row({"temperature": {"low": 30, "high": 40}}, 3.0),
    )
    assert band_nesting_notes(char) == {
        ("bands", 0): "minus bands[1]",
        ("bands", 1): "minus bands[2]",
    }


def test_rows_with_nothing_nested_get_no_note() -> None:
    char = _char(_row({"temperature": 25}, 1.0), _row({"temperature": 50}, 2.0))
    assert band_nesting_notes(char) == {}


def test_nested_across_dimensions() -> None:
    general = _row({"temperature": 25}, 1.0)
    specific = _row({"temperature": 25, "load": 0.5}, 2.0)
    char = _char(general, specific)
    assert _value(char.get_spec_at({"temperature": 25, "load": 0.5})) == 2.0
    assert _value(char.get_spec_at({"temperature": 25, "load": 0.1})) == 1.0


def test_partial_overlap_is_a_load_error_naming_the_rows() -> None:
    with pytest.raises(ValidationError) as caught:
        _char(
            _row({"temperature": {"low": 0, "high": 50}}),
            _row({"temperature": {"low": 25, "high": 75}}),
        )
    text = str(caught.value)
    assert "bands[0] and bands[1] overlap at temperature between 25 and 50" in text
    assert "wholly inside" in text


def test_partial_overlap_across_two_dimensions() -> None:
    with pytest.raises(ValidationError, match="neither lies inside"):
        _char(
            _row({"temperature": {"low": 0, "high": 50}, "load": 0.5}),
            _row({"temperature": {"low": 25, "high": 75}}),
        )


def test_identical_rows_are_a_load_error() -> None:
    with pytest.raises(ValidationError, match="describe the same region"):
        _char(_row({"temperature": 25}), _row({"temperature": 25}))


def test_a_shared_closed_edge_overlaps_a_half_open_edge_does_not() -> None:
    with pytest.raises(ValidationError, match="overlap"):
        _char(
            _row({"temperature": {"low": 0, "high": 10}}),
            _row({"temperature": {"low": 10, "high": 20}}),
        )
    _char(
        _row({"temperature": {"low": 0, "high": 10, "comparator": "GELT"}}),
        _row({"temperature": {"low": 10, "high": 20}}),
    )


def test_overlap_is_compared_in_the_standard_unit() -> None:
    with pytest.raises(ValidationError, match="overlap"):
        _char(
            _row({"frequency": {"low": 1000, "high": 5000}}),
            _row({"frequency": {"low": 2, "high": 6, "unit": "kHz"}}),
        )


def test_disjoint_rows_and_rows_on_different_names_that_cannot_meet() -> None:
    _char(_row({"temperature": 25}), _row({"temperature": 85}))
    _char(_row({"temperature": 25, "load": 0.1}), _row({"temperature": 25, "load": 1.0}))


def test_a_known_dimension_with_no_sibling_is_accepted() -> None:
    _char(_row({"temperature": 25, "load": 0.5, "input_voltage": 5.0}))


def test_select_band_returns_none_for_a_value_in_a_gap() -> None:
    char = _char(_row({"temperature": {"low": 0, "high": 10}}))
    assert select_band(char.bands, {"temperature": 50}) is None


def test_a_gap_is_an_error_when_a_limit_is_derived() -> None:
    char = _char(_row({"temperature": {"low": 0, "high": 10}}))
    with pytest.raises(ConfigError, match="has no spec band at temperature=50") as info:
        derive_limit(char, {"temperature": 50})
    assert "{temperature: {low: 0, high: 10}}" in str(info.value)
