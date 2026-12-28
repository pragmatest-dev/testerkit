"""A one-sided comparator on a spec limit takes the matching edge of the spec window (L3c-16, Y164).

``LE`` / ``LT`` take the top edge of the window, ``GE`` / ``GT`` the bottom edge; a spec with no
accuracy has a window of one point, which is the bound. Two-sided comparators are unchanged.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit.config_errors import ConfigError
from testerkit.execution.sidecar import resolve_limit_config
from testerkit.models.enums import Comparator
from testerkit.models.test_config import MeasurementLimitConfig
from testerkit.parts.context import PartContext

_PART = """\
name: Widget
revision: A
part_number: PN-L316
characteristics:
  vout:
    function: dc_voltage
    direction: output
    unit: V
    pin: TP_VOUT
    bands:
      - nominal: 3.3
        accuracy: {pct_reading: 2.0}
  vref:
    function: dc_voltage
    direction: output
    unit: V
    pin: TP_VREF
    bands:
      - nominal: 1.2
pins:
  TP_VOUT:
    designator: TP1
    net: VOUT
  TP_VREF:
    designator: TP2
    net: VREF
"""


@pytest.fixture
def part_context(tmp_path: Path) -> PartContext:
    path = tmp_path / "widget.yaml"
    path.write_text(_PART)
    return PartContext.from_file(path)


def _resolve(part_context: PartContext, **fields: object):
    cfg = MeasurementLimitConfig(**fields)  # type: ignore[arg-type]
    return resolve_limit_config(cfg, spec_ctx=part_context, params={}, test_char=None)


@pytest.mark.parametrize("comparator", [Comparator.LE, Comparator.LT])
def test_an_upper_comparator_takes_the_top_edge_of_the_spec_window(
    part_context: PartContext, comparator: Comparator
) -> None:
    limit = _resolve(part_context, characteristic="vout", comparator=comparator)
    assert limit is not None
    assert limit.low is None
    assert limit.high == pytest.approx(3.366)


@pytest.mark.parametrize("comparator", [Comparator.GE, Comparator.GT])
def test_a_lower_comparator_takes_the_bottom_edge_of_the_spec_window(
    part_context: PartContext, comparator: Comparator
) -> None:
    limit = _resolve(part_context, characteristic="vout", comparator=comparator)
    assert limit is not None
    assert limit.high is None
    assert limit.low == pytest.approx(3.234)


def test_a_nominal_alone_is_refused_for_a_one_sided_check(part_context: PartContext) -> None:
    with pytest.raises(ConfigError, match="states only `nominal`"):
        _resolve(part_context, characteristic="vref", comparator=Comparator.LE)


def test_the_two_sided_window_is_unchanged(part_context: PartContext) -> None:
    limit = _resolve(part_context, characteristic="vout")
    assert limit is not None
    assert (limit.low, limit.high) == (pytest.approx(3.234), pytest.approx(3.366))


@pytest.mark.parametrize(
    ("comparator", "low", "high"),
    [(Comparator.LE, None, 3.366), (Comparator.GE, 3.234, None)],
)
def test_a_tolerance_window_takes_the_matching_edge(
    part_context: PartContext, comparator: Comparator, low: float | None, high: float | None
) -> None:
    limit = _resolve(part_context, characteristic="vout", tolerance_pct=2.0, comparator=comparator)
    assert limit is not None
    assert limit.low == (pytest.approx(low) if low is not None else None)
    assert limit.high == (pytest.approx(high) if high is not None else None)


def test_the_form_loads_without_a_bound_of_its_own() -> None:
    cfg = MeasurementLimitConfig(characteristic="vout", comparator=Comparator.LE)
    assert (cfg.low, cfg.high) == (None, None)
