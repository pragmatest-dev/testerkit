"""Why a characteristic is missing, and when one meter needs no note (Y313)."""

from __future__ import annotations

from typing import Any

import pytest

from testerkit.config_errors import ConfigError
from testerkit.execution.phase_policy import PolicyInForce, enforce_band_coverage
from testerkit.matching.service import (
    MatchResult,
    StationCapability,
    describe_requirement,
    get_required_capabilities,
    match_capabilities,
)
from testerkit.models.capability import InstrumentCapability
from testerkit.models.part import PartDefinition


def _part(**characteristics: dict[str, Any]) -> PartDefinition:
    base = {"function": "dc_voltage", "direction": "output", "unit": "V", "pin": "A"}
    return PartDefinition.model_validate(
        {
            "id": "p",
            "pins": {
                "A": {"designator": "J1", "net": "VOUT"},
                "B": {"designator": "J2", "net": "VIN"},
            },
            "characteristics": {n: base | c for n, c in characteristics.items()},
        }
    )


def _meter(**signal: Any) -> StationCapability:
    return StationCapability(
        capability=InstrumentCapability.model_validate(
            {
                "function": "dc_voltage",
                "direction": "input",
                "signals": {"voltage": {"unit": "V", **signal}},
                "conditions": {"frequency": {"range": {"low": 0, "high": 1000, "unit": "Hz"}}},
            }
        ),
        instrument_type="dmm",
        role="dmm",
    )


def _match(part: PartDefinition, *meters: StationCapability) -> MatchResult:
    return match_capabilities(get_required_capabilities(part), list(meters))


_FAST = {"bands": [{"nominal": 5, "when": {"frequency": 5000}}]}


@pytest.mark.parametrize(
    "signal",
    [
        {"range": {"low": 0, "high": 10, "unit": "V"}},
        {"bands": [{"when": {"frequency": {"low": 50, "high": 60}}}]},
    ],
    ids=["with-a-general-range", "with-bands-only"],
)
def test_a_point_outside_the_stated_conditions_stops_require_band_coverage(signal: dict) -> None:
    result = _match(_part(v=_FAST), _meter(**signal))

    assert not result.compatible
    assert result.problems == [
        "dmm dc_voltage_input voltage: not covered at frequency=5000; "
        "the instrument states frequency 0 to 1000"
    ]
    with pytest.raises(ConfigError, match="not covered at frequency=5000"):
        enforce_band_coverage(result, PolicyInForce(name="require_band_coverage"))


def test_no_reason_when_another_instrument_covers_the_point() -> None:
    low = _meter(range={"low": 0, "high": 10, "unit": "V"})
    high = StationCapability(
        capability=InstrumentCapability.model_validate(
            {"function": "dc_voltage", "direction": "input", "signals": {"voltage": {}}}
        ),
        instrument_type="dmm",
        role="other",
    )

    assert _match(_part(v=_FAST), low, high).problems == []


@pytest.mark.parametrize(
    ("characteristic", "text"),
    [
        ({"bands": [{"nominal": 500}]}, "dc_voltage output, 500 V"),
        (
            {"bands": [{"low": 3.2, "high": 3.6, "when": {"temperature": 85}}, {"high": 0.025}]},
            "dc_voltage output, 3.2 V to 3.6 V at temperature 85; up to 25 mV",
        ),
        (
            {
                "bands": [{"nominal": 1}],
                "conditions": {"frequency": {"range": {"low": 5000, "high": 9000, "unit": "Hz"}}},
            },
            "dc_voltage output, 1 V at frequency 5 kHz to 9 kHz",
        ),
    ],
)
def test_a_characteristic_in_bands_is_named_by_its_values(characteristic: dict, text: str) -> None:
    (requirement,) = get_required_capabilities(_part(v=characteristic))

    assert describe_requirement(requirement) == text


_RAIL = {"bands": [{"nominal": 5}]}


@pytest.mark.parametrize("second", [{}, {"pin": None, "net": "VOUT"}], ids=["pin", "net"])
def test_characteristics_on_one_pin_need_no_note(second: dict) -> None:
    result = _match(_part(a=_RAIL, b=_RAIL | second), _meter())

    assert result.compatible
    assert result.notes == []


def test_the_note_names_one_characteristic_for_each_pin() -> None:
    result = _match(_part(a=_RAIL, b=_RAIL, c=_RAIL | {"pin": "B"}), _meter())

    assert result.notes == [
        "dmm serves a and c; the station has no switch, so someone has to move the probe "
        "during the test"
    ]
