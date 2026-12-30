"""The unit's temperature and humidity are not the instrument's surroundings (Y399)."""

from __future__ import annotations

from typing import Any

import pytest

from testerkit.matching.service import (
    MatchResult,
    StationCapability,
    get_required_capabilities,
    match_capabilities,
)
from testerkit.models.capability import InstrumentCapability
from testerkit.models.part import PartDefinition

_CHECK = " around it; check that it stands in that range"


def _line(where: str) -> str:
    return f"dmm dc_voltage_input voltage: the instrument's data holds at {where}{_CHECK}"


def _span(low: float, high: float, unit: str) -> dict[str, Any]:
    return {"low": low, "high": high, "unit": unit}


def _t(low: float, high: float) -> dict[str, Any]:
    return {"temperature": _span(low, high, "degC")}


def _rh(low: float, high: float) -> dict[str, Any]:
    return {"humidity": _span(low, high, "%RH")}


def _hz(low: float, high: float) -> dict[str, Any]:
    return {"frequency": _span(low, high, "Hz")}


def _volts(high: float) -> dict[str, Any]:
    return _span(0, high, "V")


def _part(*bands: dict[str, Any], **characteristic: Any) -> PartDefinition:
    base = {"function": "dc_voltage", "direction": "output", "unit": "V", "pin": "V"}
    return PartDefinition.model_validate(
        {"id": "p", "characteristics": {"v": base | {"bands": list(bands)} | characteristic}}
    )


def _meter(*bands: dict[str, Any], **capability: Any) -> StationCapability:
    signal: dict[str, Any] = (
        {"unit": "V", "bands": list(bands)} if bands else {"range": _volts(1000)}
    )
    data = {"function": "dc_voltage", "direction": "input", "signals": {"voltage": signal}}
    return StationCapability(
        capability=InstrumentCapability.model_validate(data | capability),
        instrument_type="dmm",
        role="dmm",
    )


def _match(part: PartDefinition, meter: StationCapability) -> MatchResult:
    return match_capabilities(get_required_capabilities(part), [meter])


@pytest.mark.parametrize(
    "bands",
    [
        [{"nominal": 5, "when": {"temperature": 85}}],
        [{"nominal": 5, "when": {"temperature": 25}}],
        [{"nominal": 5}],
        [{"nominal": 5, "when": {"temperature": t}} for t in (-40, 25, 85)],
    ],
    ids=["unit-hot", "unit-at-25", "unit-unsaid", "several-bands"],
)
def test_the_units_temperature_is_not_compared_with_the_room(bands: list[dict]) -> None:
    result = _match(_part(*bands), _meter({"when": _t(18, 28), "range": _volts(1000)}))

    assert result.compatible
    assert result.problems == []
    assert result.unchecked == [_line("temperature 18 to 28 degC")]


def test_the_units_humidity_is_not_compared_either() -> None:
    part = _part({"nominal": 5, "when": {"humidity": 95}})

    result = _match(part, _meter({"when": _rh(20, 60), "range": _volts(10)}))

    assert result.compatible
    assert result.unchecked == [_line("humidity 20 to 60 %RH")]


def test_the_surroundings_in_the_capability_s_conditions_count_too() -> None:
    meter = _meter(conditions={"temperature": {"range": _span(0, 40, "degC"), "default": 23}})

    result = _match(_part({"nominal": 5, "when": {"temperature": 85}}), meter)

    assert result.compatible
    assert result.unchecked == [_line("temperature 0 to 40 degC")]


_TWO_ROOMS = [
    {"when": _t(18, 28), "range": _volts(1000)},
    {"when": _t(0, 50), "range": _volts(100)},
]


@pytest.mark.parametrize("bands", [_TWO_ROOMS, _TWO_ROOMS[::-1]], ids=["as-written", "reversed"])
def test_of_the_temperature_ranges_that_cover_the_widest_is_named(bands: list[dict]) -> None:
    assert _match(_part({"nominal": 50}), _meter(*bands)).unchecked == [
        _line("temperature 0 to 50 degC")
    ]
    high = _match(_part({"nominal": 500}), _meter(*bands))
    assert high.compatible
    assert high.unchecked == [_line("temperature 18 to 28 degC")]


def test_one_temperature_range_serves_every_point_of_a_signal() -> None:
    part = _part({"nominal": 50}, {"nominal": 500, "when": {"load": 1}})

    result = _match(part, _meter(*_TWO_ROOMS))

    lines = [text for text in result.unchecked if _CHECK in text]
    assert lines == [_line("temperature 18 to 28 degC")]


def test_bands_of_two_temperature_ranges_are_not_mixed() -> None:
    meter = _meter(
        {"when": _t(18, 28) | _hz(0, 100)},
        {"when": _t(0, 50) | _hz(101, 1000)},
        conditions={"frequency": {"range": _span(0, 1000, "Hz")}},
    )

    result = _match(
        _part({"nominal": 5}, conditions={"frequency": {"range": _hz(50, 500)["frequency"]}}), meter
    )

    assert result.compatible
    assert len(result.problems) == 1
    assert "no band covers this point" in result.problems[0]
    assert "temperature" not in result.problems[0]


def test_what_no_temperature_range_covers_is_named_by_the_real_gap() -> None:
    meter = _meter(
        {"when": _t(18, 28) | _hz(0, 100), "range": _volts(1000)},
        {"when": _t(0, 50) | _hz(101, 1000), "range": _volts(100)},
        conditions={"frequency": {"range": _span(0, 1000, "Hz")}},
    )
    part = _part(
        {"nominal": 5000, "when": {"temperature": 85}},
        conditions={"frequency": {"range": _span(500, 500, "Hz")}},
    )

    result = _match(part, meter)

    assert not result.compatible
    assert any("voltage=5000" in text for text in result.problems)
    assert all("temperature" not in text for text in result.problems)


def test_temperature_and_humidity_are_one_combination_of_both() -> None:
    meter = _meter(
        {"when": _t(18, 28) | _rh(0, 60), "range": _volts(1000)},
        {"when": _t(0, 50) | _rh(0, 80), "range": _volts(100)},
    )

    result = _match(_part({"nominal": 500}), meter)

    assert result.compatible
    assert result.unchecked == [_line("temperature 18 to 28 degC and humidity 0 to 60 %RH")]


def test_a_temperature_the_instrument_sets_is_compared() -> None:
    meter = _meter(controls={"temperature": {"range": _span(0, 40, "degC")}})

    result = _match(_part({"nominal": 5, "when": {"temperature": 85}}), meter)

    assert not result.compatible
    assert "not covered at temperature=85" in result.problems[0]


def test_a_temperature_that_is_measured_is_compared() -> None:
    part = PartDefinition.model_validate(
        {
            "id": "p",
            "characteristics": {
                "hot": {
                    "function": "temperature",
                    "direction": "output",
                    "unit": "degC",
                    "pin": "T",
                    "bands": [{"nominal": 500}],
                }
            },
        }
    )
    thermometer = StationCapability(
        capability=InstrumentCapability.model_validate(
            {
                "function": "temperature",
                "direction": "input",
                "signals": {"temperature": {"range": _span(-40, 125, "degC")}},
            }
        ),
        instrument_type="daq",
        role="daq",
    )

    assert not _match(part, thermometer).compatible


@pytest.mark.parametrize("name", ["ambient_temperature", "Temperature", "relative_humidity"])
def test_another_name_is_compared_as_any_condition(name: str) -> None:
    band = {"when": {name: {"low": 18, "high": 28}}, "range": _volts(1000)}

    result = _match(_part({"nominal": 5, "when": {name: 85}}), _meter(band))

    assert not result.compatible
