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


def test_a_supply_channel_serves_one_pin() -> None:
    part = _part(
        vin_a=_volts(5) | {"direction": "input"},
        vin_b=_volts(5) | {"direction": "input", "pin": "W"},
    )

    result = _match(part, _instrument("psu", direction="output", channel="1"))

    assert _served(result) == {"vin_a": "psu", "vin_b": None}


def test_a_channel_that_sources_one_pin_does_not_measure_another() -> None:
    part = _part(rail=_volts(3.3) | {"pin": "W"}, vin=_volts(5) | {"direction": "input"})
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
    written = {
        "a": _volts(5),
        "b": _volts(500),
        "vin": _volts(5) | {"direction": "input"},
    }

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


# -- one channel for everything at one pin (Y397) -----------------------------


def _amps(direction: str = "input", pin: str = "V") -> dict[str, Any]:
    return {
        "function": "dc_current",
        "direction": direction,
        "unit": "A",
        "pin": pin,
        "bands": [{"nominal": 0.05}],
    }


def _supply(channel: str) -> list[StationCapability]:
    """One output of a supply: it sources voltage and current and reads both back."""
    amps = {"signals": {"current": {"range": {"low": 0, "high": 5, "unit": "A"}}}}
    return [
        _instrument("psu", 30, "output", channel),
        _instrument("psu", 30, "output", channel, function="dc_current", **amps),
        _instrument("psu", 30, "input", channel, readback=True),
        _instrument("psu", 30, "input", channel, function="dc_current", readback=True, **amps),
    ]


def _channels(result: MatchResult) -> dict[str, str | None]:
    return {
        m.requirement.characteristic_name: m.matched_by.channel if m.matched_by else None
        for m in result.matches
    }


@pytest.mark.parametrize("outputs", [["1"], ["1", "2"], ["2", "1"]])
def test_one_output_supplies_and_reads_back_everything_at_one_pin(outputs: list[str]) -> None:
    part = _part(
        vin=_volts(5) | {"direction": "input"},
        iin=_amps(),
        v_at_vin=_volts(5),
        i_at_vin=_amps("output"),
    )

    result = _match(part, *[c for output in outputs for c in _supply(output)])

    assert result.compatible
    assert _channels(result) == dict.fromkeys(("vin", "iin", "v_at_vin", "i_at_vin"), "1")


def test_two_pins_need_two_outputs() -> None:
    part = _part(vin=_volts(5) | {"direction": "input"}, iin=_amps(pin="W"))

    one = _match(part, *_supply("1"))
    two = _match(part, *_supply("1"), *_supply("2"))

    assert not one.compatible
    assert two.compatible
    assert len(set(_channels(two).values())) == 2


def test_two_voltages_asked_of_one_pin_share_the_output() -> None:
    five = _volts(5) | {"direction": "input"}
    twelve = _volts(12) | {"direction": "input"}

    result = _match(_part(vin_5v=five, vin_12v=twelve), *_supply("1"))

    assert result.compatible


def test_the_channel_that_covers_everything_at_a_pin_serves_it() -> None:
    part = _part(
        vin_low=_volts(5) | {"direction": "input"},
        vin_high=_volts(20, 20) | {"direction": "input"},
    )
    small = _instrument("psu", 6, "output", "1")
    large = _instrument("psu", 30, "output", "2")

    result = _match(part, small, large)

    assert _channels(result) == {"vin_low": "2", "vin_high": "2"}


@pytest.mark.parametrize(
    ("second", "compatible"),
    [
        ({"pin": "V_SENSE"}, True),  # the same net as V
        ({"pin": "W"}, False),
        ({"pin": None, "net": "VIN"}, True),
        ({"pin": None, "pins": ["V_SENSE"]}, True),
        ({"pin": None, "pins": ["V", "W"]}, False),
    ],
    ids=["same-net", "other-net", "by-net", "by-pins", "more-pins"],
)
def test_the_part_file_says_which_pins_are_one(second: dict, compatible: bool) -> None:
    source = _volts(5) | {"direction": "input", "unit": "V", "function": "dc_voltage"}
    part = PartDefinition.model_validate(
        {
            "id": "p",
            "pins": {
                "V": {"designator": "J1", "net": "VIN"},
                "V_SENSE": {"designator": "J3", "net": "VIN"},
                "W": {"designator": "J2", "net": "AUX"},
            },
            "characteristics": {"a": source | {"pin": "V"}, "b": source | second},
        }
    )

    assert _match(part, _instrument("psu", 30, "output", "1")).compatible is compatible


def test_a_supply_serves_its_pin_and_the_meter_reads_the_other() -> None:
    part = _part(
        vin=_volts(5) | {"direction": "input"}, iin=_amps(), rail=_volts(3.3) | {"pin": "W"}
    )

    result = _match(part, *_supply("1"), _instrument("dmm"))

    assert _served(result) == {"vin": "psu", "iin": "psu", "rail": "dmm"}
    assert _channels(result)["vin"] == _channels(result)["iin"] == "1"
    assert result.notes == []


def test_of_readings_that_must_share_a_meter_those_of_one_pin_do() -> None:
    part = _part(a=_volts(5), b=_volts(5) | {"pin": "W"}, c=_volts(5))

    result = _match(part, _instrument("dmm_2"), _instrument("dmm_1"))

    assert _served(result) == {"a": "dmm_1", "b": "dmm_2", "c": "dmm_1"}
    assert result.notes == []


@pytest.mark.parametrize("meters", [[], ["dmm"]], ids=["alone", "with-a-free-meter"])
def test_a_source_that_measures_does_both_at_one_pin(meters: list[str]) -> None:
    part = _part(rail=_volts(3.3), vin=_volts(5) | {"direction": "input"})
    source = _instrument("smu", direction="output", channel="1")
    sense = _instrument("smu", channel="1")

    result = _match(part, source, sense, *[_instrument(role) for role in meters])

    assert _served(result) == {"rail": "smu", "vin": "smu"}
