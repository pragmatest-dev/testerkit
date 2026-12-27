"""A band states only what differs; the rest comes from the values above it (Y23, Y307)."""

from __future__ import annotations

from typing import Any

import pytest

from testerkit.execution.sidecar import resolve_limit_config
from testerkit.models.part import PartDefinition
from testerkit.models.test_config import Limit, MeasurementLimitConfig
from testerkit.parts.context import PartContext

_PART = {
    "id": "demo",
    "name": "demo",
    "characteristics": {
        "rail": {
            "function": "dc_voltage",
            "direction": "output",
            "unit": "V",
            "pin": "VOUT",
            "bands": [{"nominal": 3.3, "low": 3.2, "high": 3.4}],
        }
    },
    "pins": {"VOUT": {"designator": "J1"}},
}


def _limit(above: dict[str, Any], band: dict[str, Any], part: bool = False) -> Limit:
    cfg = MeasurementLimitConfig.model_validate(above | {"bands": [{"when": {"t": 85}} | band]})
    context = PartContext(PartDefinition.model_validate(_PART)) if part else None
    limit = resolve_limit_config(cfg, spec_ctx=context, params={"t": 85})
    assert limit is not None
    return limit


@pytest.mark.parametrize(
    ("above", "band", "ends"),
    [
        ({"low": 3.2, "high": 3.4}, {"high": 3.5}, (3.2, 3.5)),
        ({"low": 3.2, "high": 3.4}, {"low": 3.1}, (3.1, 3.4)),
        ({"nominal": 3.3, "tolerance_pct": 1}, {"high": 3.5}, (3.267, 3.5)),
        ({"nominal": 3.3, "tolerance_abs": 0.05}, {"low": 3.0}, (3.0, 3.35)),
        ({"nominal": 3.3, "tolerance_pct": 1}, {"tolerance_pct": 5}, (3.135, 3.465)),
        ({"nominal": 3.3, "tolerance_pct": 1}, {"nominal": 5}, (4.95, 5.05)),
        ({"low": 3, "high": 4, "guardband_abs": 0.1}, {"high": 3.5}, (3.1, 3.4)),
        ({"low": 3, "high": 4, "guardband_abs": 0.1}, {"guardband_abs": 0.2}, (3.2, 3.8)),
        ({"low": 3, "high": 4, "guardband_pct": 20}, {}, (3.1, 3.9)),
        ({"low": 3, "high": 4}, {"comparator": "LE"}, (None, 4)),
        ({"low": 3, "high": 4}, {"low": 1, "comparator": "GE"}, (1, None)),
    ],
)
def test_a_band_takes_what_it_leaves_out(above: dict, band: dict, ends: tuple) -> None:
    limit = _limit(above, band)
    assert (limit.low, limit.high) == pytest.approx(ends)


@pytest.mark.parametrize(
    ("above", "band", "ends"),
    [
        ({"characteristic": "rail"}, {"high": 3.5}, (3.2, 3.5)),
        ({"characteristic": "rail"}, {"low": 3.0}, (3.0, 3.4)),
        ({"characteristic": "rail", "tolerance_pct": 1}, {"high": 3.5}, (3.267, 3.5)),
        ({"characteristic": "rail", "guardband_abs": 0.01}, {"high": 3.5}, (3.21, 3.49)),
        ({"characteristic": "rail", "guardband_abs": 0.01}, {}, (3.21, 3.39)),
    ],
)
def test_the_other_end_comes_from_the_part(above: dict, band: dict, ends: tuple) -> None:
    limit = _limit(above, band, part=True)
    assert (limit.low, limit.high) == pytest.approx(ends)
    assert (limit.characteristic, limit.unit) == ("rail", "V")


def test_a_band_takes_the_unit_and_the_specification_reference() -> None:
    limit = _limit({"low": 1, "high": 2, "unit": "V", "spec_ref": "4.2"}, {"high": 3})
    assert (limit.unit, limit.spec_ref) == ("V", "4.2")


@pytest.mark.parametrize(
    ("above", "band", "match"),
    [
        ({"low": 3.2, "high": 3.4}, {"high": 3.0}, "above `high`"),
        ({"nominal": 3.3, "tolerance_pct": 1}, {"high": 3.0}, "above `high`"),
        ({"low": 3, "high": 4, "guardband_abs": 0.4}, {"high": 3.5}, "guardband_abs"),
        ({}, {"comparator": "LE"}, "nothing to judge by"),
        ({}, {"guardband_pct": 5}, "nothing to judge by"),
    ],
)
def test_a_band_that_cannot_judge_is_refused(above: dict, band: dict, match: str) -> None:
    with pytest.raises(ValueError, match=match):
        MeasurementLimitConfig.model_validate(above | {"bands": [{"when": {"t": 85}} | band]})
