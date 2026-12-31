"""What counts in one comparison: the part's other signals, units wherever they are written,
the instrument's defaults, the best choice of channels, and the amount of work (Y313)."""

from __future__ import annotations

import itertools
from typing import Any

import pytest

from testerkit.matching import service
from testerkit.matching.service import (
    MatchResult,
    StationCapability,
    get_required_capabilities,
    match_capabilities,
)
from testerkit.models import names_and_units
from testerkit.models.capability import InstrumentCapability
from testerkit.models.part import PartDefinition


def _part(function: str = "dc_voltage", /, **characteristics: dict[str, Any]) -> PartDefinition:
    base = {"function": function, "direction": "output", "pin": "A"}
    return PartDefinition.model_validate(
        {
            "id": "p",
            "pins": {"A": {"designator": "J1", "net": "VOUT"}},
            "characteristics": {n: base | c for n, c in characteristics.items()},
        }
    )


def _capability(
    function: str = "dc_voltage", direction: str = "input", channel: str | None = None, **body: Any
) -> StationCapability:
    return StationCapability(
        capability=InstrumentCapability.model_validate(
            {"function": function, "direction": direction, **body}
        ),
        instrument_type="x",
        role="x",
        channel=channel,
    )


def _match(part: PartDefinition, *capabilities: StationCapability) -> MatchResult:
    return match_capabilities(get_required_capabilities(part), list(capabilities))


def _hz(low: float, high: float, unit: str = "Hz") -> dict[str, Any]:
    return {"range": {"low": low, "high": high, "unit": unit}}


_LOW_AT_HIGH_FREQUENCY = {"when": {"frequency": _hz(10, 100, "kHz")["range"]}} | {
    "range": {"low": 0, "high": 10, "unit": "V"}
}


@pytest.mark.parametrize(
    "general", [{"range": {"low": 0, "high": 600, "unit": "V"}}, {}], ids=["with-range", "without"]
)
def test_the_part_s_other_signals_choose_the_band(general: dict) -> None:
    part = _part(
        "ac_voltage",
        v={"signals": {"voltage": {"value": 500, "unit": "V"}, "frequency": {"value": 5e4}}},
    )
    meter = _capability(
        "ac_voltage",
        signals={
            "voltage": general | {"bands": [_LOW_AT_HIGH_FREQUENCY]},
            "frequency": _hz(0, 100, "kHz"),
        },
    )

    result = _match(part, meter)

    assert not result.compatible
    assert not any("the part gives" in text for text in result.unchecked)


@pytest.mark.parametrize(
    ("part_condition", "meter_condition", "compatible"),
    [
        ({"options": [1, 10], "unit": "kHz"}, _hz(0, 5, "kHz"), False),
        ({"options": [1], "unit": "kHz"}, _hz(100, 5000), True),
        (_hz(1, 10, "kHz"), {"options": [1, 10], "unit": "kHz"}, True),
        ({"options": [5], "unit": "kHz"}, {"unit": "kHz", "range": {"low": 0, "high": 10}}, True),
        ({"unit": "kHz", "range": {"low": 5, "high": 5}}, _hz(0, 4000), False),
    ],
)
def test_a_unit_beside_options_or_a_range_counts(
    part_condition: dict, meter_condition: dict, compatible: bool
) -> None:
    part = _part(
        v={"signals": {"voltage": {"value": 1}}, "conditions": {"frequency": part_condition}}
    )
    meter = _capability(
        signals={"voltage": _hz(0, 10, "V")}, conditions={"frequency": meter_condition}
    )

    assert _match(part, meter).compatible is compatible


@pytest.mark.parametrize(
    "signal",
    [
        {"unit": "mV", "range": {"low": 0, "high": 300}},
        {"unit": "mV", "bands": [{"range": {"low": 0, "high": 300}}]},
        {"bands": [{"unit": "mV", "range": {"low": 0, "high": 300}}]},
        {"unit": "mV", "value": 300},
    ],
    ids=["range", "band-under-signal-unit", "band-unit", "fixed-value"],
)
def test_a_unit_beside_an_instrument_s_values_counts(signal: dict) -> None:
    part = _part(v={"signals": {"voltage": {"value": 3.3, "unit": "V"}}})

    assert not _match(part, _capability(signals={"voltage": signal})).compatible


