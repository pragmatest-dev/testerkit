"""Faults an independent review found in the limit checks."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from testerkit.cli.validate import validate_project
from testerkit.config_errors import ConfigError
from testerkit.execution.limits import check_limit_can_judge, derive_limit
from testerkit.execution.sidecar import resolve_limit_config
from testerkit.models.enums import Comparator
from testerkit.models.part import PartCharacteristic
from testerkit.models.test_config import Limit, MeasurementLimitConfig, PromptConfig
from testerkit.store import (
    dump_yaml,
    load_catalog_entry,
    load_part,
    load_profile,
    read_yaml,
)


def _judge(entry: dict[str, Any], **params: Any) -> Limit:
    cfg = MeasurementLimitConfig.model_validate(entry)
    limit = resolve_limit_config(cfg, spec_ctx=None, params=params or {"t": 85})
    assert limit is not None
    return limit


@pytest.mark.parametrize("comparator", ["GELE", "GELT", "GTLE", "GTLT"])
def test_a_nominal_only_band_under_a_range_comparator_never_passes_all(comparator: str) -> None:
    entry = {"low": 1, "high": 5, "comparator": comparator}
    limit = _judge(entry | {"bands": [{"when": {"t": 85}, "nominal": 3}]})
    assert 99.0 not in limit


@pytest.mark.parametrize("comparator", ["GELE", "GELT"])
def test_a_nominal_only_band_with_nothing_above_is_refused(comparator: str) -> None:
    with pytest.raises(ValueError, match="nominal"):
        MeasurementLimitConfig.model_validate(
            {"comparator": comparator, "bands": [{"when": {"t": 85}, "nominal": 3}]}
        )


def test_le_beside_bands_keeps_its_end_in_a_nominal_band() -> None:
    entry = {"high": 5, "comparator": "LE", "bands": [{"when": {"t": 85}, "nominal": 3}]}
    assert 99.0 not in _judge(entry)


def test_a_band_end_the_comparator_does_not_read_is_a_load_error() -> None:
    with pytest.raises(ValueError, match="uses only 'high'"):
        MeasurementLimitConfig.model_validate(
            {"high": 5, "comparator": "LE", "bands": [{"when": {"t": 85}, "low": 1}]}
        )


def test_le_beside_bands_that_have_it_says_to_remove_it() -> None:
    with pytest.raises(ValueError, match="remove `comparator: LE` beside `bands:`"):
        MeasurementLimitConfig.model_validate(
            {"comparator": "LE", "bands": [{"high": 5, "comparator": "LE"}]}
        )


@pytest.mark.parametrize(
    "above",
    [
        {"nominal": 3.3, "tolerance_pct": 1},
        {"low": 3, "high": 4},
        {"nominal": 3.3, "tolerance_abs": 1, "guardband_abs": 0.1},
        {"low": 3, "high": 4, "guardband_pct": 10},
    ],
)
def test_an_eq_band_takes_no_window_from_above(above: dict) -> None:
    limit = _judge(above | {"bands": [{"when": {"t": 85}, "nominal": 3, "comparator": "EQ"}]})
    assert (limit.low, limit.high, limit.nominal) == (None, None, 3)
    assert 3 in limit and 3.01 not in limit


def _char(**band: Any) -> PartCharacteristic:
    return PartCharacteristic.model_validate(
        {
            "function": "dc_voltage",
            "direction": "output",
            "unit": "V",
            "pin": "VOUT",
            "bands": [band],
        }
    )


@pytest.mark.parametrize("comparator", [Comparator.EQ, Comparator.NE])
def test_eq_on_a_part_band_without_nominal_is_an_error(comparator: Comparator) -> None:
    with pytest.raises(ConfigError, match="reads `nominal`"):
        derive_limit(_char(low=3.2, high=3.4), comparator=comparator)


@pytest.mark.parametrize(
    ("entry", "field"),
    [
        ({"characteristic": "rail", "comparator": "EQ", "tolerance_pct": 1}, "tolerance_pct"),
        ({"characteristic": "rail", "comparator": "NE", "guardband_abs": 1}, "guardband_abs"),
        ({"comparator": "EQ", "tolerance_abs": 1}, "tolerance_abs"),
    ],
)
def test_a_window_beside_eq_is_refused(entry: dict, field: str) -> None:
    with pytest.raises(ValueError, match=field):
        MeasurementLimitConfig.model_validate(entry)


@pytest.mark.parametrize("comparator", [Comparator.EQ, Comparator.NE])
def test_the_call_refuses_an_end_beside_eq(comparator: Comparator) -> None:
    limit = Limit(nominal=3, low=1, comparator=comparator)
    with pytest.raises(ConfigError, match="has no effect"):
        check_limit_can_judge(limit, "the limit")


def test_a_key_that_looks_like_a_number_is_written_in_quotes(tmp_path: Path) -> None:
    data = {".5e3": 1, "1e6": {".5E+3": "x"}}
    path = tmp_path / "a.yaml"
    path.write_text(dump_yaml(data))
    assert read_yaml(path) == data


@pytest.mark.parametrize(
    "text",
    [
        "part_number: 1E05\n",
        "name: 1E05\n",
        "revision: 2e3\n",
        "pins: {1E05: {designator: J1}}\n",
    ],
)
def test_a_number_in_a_text_field_says_to_quote_it(tmp_path: Path, text: str) -> None:
    (tmp_path / "parts").mkdir()
    path = tmp_path / "parts" / "100000.0.yaml"
    path.write_text(text)
    report = validate_project(tmp_path)
    errors = "\n".join(error for result in report.files for error in result.errors)
    assert "in quotes, exactly as you wrote it" in errors
    with pytest.raises(ConfigError, match="in quotes, exactly as you wrote it"):
        load_part(path)


@pytest.mark.parametrize("prompt_type", ["text", "choice"])
@pytest.mark.parametrize("comparator", [{}, {"comparator": "EQ"}])
def test_a_number_as_the_answer_says_to_quote_it(prompt_type: str, comparator: dict) -> None:
    prompt = {"message": "m", "prompt_type": prompt_type, "choices": ["a"]}
    with pytest.raises(ValueError, match="in quotes"):
        PromptConfig.model_validate(prompt | {"limit": {"nominal": 1e5} | comparator})


def test_an_exponent_in_a_part_file_is_a_number(tmp_path: Path) -> None:
    path = tmp_path / "psu.yaml"
    path.write_text(
        "pins: {VOUT: {designator: J1}}\ncharacteristics:\n  clock:\n"
        "    function: frequency\n    direction: output\n    unit: Hz\n    pin: VOUT\n"
        "    bands:\n      - {when: {load: 1e3}, low: 9e5, high: 1.1e6}\n"
    )
    band = load_part(path).characteristics["clock"].bands[0]
    assert (band.low, band.high, band.when["load"]) == (9e5, 1.1e6, 1000)


def test_an_exponent_in_an_instrument_file_is_a_number(tmp_path: Path) -> None:
    path = tmp_path / "dmm.yaml"
    path.write_text(
        "manufacturer: Generic\nmodel: X\ntype: dmm\ncapabilities:\n"
        "- function: dc_voltage\n  direction: input\n  signals:\n    voltage:\n"
        "      range: {low: 1e-3, high: 1e3, unit: V}\n"
        "      bands:\n      - {when: {frequency: 1e6}, accuracy: {absolute: 1e-2}}\n"
    )
    entry = load_catalog_entry(path)
    signal = entry.capabilities[0].signals["voltage"]
    assert signal.range is not None and (signal.range.low, signal.range.high) == (0.001, 1000)
    assert signal.bands is not None and signal.bands[0].when["frequency"] == 1e6


def test_an_exponent_in_a_profile_file_is_a_number(tmp_path: Path) -> None:
    path = tmp_path / "hot.yaml"
    band = "{bands: [{when: {f: 1e6}, high: 2.5e1}]}"
    path.write_text(f"steps:\n  s:\n    limits:\n      v: {band}\n")
    limit = load_profile(path).steps["s"].limits["v"]
    assert limit is not None
    assert (limit.bands[0].when["f"], limit.bands[0].high) == (1e6, 25)
