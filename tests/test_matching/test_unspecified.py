"""Matching compares ranges in standard units and reports a band gap as unspecified (L5-4)."""

from __future__ import annotations

import warnings

import pytest

from testerkit.config_errors import ConfigError, ConfigWarning
from testerkit.matching.service import (
    CapabilityRequirement,
    StationCapability,
    capability_satisfies,
    enforce_band_gaps,
    match_capabilities,
)
from testerkit.models.capability import (
    Condition,
    InstrumentCapability,
    RangeSpec,
    Signal,
    SpecBand,
)
from testerkit.models.enums import Direction, MeasurementFunction
from testerkit.models.part import PartCharacteristic


def _station_cap(signal: Signal, **kwargs) -> StationCapability:
    cap = InstrumentCapability(
        function=MeasurementFunction.DC_VOLTAGE,
        direction=Direction.INPUT,
        signals={"voltage": signal},
        **kwargs,
    )
    return StationCapability(capability=cap, instrument_type="dmm", instrument_name="dmm")


def _requirement(signal: Signal, conditions: dict | None = None) -> CapabilityRequirement:
    char = PartCharacteristic(
        function=MeasurementFunction.DC_VOLTAGE,
        direction=Direction.OUTPUT,
        signals={"voltage": signal},
        conditions=conditions or {},
        net="VOUT",
    )
    return CapabilityRequirement(capability=char, characteristic_name="vout")


def test_a_requirement_in_millivolts_fits_an_instrument_range_in_volts() -> None:
    station = _station_cap(Signal(range=RangeSpec(low=0, high=10, unit="V")))

    assert capability_satisfies(station, _requirement(Signal(value=500, unit="mV")))
    assert capability_satisfies(
        station, _requirement(Signal(range=RangeSpec(low=1, high=9000, unit="mV")))
    )


def test_a_requirement_in_volts_outside_an_instrument_range_in_millivolts_is_not_satisfied() -> (
    None
):
    station = _station_cap(Signal(range=RangeSpec(low=0, high=500, unit="mV")))

    assert not capability_satisfies(station, _requirement(Signal(value=1, unit="V")))
    assert capability_satisfies(station, _requirement(Signal(value=0.4, unit="V")))


_BAND = SpecBand.model_validate({"when": {"frequency": {"low": 50, "high": 60}}, "value": 1})


def _banded(top_range: bool) -> StationCapability:
    signal = Signal(
        range=RangeSpec(low=0, high=10, unit="V") if top_range else None,
        bands=[_BAND],
    )
    return _station_cap(
        signal, conditions={"frequency": Condition(range=RangeSpec(low=0, high=1000, unit="Hz"))}
    )


def _at_frequency(hz: float) -> CapabilityRequirement:
    return _requirement(
        Signal(value=5, unit="V"),
        {"frequency": Condition(range=RangeSpec(low=hz, high=hz, unit="Hz"))},
    )


def test_a_point_in_a_band_gap_with_no_fallback_is_reported_unspecified() -> None:
    result = match_capabilities([_at_frequency(75)], [_banded(top_range=False)])

    assert result.compatible
    assert len(result.problems) == 1
    assert "unspecified" in result.problems[0]
    assert "frequency=75" in result.problems[0]


def test_a_point_inside_a_band_is_not_reported() -> None:
    result = match_capabilities([_at_frequency(55)], [_banded(top_range=False)])

    assert result.problems == []


def test_a_top_level_value_is_the_fallback_so_no_gap() -> None:
    result = match_capabilities([_at_frequency(75)], [_banded(top_range=True)])

    assert result.problems == []


def test_outside_production_a_gap_is_a_warning() -> None:
    result = match_capabilities([_at_frequency(75)], [_banded(top_range=False)])

    with pytest.warns(ConfigWarning, match="unspecified"):
        enforce_band_gaps(result.problems, "development")


def test_in_production_a_gap_is_an_error() -> None:
    result = match_capabilities([_at_frequency(75)], [_banded(top_range=False)])

    with pytest.raises(ConfigError, match="unspecified"):
        enforce_band_gaps(result.problems, "production")


def test_no_gap_is_silent_in_every_phase() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        enforce_band_gaps([], "production")
        enforce_band_gaps([], "development")
