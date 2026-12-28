"""A test argument is a condition and nothing else: its name never changes a part's limit."""

from __future__ import annotations

from typing import Any

import pytest

from testerkit.execution.sidecar import resolve_characteristic_limit, resolve_limit_config
from testerkit.models.enums import Comparator
from testerkit.models.part import PartDefinition
from testerkit.models.test_config import Limit, MeasurementLimitConfig
from testerkit.parts.context import PartContext

_PART = PartContext(
    PartDefinition.model_validate(
        {
            "id": "PSU-1",
            "part_number": "PSU-1",
            "pins": {"VOUT": {"designator": "J1.1"}},
            "characteristics": {
                "rail": {
                    "function": "dc_voltage",
                    "direction": "output",
                    "unit": "V",
                    "pin": "VOUT",
                    "bands": [{"nominal": 3.3, "accuracy": {"pct_reading": 1}}],
                }
            },
        }
    )
)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("limit_low", 0),
        ("limit_high", 99),
        ("guardband_pct", 50),
        ("guardband_abs", 1),
        ("comparator", "LE"),
        ("char_id", "other"),
        ("part_id", "other"),
        ("self", 1),
    ],
)
def test_an_argument_name_does_not_change_the_limit(name: str, value: Any) -> None:
    params = {name: value}
    cfg = MeasurementLimitConfig(characteristic="rail")
    for limit in (
        resolve_limit_config(cfg, spec_ctx=_PART, params=params),
        resolve_characteristic_limit(_PART, "rail", params),
    ):
        assert limit is not None
        assert _ends(limit) == (3.267, 3.333, Comparator.GELE, "rail")
        assert limit.spec_ref == f"spec @ {name}={value}"


def _ends(limit: Limit) -> tuple[float, float, Comparator, str | None]:
    assert limit.low is not None and limit.high is not None
    return round(limit.low, 6), round(limit.high, 6), limit.comparator, limit.characteristic
