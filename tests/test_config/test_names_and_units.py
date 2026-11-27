"""The shipped names-and-units file: shape, conversion, and the generated ConditionKey."""

from __future__ import annotations

import re
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from testerkit.config_errors import ConfigError
from testerkit.models.capability import ConditionKey
from testerkit.models.names_and_units import (
    Dimension,
    NamesAndUnits,
    Synonym,
    convert,
    get_names_and_units,
    resolve_unit,
)
from testerkit.store import load_names_and_units
from testerkit.ui.pages.designer.matching import _unit_scale_factor


@pytest.fixture(scope="module")
def names() -> NamesAndUnits:
    return load_names_and_units()


def test_every_dimension_has_exactly_one_of_unit_or_values(names: NamesAndUnits) -> None:
    for name, dimension in names.dimensions.items():
        assert (dimension.unit is None) != (dimension.values is None), name


def test_a_dimension_with_both_or_neither_is_an_error() -> None:
    with pytest.raises(ValidationError, match="exactly one of"):
        Dimension(unit="V", values=["a"])
    with pytest.raises(ValidationError, match="exactly one of"):
        Dimension()


def test_every_synonym_is_unique_and_dated(names: NamesAndUnits) -> None:
    seen = set(names.dimensions)
    for dimension in names.dimensions.values():
        for synonym in dimension.synonyms:
            assert isinstance(synonym, Synonym)
            assert synonym.name not in seen
            seen.add(synonym.name)


def test_a_duplicate_synonym_is_an_error(names: NamesAndUnits) -> None:
    data = names.model_dump()
    data["dimensions"]["voltage"]["synonyms"] = [{"name": "freq", "removed_after": "2027-12-31"}]
    with pytest.raises(ValidationError, match="already used"):
        NamesAndUnits.model_validate(data)


def test_an_undated_shipped_synonym_is_an_error(names: NamesAndUnits) -> None:
    data = names.model_dump()
    data["dimensions"]["voltage"]["synonyms"] = ["volts"]
    with pytest.raises(ValidationError, match="removed_after"):
        NamesAndUnits.model_validate(data)


def test_every_dimension_unit_and_quantity_exists(names: NamesAndUnits) -> None:
    for dimension in names.dimensions.values():
        if dimension.unit is not None:
            assert dimension.unit in names.units
    for unit in names.units.values():
        assert unit.quantity in names.quantities


def test_every_condition_key_is_a_dimension_and_back(names: NamesAndUnits) -> None:
    assert {key.value for key in ConditionKey} == set(names.dimensions)


def test_condition_key_block_matches_the_file(names: NamesAndUnits) -> None:
    source = Path(ConditionKey.__module__.replace(".", "/") + ".py")
    text = (Path(__file__).parents[2] / "src" / source).read_text()
    block = re.search(
        r"# GENERATED:condition-key:start\n(.*?)\s*# GENERATED:condition-key:end", text, re.DOTALL
    )
    assert block is not None
    assert block.group(1).count(" = ") == len(names.dimensions)


def test_milli_volts_convert_to_volts(names: NamesAndUnits) -> None:
    assert convert(Decimal("5"), "mV", "V", names) == Decimal("0.005")
    assert convert(Decimal("1"), "V", "mV", names) == Decimal("1000")
    assert convert(Decimal("2"), "kHz", "Hz", names) == Decimal("2000")


def test_dbm_never_converts(names: NamesAndUnits) -> None:
    with pytest.raises(ConfigError):
        convert(Decimal("1"), "dBm", "dB", names)
    with pytest.raises(ConfigError, match="unknown unit"):
        resolve_unit("mdBm", names)


def test_different_quantities_error(names: NamesAndUnits) -> None:
    with pytest.raises(ConfigError, match="cannot convert"):
        convert(Decimal("1"), "V", "A", names)


def test_only_si_prefix_units_take_a_prefix(names: NamesAndUnits) -> None:
    with pytest.raises(ConfigError, match="unknown unit"):
        resolve_unit("mdB", names)
    assert resolve_unit("MSa/s", names).exponent == 6


def test_typographic_variants(names: NamesAndUnits) -> None:
    assert resolve_unit("Ω", names).symbol == "ohm"
    assert resolve_unit("kΩ", names).symbol == "kohm"
    assert resolve_unit("°C", names).symbol == "degC"
    assert resolve_unit("µV", names).symbol == "uV"
    assert resolve_unit("l", names).symbol == "L"
    assert resolve_unit("ml", names).symbol == "mL"


@pytest.mark.parametrize("alias", ["C", "sec", "volt"])
def test_bare_aliases_are_unknown(names: NamesAndUnits, alias: str) -> None:
    with pytest.raises(ConfigError, match="unknown unit"):
        resolve_unit(alias, names)


def test_unknown_unit_suggests_the_nearest(names: NamesAndUnits) -> None:
    with pytest.raises(ConfigError, match="did you mean 'ohm'"):
        resolve_unit("ohms", names)


def test_the_accessor_caches_the_loaded_file() -> None:
    assert get_names_and_units() is get_names_and_units()


def test_the_designer_reads_the_shipped_units() -> None:
    assert _unit_scale_factor("mA", "A") == pytest.approx(1e-3)
    assert _unit_scale_factor("kHz", "Hz") == pytest.approx(1e3)
    assert _unit_scale_factor("V", "A") == 1.0
    assert _unit_scale_factor("K", "mK") == 1.0
