"""``when:`` names: any name loads; a known dimension is read in its standard unit (L2-10a).

Design 5.4: test arguments and sequence params may use any names; standard names matter
only where two files must agree. A bound with ``min`` / ``max`` gets one did-you-mean error.
"""

from __future__ import annotations

import warnings

import pytest
from pydantic import ValidationError

from testerkit.config_errors import ConfigWarning
from testerkit.models.capability import SpecBand, band_matches, select_band
from testerkit.models.part import PartCharacteristic
from testerkit.models.test_config import MeasurementLimitConfig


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


def _row(when: dict, value: float = 3.3) -> dict:
    return {"when": when, "value": value}


def _limit(*rows: dict) -> MeasurementLimitConfig:
    return MeasurementLimitConfig.model_validate({"bands": list(rows)})


_MIN_MAX = {"temperature": {"min": 0, "max": 25}}


@pytest.mark.parametrize(
    "build",
    [
        lambda: SpecBand.model_validate({"when": _MIN_MAX}),
        lambda: _char({"when": _MIN_MAX, "value": 1}),
        lambda: _limit({"when": _MIN_MAX, "low": 1, "high": 2}),
    ],
    ids=["spec-band", "part-characteristic", "limit-band"],
)
def test_min_max_in_any_when_is_one_did_you_mean_error(build) -> None:
    with pytest.raises(ValidationError) as info:
        build()
    text = str(info.value)
    assert "'min' is not a range key" in text
    assert "use 'low'" in text
    assert text.startswith("1 validation error")


def test_a_bad_key_in_a_when_bound_is_one_error_not_a_union_dump() -> None:
    with pytest.raises(ValidationError) as info:
        SpecBand.model_validate({"when": {"temperature": {"low": 0, "hi": 25}}})
    assert str(info.value).startswith("1 validation error")


def test_an_unknown_when_name_loads_and_compares_raw_values() -> None:
    char = _char(
        {"when": {"rail_state": {"low": 1, "high": 5, "unit": "mV"}}, "value": 1},
        {"when": {"rail_state": {"low": 10, "high": 20}}, "value": 2},
    )
    assert select_band(char.bands, {"rail_state": 3}) is char.bands[0]
    assert select_band(char.bands, {"rail_state": 0.003}) is None
    assert select_band(char.bands, {"rail_state": 15}) is char.bands[1]


def test_an_unknown_when_name_loads_in_a_limit_band() -> None:
    cfg = _limit({"when": {"supply_mode": "eco"}, "low": 1, "high": 2})
    assert select_band(cfg.bands, {"supply_mode": "eco"}) is cfg.bands[0]


def test_a_known_dimension_is_compared_in_its_standard_unit() -> None:
    band = SpecBand.model_validate({"when": {"frequency": {"low": 1, "high": 10, "unit": "kHz"}}})
    assert band_matches(band, {"frequency": 5000})
    assert not band_matches(band, {"frequency": 5})


def test_a_synonym_and_its_standard_name_in_a_limit_band_is_an_error() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # the collision must win over the synonym warning
        with pytest.raises(ValidationError, match="two `when:` keys name the same dimension"):
            _limit({"when": {"temp": 1, "temperature": 2}, "low": 1, "high": 2})
        with pytest.raises(ValidationError, match="two `when:` keys name the same dimension"):
            SpecBand.model_validate({"when": {"temp": 1, "temperature": 2}})


def test_a_shared_edge_names_the_point_and_suggests_gelt() -> None:
    with pytest.raises(ValidationError) as info:
        _char(
            _row({"temperature": {"low": 0, "high": 25}}),
            _row({"temperature": {"low": 25, "high": 85}}),
        )
    text = str(info.value)
    assert "temperature = 25" in text
    assert "comparator: GELT" in text
    assert "bands[0]" in text
    assert "every condition" not in text


def test_a_partial_overlap_names_the_region() -> None:
    with pytest.raises(ValidationError) as info:
        _char(
            _row({"temperature": {"low": 0, "high": 30}}),
            _row({"temperature": {"low": 20, "high": 85}}),
        )
    assert "temperature between 20 and 30" in str(info.value)


def test_rows_on_different_names_say_so() -> None:
    with pytest.raises(ValidationError) as info:
        _char(
            _row({"temperature": {"low": 0, "high": 30}}),
            _row({"load": {"low": 0, "high": 1}}),
        )
    text = str(info.value)
    assert "different conditions" in text
    assert "temperature" in text
    assert "load" in text
    assert "every condition" not in text


def test_a_near_miss_name_gives_one_warning_and_loads() -> None:
    with pytest.warns(ConfigWarning, match="close to the shipped name") as record:
        char = _char({"when": {"tempurature": 25}, "value": 1})
    assert len(record) == 1
    assert list(char.bands[0].when) == ["tempurature"]
