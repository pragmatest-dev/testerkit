"""One limit entry, one meaning: bounds, tolerance windows and band-row inheritance (L2-10a).

Y22 / F-15: an entry with ``low`` / ``high`` is judged by exactly those;
``nominal`` with ``tolerance_*`` is a window around that nominal;
``characteristic`` with ``tolerance_*`` is a window around the spec nominal;
``nominal`` alone is judged as stated. Design 5.3: a band row states only what
differs and inherits its entry's ``characteristic``, ``unit``, ``comparator`` and
tolerance.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from testerkit.config_errors import ConfigError
from testerkit.execution.sidecar import resolve_limit_config
from testerkit.models.enums import Comparator
from testerkit.models.test_config import MeasurementLimitConfig
from testerkit.parts.context import PartContext

_PART = """\
name: Widget
revision: A
part_number: PN-L210
characteristics:
  vout:
    function: dc_voltage
    direction: output
    unit: V
    pin: TP_VOUT
    bands:
      - nominal: 3.3
  vaux:
    function: dc_voltage
    direction: output
    unit: V
    pin: TP_AUX
    bands:
      - nominal: 5.0
pins:
  TP_VOUT:
    designator: TP1
    net: VOUT
  TP_AUX:
    designator: TP2
    net: AUX
"""


@pytest.fixture
def part_context(tmp_path: Path) -> PartContext:
    path = tmp_path / "widget.yaml"
    path.write_text(_PART)
    return PartContext.from_file(path)


def _resolve(cfg: MeasurementLimitConfig, ctx: PartContext | None, **params: float):
    return resolve_limit_config(cfg, spec_ctx=ctx, params=params, test_char=None)


def test_characteristic_nominal_tolerance_is_a_window_around_the_nominal(
    part_context: PartContext,
) -> None:
    cfg = MeasurementLimitConfig(characteristic="vout", nominal=3.3, tolerance_abs=0.01)
    limit = _resolve(cfg, part_context)
    assert limit is not None
    assert 100.0 not in limit
    assert 3.305 in limit
    assert 3.32 not in limit


def test_nominal_tolerance_without_a_part_is_a_window() -> None:
    limit = _resolve(MeasurementLimitConfig(nominal=5, tolerance_pct=2, unit="V"), None)
    assert limit is not None
    assert (limit.low, limit.high) == (4.9, 5.1)
    assert limit.unit == "V"


def test_nominal_tolerance_beats_the_spec_nominal(part_context: PartContext) -> None:
    cfg = MeasurementLimitConfig(characteristic="vout", nominal=3.0, tolerance_abs=0.1)
    limit = _resolve(cfg, part_context)
    assert limit is not None
    assert (limit.low, limit.high) == pytest.approx((2.9, 3.1))


def test_characteristic_tolerance_is_a_window_around_the_spec_nominal(
    part_context: PartContext,
) -> None:
    limit = _resolve(MeasurementLimitConfig(characteristic="vout", tolerance_pct=10), part_context)
    assert limit is not None
    assert (limit.low, limit.high) == pytest.approx((2.97, 3.63))


def test_a_nominal_with_eq_is_judged_as_stated() -> None:
    limit = _resolve(MeasurementLimitConfig(nominal=5, comparator=Comparator.EQ, unit="V"), None)
    assert limit is not None
    assert limit.comparator == Comparator.EQ
    assert 5.0 in limit
    assert 5.1 not in limit


@pytest.mark.parametrize("comparator", [Comparator.GELE, Comparator.LE, Comparator.GT])
def test_nominal_alone_with_a_range_comparator_is_a_load_error(comparator: Comparator) -> None:
    with pytest.raises(ValidationError, match="nominal"):
        MeasurementLimitConfig(nominal=5, comparator=comparator)


def test_bounds_and_tolerance_together_is_a_load_error() -> None:
    with pytest.raises(ValidationError, match="tolerance"):
        MeasurementLimitConfig(low=3.0, tolerance_pct=2)
    with pytest.raises(ValidationError, match="tolerance"):
        MeasurementLimitConfig(high=3.0, tolerance_abs=0.1)


def test_a_band_row_reads_its_own_characteristic(
    part_context: PartContext,
) -> None:
    cfg = MeasurementLimitConfig.model_validate(
        {
            "characteristic": "vaux",
            "tolerance_pct": 5,
            "bands": [
                {
                    "when": {"temperature": {"low": 60, "high": 85}},
                    "characteristic": "vaux",
                    "tolerance_pct": 10,
                }
            ],
        }
    )
    # The test also has another characteristic in scope: the row must still resolve vaux.
    row = resolve_limit_config(
        cfg, spec_ctx=part_context, params={"temperature": 70}, test_char="vout"
    )
    assert row is not None
    assert row.characteristic == "vaux"
    assert (row.low, row.high) == pytest.approx((4.5, 5.5))
    outside = resolve_limit_config(
        cfg, spec_ctx=part_context, params={"temperature": 25}, test_char="vout"
    )
    assert outside is not None
    assert (outside.low, outside.high) == pytest.approx((4.75, 5.25))


def test_a_band_row_has_the_unit_beside_bands() -> None:
    cfg = MeasurementLimitConfig.model_validate(
        {
            "unit": "V",
            "comparator": "LE",
            "high": 5,
            "bands": [
                {"when": {"temperature": {"low": 60, "high": 85}}, "comparator": "LE", "high": 4}
            ],
        }
    )
    limit = _resolve(cfg, None, temperature=70)
    assert limit is not None
    assert (limit.high, limit.unit, limit.comparator) == (4, "V", Comparator.LE)


def test_a_band_row_with_its_own_bounds_does_not_inherit_the_tolerance(
    part_context: PartContext,
) -> None:
    cfg = MeasurementLimitConfig.model_validate(
        {
            "characteristic": "vout",
            "tolerance_pct": 5,
            "bands": [{"when": {"temperature": {"low": 60, "high": 85}}, "low": 3.0, "high": 3.6}],
        }
    )
    limit = _resolve(cfg, part_context, temperature=70)
    assert limit is not None
    assert (limit.low, limit.high) == (3.0, 3.6)


def test_a_limit_band_gap_names_the_measurement_and_prints_yaml() -> None:
    cfg = MeasurementLimitConfig.model_validate(
        {"bands": [{"when": {"temperature": {"low": 0, "high": 50}}, "low": 1, "high": 2}]}
    )
    with pytest.raises(ConfigError) as info:
        resolve_limit_config(cfg, spec_ctx=None, params={"temperature": 150}, name="vout")
    text = str(info.value)
    assert "'vout'" in text
    assert "temperature=150" in text
    assert "{temperature: {low: 0, high: 50}}" in text
    assert "RangeSpec" not in text


def test_part_context_has_no_context_wide_guardband(tmp_path: Path) -> None:
    path = tmp_path / "widget.yaml"
    path.write_text(_PART)
    with pytest.raises(TypeError):
        PartContext.from_file(path, guardband_pct=10.0)  # type: ignore[call-arg]


def test_a_misspelled_characteristic_names_the_available_ones(part_context: PartContext) -> None:
    with pytest.raises(ConfigError, match="vuot") as info:
        _resolve(MeasurementLimitConfig(characteristic="vuot", tolerance_pct=2), part_context)
    assert "vout" in str(info.value)
    assert "vaux" in str(info.value)
    with pytest.raises(ConfigError, match="vuot"):
        _resolve(MeasurementLimitConfig(characteristic="vuot"), part_context)
