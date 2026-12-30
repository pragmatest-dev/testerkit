"""One meter for several readings, whole ranges, and a choice that ignores file order (Y313)."""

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

_MOVE = "; the station has no switch, so someone has to move the probe during the test"


def _part(**characteristics: dict[str, Any]) -> PartDefinition:
    base = {"function": "dc_voltage", "direction": "output", "unit": "V", "pin": "V"}
    return PartDefinition.model_validate(
        {
            "id": "p",
            "pins": {"V": {"designator": "J1"}, "W": {"designator": "J2"}},
            "characteristics": {n: base | c for n, c in characteristics.items()},
        }
    )


def _volts(high: float, low: float = 0) -> dict[str, Any]:
    return {"signals": {"voltage": {"range": {"low": low, "high": high, "unit": "V"}}}}


def _instrument(
    role: str,
    high: float = 1000,
    direction: str = "input",
    channel: str | None = None,
    **capability: Any,
) -> StationCapability:
    data = {
        "function": "dc_voltage",
        "direction": direction,
        "signals": {"voltage": {"range": {"low": 0, "high": high, "unit": "V"}}},
    }
    return StationCapability(
        capability=InstrumentCapability.model_validate(data | capability),
        instrument_type="dmm",
        role=role,
        channel=channel,
    )


def _match(part: PartDefinition, *instruments: StationCapability, switches=()) -> MatchResult:
    return match_capabilities(get_required_capabilities(part), list(instruments), switches)


def _served(result: MatchResult) -> dict[str, str | None]:
    return {
        m.requirement.characteristic_name: m.matched_by.role if m.matched_by else None
        for m in result.matches
    }


# -- the values and ranges of a part's bands (#138) ---------------------------


@pytest.mark.parametrize("characteristic", [{"bands": [{"nominal": 500}]}, _volts(500)])
def test_a_value_is_compared_however_the_part_writes_it(characteristic: dict) -> None:
    assert not _match(_part(v=characteristic), _instrument("small", 10)).compatible
    assert _match(_part(v=characteristic), _instrument("large", 1000)).compatible


def test_low_and_high_of_a_band_go_before_its_nominal_and_typical_is_never_compared() -> None:
    ten_volt = _instrument("dmm", 10)

    assert not _match(
        _part(v={"bands": [{"low": 3, "nominal": 5, "high": 12}]}), ten_volt
    ).compatible
    assert _match(_part(v={"bands": [{"nominal": 5, "typical": 500}]}), ten_volt).compatible
    assert _match(_part(v={"bands": [{"typical": 500}]}), ten_volt).compatible


@pytest.mark.parametrize(
    ("signals", "count"),
    [({}, "no signal"), ({"v1": {"unit": "V"}, "v2": {"unit": "V"}}, "several signals")],
)
def test_a_band_with_no_signal_to_compare_with_is_unchecked(signals: dict, count: str) -> None:
    meter = _instrument("dmm", signals=signals)

    result = _match(_part(v={"bands": [{"nominal": 500}]}), meter)

    assert result.compatible
    assert result.unchecked == [
        "dmm dc_voltage_input: can't check: the part's bands are in V; "
        f"the instrument has {count} of that quantity"
    ]


# -- whole ranges -------------------------------------------------------------


def test_a_range_that_only_partly_fits_is_not_covered() -> None:
    assert not _match(_part(v=_volts(1900)), _instrument("dmm", 1000)).compatible


def _ripple(low: float, high: float) -> PartDefinition:
    hz = {"range": {"low": low, "high": high, "unit": "Hz"}}
    return _part(v={"bands": [{"nominal": 1}], "conditions": {"frequency": hz}})


def _up_to_1_khz() -> StationCapability:
    hz = {"range": {"low": 0, "high": 1000, "unit": "Hz"}}
    return _instrument("dmm", conditions={"frequency": hz})


def test_a_condition_outside_what_the_instrument_states_is_not_covered() -> None:
    assert not _match(_ripple(5000, 9000), _up_to_1_khz()).compatible
    assert not _match(_ripple(500, 1500), _up_to_1_khz()).compatible
    assert _match(_ripple(100, 900), _up_to_1_khz()).compatible


