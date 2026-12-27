"""A band in a part file states ``low``, ``high``, ``nominal`` and ``typical`` (Y291)."""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit.config_errors import ConfigError
from testerkit.execution.limits import derive_limit
from testerkit.models.enums import Comparator
from testerkit.models.part import PartCharacteristic
from testerkit.store import load_part


def _rail(**band: object) -> PartCharacteristic:
    return PartCharacteristic.model_validate(
        {
            "function": "dc_voltage",
            "direction": "output",
            "unit": "V",
            "pin": "VOUT",
            "bands": [band],
        }
    )


def _ends(char: PartCharacteristic, **kwargs: object) -> tuple | None:
    limit = derive_limit(char, **kwargs)  # pyright: ignore[reportArgumentType]
    return None if limit is None else (limit.low, limit.high, limit.nominal)


@pytest.mark.parametrize(
    ("band", "ends"),
    [
        ({"low": 3.2, "nominal": 3.3, "high": 3.6}, (3.2, 3.6, 3.3)),
        ({"low": 3.2, "high": 3.6}, (3.2, 3.6, None)),
        ({"low": 3.2}, (3.2, None, None)),
        ({"high": 3.6, "typical": 3.3}, (None, 3.6, None)),
        ({"nominal": 3.0, "accuracy": {"pct_reading": 10}}, (2.7, 3.3, 3.0)),
        ({"typical": 3.3}, None),
        ({"nominal": 3.3}, None),
        ({"nominal": 3.3, "typical": 3.31}, None),
    ],
)
def test_what_a_band_judges_by(band: dict, ends: tuple | None) -> None:
    found = _ends(_rail(**band))
    assert found == (None if ends is None else pytest.approx(ends))


def test_a_margin_applies_to_low_and_high() -> None:
    char = _rail(low=3.2, high=3.6)
    assert _ends(char, guardband_abs=0.1) == pytest.approx((3.3, 3.5, None))


@pytest.mark.parametrize(
    ("comparator", "ends"), [(Comparator.LE, (None, 3.6)), (Comparator.GE, (3.2, None))]
)
def test_a_one_sided_check_uses_the_matching_end(comparator: Comparator, ends: tuple) -> None:
    limit = derive_limit(_rail(low=3.2, high=3.6), comparator=comparator)
    assert limit is not None and (limit.low, limit.high) == ends


def test_a_one_sided_check_without_that_end_is_refused() -> None:
    with pytest.raises(ConfigError, match="does not state"):
        derive_limit(_rail(low=3.2), comparator=Comparator.LE)


@pytest.mark.parametrize(
    ("band", "says"),
    [
        ("{value: 3.3}", "nominal"),
        ("{range: {low: 3.2, high: 3.6}}", "low` and `high"),
        ("{nominal: 3.3, qualifier: typical}", "use `low`, `high`, `nominal` and `typical`"),
        ("{low: 3.2, accuracy: {pct_reading: 1}}", "two limits for one value"),
        ("{low: 3.6, high: 3.2}", "is above"),
        ("{low: 3.2, nominal: 3.1}", "is outside"),
        ("{typical: 3.3, accuracy: {pct_reading: 1}}", "numeric `nominal`"),
    ],
)
def test_a_band_that_cannot_be_right_names_the_file(tmp_path: Path, band: str, says: str) -> None:
    path = tmp_path / "psu.yaml"
    path.write_text(
        "pins: {VOUT: {designator: J1}}\ncharacteristics:\n  rail:\n"
        "    function: dc_voltage\n    direction: output\n    unit: V\n    pin: VOUT\n"
        f"    bands:\n      - {band}\n"
    )
    with pytest.raises(ConfigError, match=says) as error:
        load_part(path)
    assert "psu.yaml" in str(error.value)


@pytest.mark.parametrize(
    "comparator",
    [Comparator.LE, Comparator.LT, Comparator.GE, Comparator.GT, Comparator.EQ],
)
def test_a_check_on_a_nominal_alone_is_refused(comparator: Comparator) -> None:
    with pytest.raises(ConfigError, match="states only `nominal`"):
        derive_limit(_rail(nominal=3.3), comparator=comparator)


def test_a_qualifier_is_refused_under_signals_too() -> None:
    with pytest.raises(ValueError, match="not a key in a part file"):
        PartCharacteristic.model_validate(
            {
                "function": "dc_voltage",
                "direction": "output",
                "pin": "VOUT",
                "signals": {"voltage": {"value": 3.3, "unit": "V", "qualifier": "typical"}},
            }
        )
