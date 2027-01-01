"""A margin is a percentage or an amount, on one end or on two (Y290)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from testerkit.config_errors import ConfigError
from testerkit.execution.sidecar import resolve_limit_config
from testerkit.models.test_config import MeasurementLimitConfig


def _resolved(entry: dict, context: object = None) -> tuple[float | None, float | None]:
    cfg = MeasurementLimitConfig.model_validate(entry)
    limit = resolve_limit_config(cfg, spec_ctx=None, params={}, context=context)
    assert limit is not None
    return limit.low, limit.high


@pytest.mark.parametrize(
    ("entry", "ends"),
    [
        ({"high": 5, "guardband_pct": 20}, (None, 4)),
        ({"high": 5, "guardband_pct": 20, "comparator": "LE"}, (None, 4)),
        ({"low": 3, "guardband_pct": 10}, (3.3, None)),
        ({"low": 3, "guardband_pct": 10, "comparator": "GE"}, (3.3, None)),
        ({"low": -5, "guardband_pct": 20}, (-4, None)),
        ({"high": -5, "guardband_pct": 20}, (None, -6)),
        ({"high": 5, "guardband_abs": 0.1}, (None, 4.9)),
        ({"low": 3.2, "high": 3.4, "guardband_abs": 0.01}, (3.21, 3.39)),
        ({"low": 3.2, "high": 3.4, "guardband_abs": 0.1}, (3.3, 3.3)),
        ({"low": 3.2, "high": 3.4, "guardband_pct": 10}, (3.21, 3.39)),
        ({"high": 0, "guardband_abs": 0.1}, (None, -0.1)),
        ({"nominal": 5, "tolerance_abs": 1, "guardband_abs": 0.5}, (4.5, 5.5)),
    ],
)
def test_the_ends_a_margin_gives(entry: dict, ends: tuple) -> None:
    assert _resolved(entry) == pytest.approx(ends)


@pytest.mark.parametrize(
    ("entry", "says"),
    [
        ({"high": 5, "guardband_pct": 1, "guardband_abs": 1}, "are both set"),
        ({"high": 5, "guardband_abs": -0.1}, "below 0"),
        ({"low": 1, "high": 2, "guardband_abs": 0.6}, "leaves nothing"),
        ({"nominal": "PASS", "guardband_abs": 1}, "no window"),
    ],
)
def test_a_margin_that_cannot_be_right_is_refused(entry: dict, says: str) -> None:
    with pytest.raises((ConfigError, ValueError), match=says):
        MeasurementLimitConfig.model_validate(entry)


def test_an_amount_that_empties_a_computed_limit_is_refused() -> None:
    with pytest.raises(ConfigError, match="leaves nothing"):
        _resolved({"nominal": 5, "tolerance_abs": 1, "guardband_abs": 2})


@pytest.mark.parametrize("margin", [{"guardband_pct": 20}, {"guardband_abs": 1}])
def test_a_margin_tightens_a_function_that_returns_one_end(margin: dict) -> None:
    context = SimpleNamespace(inputs={})
    assert _resolved({"callable": "Limit(high=5)", **margin}, context=context) == (None, 4)