def test_a_band_condition_takes_the_unit_written_beside_its_sibling() -> None:
    meter = _capability(
        signals={"voltage": {"bands": [{"when": {"frequency": {"low": 1, "high": 2}}}]}},
        conditions={"frequency": {"unit": "kHz", "range": {"low": 0, "high": 10}}},
    )
    part = _part(
        v={"signals": {"voltage": {"value": 1}}, "conditions": {"frequency": _hz(1500, 1500)}}
    )

    result = _match(part, meter)

    assert result.compatible
    assert result.problems == []


@pytest.mark.parametrize("default", [60, None], ids=["stated", "none"])
def test_the_instrument_s_default_counts_when_the_part_states_none(default: int | None) -> None:
    meter = _capability(
        signals={"voltage": {"bands": [{"when": {"frequency": _hz(40, 70)["range"]}}]}},
        conditions={"frequency": _hz(0, 1000) | ({"default": default} if default else {})},
    )

    result = _match(_part(v={"signals": {"voltage": {"value": 1}}}), meter)

    assert (result.unchecked == []) is (default is not None)


def _source(channel: str, *covered: tuple[float, float]) -> StationCapability:
    bands = [{"when": {"frequency": _hz(low, high)["range"]}} for low, high in covered]
    return _capability(
        direction="output",
        channel=channel,
        signals={"voltage": {"bands": bands}},
        conditions={"frequency": _hz(1, 10_000)},
    )


@pytest.mark.parametrize(("slow", "fast"), [("a", "b"), ("b", "a")])
def test_the_choice_of_channels_avoids_a_gap_under_any_names(slow: str, fast: str) -> None:
    def drive(frequency: float) -> dict[str, Any]:
        return {
            "direction": "input",
            "signals": {"voltage": {"value": 1}},
            "conditions": {"frequency": _hz(frequency, frequency)},
        }

    part = _part(**{slow: drive(50), fast: drive(5000)})
    sources = [_source("1", (1, 10_000)), _source("2", (1, 40), (100, 10_000))]

    for order in itertools.permutations(sources):
        result = _match(part, *order)
        assert result.compatible
        assert result.problems == []


