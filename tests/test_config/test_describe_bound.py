"""Tool output words each bound by its role (L5-4): limit, applies when, range."""

from __future__ import annotations

import pytest

from testerkit.models.bounds import describe_bound


def test_limit_form_for_an_inclusive_range() -> None:
    assert describe_bound(3.2, 3.45, "GELE", "V", "limit") == "limit 3.2 ≤ x ≤ 3.45 V"


@pytest.mark.parametrize(
    ("comparator", "text"),
    [
        ("GELE", "limit 1 ≤ x ≤ 2 V"),
        ("GELT", "limit 1 ≤ x < 2 V"),
        ("GTLE", "limit 1 < x ≤ 2 V"),
        ("GTLT", "limit 1 < x < 2 V"),
    ],
)
def test_inclusive_edges_are_le_and_exclusive_edges_are_lt(comparator: str, text: str) -> None:
    assert describe_bound(1, 2, comparator, "V", "limit") == text


@pytest.mark.parametrize(
    ("comparator", "low", "high", "text"),
    [
        ("LT", None, 5, "limit x < 5 V"),
        ("LE", None, 5, "limit x ≤ 5 V"),
        ("GT", 5, None, "limit 5 < x V"),
        ("GE", 5, None, "limit 5 ≤ x V"),
    ],
)
def test_one_sided_forms(comparator: str, low, high, text: str) -> None:
    assert describe_bound(low, high, comparator, "V", "limit") == text


def test_equality_forms_use_the_nominal() -> None:
    assert describe_bound(None, None, "EQ", "V", "limit", nominal=3.3) == "limit x = 3.3 V"
    assert describe_bound(None, None, "NE", "", "limit", nominal="OK") == "limit x ≠ OK"


def test_applies_when_names_the_condition() -> None:
    text = describe_bound(50, 60, "GELE", "Hz", "applies when", name="frequency")
    assert text == "applies when 50 ≤ frequency ≤ 60 Hz"


def test_range_form_scales_each_bound() -> None:
    assert describe_bound(0.001, 750, "GELE", "V", "range") == "range 1 mV to 750 V"


def test_range_form_with_an_open_side() -> None:
    assert describe_bound(None, 750, "GELE", "V", "range") == "range up to 750 V"
    assert describe_bound(0.001, None, "GELE", "V", "range") == "range from 1 mV"


def test_range_form_keeps_units_that_take_no_prefix() -> None:
    assert describe_bound(-40, 85, "GELE", "degC", "range") == "range -40 degC to 85 degC"


def test_an_unknown_role_is_an_error() -> None:
    with pytest.raises(ValueError, match="role"):
        describe_bound(1, 2, "GELE", "V", "nonsense")
