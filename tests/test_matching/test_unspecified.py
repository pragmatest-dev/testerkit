"""Matching compares ranges in standard units and reports a band gap as unspecified (L5-4)."""

from __future__ import annotations

from testerkit.matching.service import (
    CapabilityRequirement,
    StationCapability,
    capability_satisfies,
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
    return StationCapability(capability=cap, instrument_type="dmm", role="dmm")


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


def test_a_point_lacking_a_band_condition_is_unchecked_not_a_gap() -> None:
    requirement = _requirement(
        Signal(value=5, unit="V"),
        {"freq": Condition(range=RangeSpec(low=75, high=75, unit="Hz"))},
    )

    result = match_capabilities([requirement], [_banded(top_range=False)])

    assert result.unchecked == [
        "dmm dc_voltage_input voltage: can't check: the instrument's bands use `frequency`; "
        "the part gives `freq`, `voltage`"
    ]
    assert result.problems == []


def test_a_part_giving_no_names_says_nothing() -> None:
    result = match_capabilities([_requirement(Signal())], [_banded(top_range=False)])

    assert len(result.unchecked) == 1
    assert result.unchecked[0].endswith("the part gives nothing")
    assert result.problems == []


def test_a_point_outside_every_band_is_a_gap() -> None:
    result = match_capabilities([_at_frequency(75)], [_banded(top_range=False)])

    assert len(result.problems) == 1
    assert result.problems[0].startswith("dmm dc_voltage_input voltage: unspecified at ")
    assert result.unchecked == []