def test_the_work_does_not_grow_with_the_product_of_the_band_edges(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = {"_cells": 0, "_compare": 0, "find_project_root": 0}

    def counted(module: Any, name: str) -> None:
        real = getattr(module, name)

        def count(*args: Any) -> Any:
            calls[name] += 1
            return real(*args)

        monkeypatch.setattr(module, name, count)

    axes = ["frequency", "load", "temperature"]
    steps = [(0, 10), (20, 30), (40, 50)]
    bands = [
        {"when": {name: {"low": low, "high": high} for name, (low, high) in zip(axes, box)}}
        for box in itertools.product(steps, repeat=3)
    ]
    whole = {"range": {"low": 0, "high": 50}}
    meter = _capability(
        signals={"voltage": {"range": {"low": 0, "high": 10, "unit": "V"}, "bands": bands}},
        conditions={name: whole for name in axes},
    )
    # One capability on four channels, as an instrument file gives it.
    meters = [meter.model_copy(update={"channel": str(n)}) for n in range(4)]
    part = _part(
        **{
            f"v{n}": {"signals": {"voltage": {"value": 1}}, "conditions": {a: whole for a in axes}}
            for n in range(20)
        }
    )
    counted(service, "_cells")
    counted(service, "_compare")
    counted(names_and_units, "find_project_root")
    monkeypatch.delenv(names_and_units.PROJECT_FOLDER_ENV, raising=False)

    assert _match(part, *meters).compatible
    assert calls["_compare"] == 20
    assert calls["find_project_root"] <= 1
    # 20 characteristics; the product of the samples of three axes would be thousands each.
    assert calls["_cells"] < 20 * 200


_TWO_SIDED = {"GELE": (True, True), "GELT": (True, False), "GTLE": (False, True)}
_TWO_SIDED["GTLT"] = (False, False)
_ONE_SIDED = {
    "LE": ("high", True),
    "LT": ("high", False),
    "GE": ("low", True),
    "GT": ("low", False),
}


def _bounded(comparator: str, low: float = 0, high: float = 10) -> dict[str, Any]:
    ends = {"low": low, "high": high}
    if comparator in _ONE_SIDED:
        side = _ONE_SIDED[comparator][0]
        ends = {side: ends[side]}
    return ends | {"comparator": comparator, "unit": "V"}


def _ends() -> list[tuple[str, int, bool]]:
    """Every comparator at each end it states, and whether that end belongs to it."""
    found = [
        (name, end, kept) for name, keeps in _TWO_SIDED.items() for end, kept in zip((0, 10), keeps)
    ]
    return found + [
        (name, 10 if side == "high" else 0, kept) for name, (side, kept) in _ONE_SIDED.items()
    ]


def _meter_of(where: str, range_: dict[str, Any]) -> StationCapability:
    signal = {"voltage": {"range": range_}}
    if where == "signal":
        return _capability(signals=signal)
    return _capability(
        signals={"voltage": {"range": {"low": -100, "high": 100, "unit": "V"}}},
        conditions={"bias": {"range": range_}},
    )


def _asking(where: str, spec: dict[str, Any]) -> PartDefinition:
    if where == "signal":
        return _part(v={"signals": {"voltage": spec}})
    condition = (
        spec if "range" in spec else {"range": {"low": spec["value"], "high": spec["value"]}}
    )
    return _part(v={"signals": {"voltage": {"value": 1}}, "conditions": {"bias": condition}})


@pytest.mark.parametrize("where", ["signal", "condition"])
@pytest.mark.parametrize(("comparator", "end", "kept"), _ends())
def test_an_end_the_instrument_leaves_out_is_not_covered(
    comparator: str, end: int, kept: bool, where: str
) -> None:
    meter = _meter_of(where, _bounded(comparator))
    spec = {"value": end, "unit": "V"} if where == "signal" else {"value": end}

    assert _match(_asking(where, spec), meter).compatible is kept


@pytest.mark.parametrize("where", ["signal", "condition"])
@pytest.mark.parametrize("instrument", [*_TWO_SIDED])
@pytest.mark.parametrize("part", [*_TWO_SIDED])
def test_a_part_range_that_leaves_out_an_end_needs_no_cover_there(
    part: str, instrument: str, where: str
) -> None:
    covered = all(has or not asks for asks, has in zip(_TWO_SIDED[part], _TWO_SIDED[instrument]))

    result = _match(
        _asking(where, {"range": _bounded(part)}), _meter_of(where, _bounded(instrument))
    )

    assert result.compatible is covered


_SAME_SIDE = [
    (part, instrument)
    for part, (side, _) in _ONE_SIDED.items()
    for instrument, (other, _) in _ONE_SIDED.items()
    if side == other
]


@pytest.mark.parametrize("where", ["signal", "condition"])
@pytest.mark.parametrize(("part", "instrument"), _SAME_SIDE)
def test_one_sided_ranges_compare_their_end(part: str, instrument: str, where: str) -> None:
    covered = _ONE_SIDED[instrument][1] or not _ONE_SIDED[part][1]

    result = _match(
        _asking(where, {"range": _bounded(part)}), _meter_of(where, _bounded(instrument))
    )

    assert result.compatible is covered


@pytest.mark.parametrize(("upper", "gap"), [("GELE", False), ("GTLE", True)])
def test_an_edge_that_no_band_holds_is_a_gap(upper: str, gap: bool) -> None:
    bands = [
        {"when": {"frequency": {"low": 0, "high": 8, "comparator": "GELT"}}},
        {"when": {"frequency": {"low": 8, "high": 20, "comparator": upper}}},
    ]
    meter = _capability(signals={"voltage": {"bands": bands}}, conditions={"frequency": _hz(0, 20)})
    part = _part(v={"signals": {"voltage": {"value": 1}}, "conditions": {"frequency": _hz(0, 20)}})

    problems = _match(part, meter).problems

    assert bool(problems) is gap
    assert all("frequency=8;" in text for text in problems)


def test_the_reason_names_the_excluded_end() -> None:
    meter = _meter_of("condition", _bounded("GELT"))

    result = _match(_asking("condition", {"value": 10}), meter)

    assert result.problems == [
        "x dc_voltage_input voltage: not covered at bias=10; "
        "the instrument states bias 0 to below 10"
    ]
