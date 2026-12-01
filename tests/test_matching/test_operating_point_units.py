"""Matching reads a requirement's operating point in the standard units the bands use (L2-10a).

A band's ``when:`` is compared in each dimension's standard unit, so the operating point
built from a requirement (in whatever unit it states) is converted the same way.
"""

from __future__ import annotations

from testerkit.matching.service import _build_operating_point, get_spec_at
from testerkit.models.capability import (
    Condition,
    InstrumentCapability,
    RangeSpec,
    Signal,
    SpecBand,
)
from testerkit.models.enums import Direction, MeasurementFunction


def _instrument() -> InstrumentCapability:
    return InstrumentCapability(
        function=MeasurementFunction.DC_VOLTAGE,
        direction=Direction.INPUT,
        signals={
            "voltage": Signal(
                range=RangeSpec(low=0, high=10, unit="V"),
                bands=[
                    SpecBand.model_validate(
                        {"when": {"frequency": {"low": 1, "high": 10}}, "value": 1}
                    )
                ],
            )
        },
        conditions={"frequency": Condition(range=RangeSpec(low=0, high=100, unit="kHz"))},
    )


def test_a_condition_in_khz_selects_a_band_written_in_khz() -> None:
    inst = _instrument()
    # The band's `when:` inherits the sibling condition's unit (kHz): 1 .. 10 kHz.
    required_conditions = {"frequency": Condition(range=RangeSpec(low=4, high=6, unit="kHz"))}
    point = _build_operating_point({}, required_conditions)
    assert point["frequency"] == 5000  # the operating point is in Hz, the standard unit
    band = get_spec_at(inst.signals["voltage"], point)
    assert band is not None and band.value == 1


def test_a_condition_outside_the_band_in_khz_does_not_match() -> None:
    inst = _instrument()
    required_conditions = {"frequency": Condition(range=RangeSpec(low=20, high=40, unit="kHz"))}
    point = _build_operating_point({}, required_conditions)
    assert get_spec_at(inst.signals["voltage"], point) is None


def test_a_signal_value_in_millivolts_is_read_in_volts() -> None:
    point = _build_operating_point({"voltage": Signal(value=500, unit="mV")})
    assert point["voltage"] == 0.5


def test_a_condition_with_no_unit_keeps_its_number_and_a_unit_converts() -> None:
    point = _build_operating_point(
        {},
        {
            "frequency": Condition(range=RangeSpec(low=4, high=6)),
            "rail_state": Condition(range=RangeSpec(low=2, high=4, unit="mV")),
        },
    )
    assert point["frequency"] == 5
    assert point["rail_state"] == 0.003