def test_a_hole_between_bands_inside_a_needed_range_is_a_problem() -> None:
    bands = [
        {"when": {"frequency": {"low": low, "high": high, "unit": "Hz"}}}
        for low, high in ((10, 100), (200, 1000))
    ]
    meter = _instrument("dmm", signals={"voltage": {"unit": "V", "bands": bands}})

    result = _match(_ripple(50, 500), meter)

    assert result.compatible
    assert result.problems == [
        "dmm dc_voltage_input voltage: unspecified at voltage=1, frequency=150; "
        "no band covers this point"
    ]
    assert _match(_ripple(20, 90), meter).problems == []


def test_a_condition_the_instrument_does_not_have_is_unchecked() -> None:
    part = _part(v={"bands": [{"when": {"load": 0.5}, "nominal": 5}]})

    result = _match(part, _instrument("dmm"))

    assert result.compatible
    assert result.unchecked == [
        "dmm dc_voltage_input voltage: can't check: the part gives `load`; "
        "the instrument states nothing about it"
    ]


# -- one meter, several readings (#162) ---------------------------------------


@pytest.mark.parametrize(
    ("switches", "how"),
    [([], _MOVE), (["scanner"], " through a switch; the station has scanner")],
)
def test_one_meter_serves_two_rails_and_says_how(switches: list[str], how: str) -> None:
    part = _part(rail_3v3=_volts(3.3), rail_5v=_volts(5) | {"pin": "W"})

    result = _match(part, _instrument("dmm"), switches=switches)

    assert result.compatible
    assert result.notes == ["dmm serves rail_3v3 and rail_5v" + how]


def test_two_meters_are_both_used_before_one_is_shared() -> None:
    part = _part(a=_volts(5), b=_volts(5))

    result = _match(part, _instrument("dmm_2"), _instrument("dmm_1"))

    assert _served(result) == {"a": "dmm_1", "b": "dmm_2"}
    assert result.notes == []


def test_a_supply_channel_serves_one_input() -> None:
    part = _part(vin_a=_volts(5) | {"direction": "input"}, vin_b=_volts(5) | {"direction": "input"})

    result = _match(part, _instrument("psu", direction="output", channel="1"))

    assert _served(result) == {"vin_a": "psu", "vin_b": None}


def test_a_channel_that_sources_does_not_also_measure() -> None:
    part = _part(rail=_volts(3.3), vin=_volts(5) | {"direction": "input"})
    source = _instrument("smu", direction="output", channel="1")
    sense = _instrument("smu", channel="1")

    assert not _match(part, source, sense).compatible


_FILES = [
    _instrument("small", 10),
    _instrument("large", 1000),
    _instrument("psu", 30, channel="1", readback=True),
    _instrument("psu", 30, direction="output", channel="1"),
]


@pytest.mark.parametrize("instruments", [_FILES, _FILES[::-1]], ids=["as-written", "reversed"])
@pytest.mark.parametrize("names", [("a", "b", "vin"), ("vin", "b", "a")])
def test_the_order_in_the_files_does_not_change_the_result(
    instruments: list[StationCapability], names: tuple[str, ...]
) -> None:
    written = {"a": _volts(5), "b": _volts(500), "vin": _volts(5) | {"direction": "input"}}

    result = _match(_part(**{n: written[n] for n in names}), *instruments)

    assert _served(result) == {"a": "small", "b": "large", "vin": "psu"}


def test_a_meter_comes_before_a_readback_and_a_readback_says_so() -> None:
    part = _part(rail=_volts(3.3))
    readback = _instrument("psu", 30, channel="1", readback=True)

    with_meter = _match(part, readback, _instrument("dmm"))
    alone = _match(part, readback)

    assert _served(with_meter) == {"rail": "dmm"}
    assert with_meter.notes == []
    assert alone.compatible
    assert alone.matches[0].matched_by is not None and alone.matches[0].matched_by.readback
    assert alone.notes == ["rail is read by the readback of psu channel 1"]
