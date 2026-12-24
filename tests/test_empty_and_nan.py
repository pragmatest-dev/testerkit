"""``NaN`` satisfies no limit (Y242)."""

from __future__ import annotations

import math

from testerkit.models.enums import Comparator
from testerkit.models.test_config import Limit

_SIDES = {
    "EQ": {"nominal": 5},
    "NE": {"nominal": 5},
    "LT": {"high": 5},
    "LE": {"high": 5},
    "GT": {"low": 5},
    "GE": {"low": 5},
}


def test_nan_satisfies_no_limit_and_infinity_is_compared_as_a_number() -> None:
    for comparator in Comparator:
        sides = _SIDES.get(comparator, {"low": 1, "high": 9})
        limit = Limit.model_validate({"comparator": comparator, **sides})
        assert math.nan not in limit, comparator
    assert math.nan not in Limit(nominal=5)  # names no edge, so any number is inside
    assert math.inf in Limit(low=0, comparator=Comparator.GE)
