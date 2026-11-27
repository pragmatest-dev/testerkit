"""The shipped names-and-units file: shape, conversion, and the generated ConditionKey."""

from __future__ import annotations

import re
import warnings
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from testerkit.config_errors import ConfigError, ConfigWarning
from testerkit.models.capability import Capability, ConditionKey, SpecBand, band_matches
from testerkit.models.names_and_units import (
    Dimension,
    NamesAndUnits,
    Synonym,
    Unit,
    check_shipped_synonyms,
    convert,
    get_names_and_units,
    merge_names_and_units,
    project_names_and_units,
    resolve_dimension,
    resolve_unit,
    standard_when_name,
)
from testerkit.store import load_catalog_entry, load_names_and_units, load_part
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
    with pytest.raises(ConfigError, match="removed_after"):
        check_shipped_synonyms(NamesAndUnits.model_validate(data))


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


# --- L2-5: project dimensions / units, unknown names and units ---------------------


def _merge(names: NamesAndUnits, dimensions: dict | None = None, units: dict | None = None):
    return merge_names_and_units(
        names,
        {k: Dimension.model_validate(v) for k, v in (dimensions or {}).items()},
        {k: Unit.model_validate(v) for k, v in (units or {}).items()},
    )


def test_a_project_adds_a_dimension_and_a_unit(names: NamesAndUnits) -> None:
    merged = _merge(
        names,
        {"load_current": {"unit": "A", "synonyms": ["iload"]}, "attenuator": {"values": ["a"]}},
        {"LSB": {"quantity": "dimensionless"}},
    )
    assert resolve_dimension("iload", merged) == "load_current"
    assert resolve_unit("LSB", merged).quantity == "dimensionless"


def test_a_project_name_colliding_with_a_shipped_name(names: NamesAndUnits) -> None:
    with pytest.raises(ConfigError, match="already a shipped name 'frequency'"):
        _merge(names, {"frequency": {"unit": "Hz"}})


def test_a_project_name_colliding_with_a_shipped_synonym(names: NamesAndUnits) -> None:
    with pytest.raises(ConfigError, match="shipped synonym of 'frequency'"):
        _merge(names, {"freq": {"unit": "Hz"}})


def test_a_project_synonym_colliding_with_a_name(names: NamesAndUnits) -> None:
    with pytest.raises(ConfigError, match="already a shipped name 'voltage'"):
        _merge(names, {"vsup": {"unit": "V", "synonyms": ["voltage"]}})
    with pytest.raises(ConfigError, match="already a project name 'a'"):
        _merge(names, {"a": {"unit": "V"}, "b": {"unit": "V", "synonyms": ["a"]}})


def test_one_synonym_for_two_names(names: NamesAndUnits) -> None:
    with pytest.raises(ConfigError, match="project synonym of 'a'"):
        _merge(
            names, {"a": {"unit": "V", "synonyms": ["x"]}, "b": {"unit": "V", "synonyms": ["x"]}}
        )


def test_a_project_unit_equal_to_a_shipped_unit(names: NamesAndUnits) -> None:
    with pytest.raises(ConfigError, match="already a shipped unit"):
        _merge(names, units={"V": {"quantity": "voltage"}})


def test_a_project_unit_reading_as_prefix_and_shipped_unit(names: NamesAndUnits) -> None:
    with pytest.raises(ConfigError, match="SI prefix on a shipped unit"):
        _merge(names, units={"mV": {"quantity": "voltage"}})


def test_a_project_unit_takes_no_prefix_and_needs_a_known_quantity(names: NamesAndUnits) -> None:
    with pytest.raises(ConfigError, match="no SI prefixes"):
        _merge(names, units={"LSB": {"quantity": "dimensionless", "si_prefix": True}})
    with pytest.raises(ConfigError, match="unknown quantity"):
        _merge(names, units={"LSB": {"quantity": "nonsense"}})


def test_a_dimension_unit_must_exist(names: NamesAndUnits) -> None:
    with pytest.raises(ConfigError, match="does not exist"):
        _merge(names, {"x": {"unit": "furlong"}})


def test_comparing_two_different_project_units_errors(names: NamesAndUnits) -> None:
    merged = _merge(
        names,
        units={"LSB": {"quantity": "dimensionless"}, "count": {"quantity": "dimensionless"}},
    )
    with pytest.raises(ConfigError, match="does not convert"):
        convert(Decimal("1"), "LSB", "count", merged)
    assert convert(Decimal("1"), "LSB", "LSB", merged) == Decimal("1")


def test_a_project_synonym_has_no_removal_date(names: NamesAndUnits) -> None:
    with pytest.raises(ConfigError, match="plain name"):
        _merge(
            names, {"x": {"unit": "V", "synonyms": [{"name": "y", "removed_after": "2030-01-01"}]}}
        )


def test_project_config_reports_the_clash_with_file_and_field(tmp_path: Path) -> None:
    (tmp_path / "testerkit.yaml").write_text("name: p\ndimensions:\n  frequency: {unit: Hz}\n")
    from testerkit.store import load_project

    with pytest.raises(ConfigError) as caught:
        load_project(tmp_path / "testerkit.yaml")
    assert caught.value.file == tmp_path / "testerkit.yaml"
    assert caught.value.field == "dimensions.frequency"
    assert caught.value.fix


def test_a_project_unit_is_accepted_in_a_unit_field(
    tmp_path: Path, use_project_root: Callable[[Path | None], None]
) -> None:
    use_project_root(tmp_path)
    with pytest.raises(ValidationError, match="unknown unit 'LSB'"):
        Capability.model_validate({"function": "dc_voltage", "direction": "input", "unit": "LSB"})
    (tmp_path / "testerkit.yaml").write_text("name: p\nunits:\n  LSB: {quantity: dimensionless}\n")
    assert project_names_and_units().units["LSB"].quantity == "dimensionless"
    cap = Capability.model_validate({"function": "dc_voltage", "direction": "input", "unit": "LSB"})
    assert cap.unit == "LSB"


def test_an_unknown_unit_names_the_nearest_and_the_project_file(
    tmp_path: Path, use_project_root: Callable[[Path | None], None]
) -> None:
    use_project_root(tmp_path)
    with pytest.raises(ValidationError, match="did you mean 'ohm'.*units:` in testerkit.yaml"):
        Capability.model_validate({"function": "resistance", "direction": "input", "unit": "ohms"})


def test_a_typographic_unit_is_stored_standard() -> None:
    cap = Capability.model_validate({"function": "resistance", "direction": "input", "unit": "kΩ"})
    assert cap.unit == "kohm"


def test_a_synonym_in_when_warns_and_is_stored_standard() -> None:
    with pytest.warns(ConfigWarning, match="synonym"):
        band = SpecBand.model_validate({"when": {"freq": 5}})
    assert list(band.when) == ["frequency"]


def test_a_name_near_a_shipped_name_warns() -> None:
    with pytest.warns(ConfigWarning, match="close to the shipped name 'frequency'"):
        assert standard_when_name("frequncy") == "frequncy"


def test_a_shipped_or_unrelated_name_does_not_warn() -> None:
    assert standard_when_name("frequency") == "frequency"
    assert standard_when_name("rail_state") == "rail_state"


def test_when_matches_on_the_standard_name_after_synonyms(
    tmp_path: Path, use_project_root: Callable[[Path | None], None]
) -> None:
    use_project_root(tmp_path)
    (tmp_path / "testerkit.yaml").write_text(
        "name: p\ndimensions:\n  load_current: {unit: A, synonyms: [iload]}\n"
    )
    band = SpecBand.model_validate({"when": {"load_current": 0.5}})
    assert band_matches(band, {"iload": 0.5})
    assert not band_matches(band, {"iload": 0.6})


def test_shipped_definitions_and_examples_load_without_a_warning() -> None:
    root = Path(__file__).parents[2]
    files = [
        *(root / "src" / "testerkit" / "instruments").glob("*.yaml"),
        *(root / "examples").rglob("parts/*.yaml"),
        *(root / "examples").rglob("instruments/**/*.yaml"),
        *(root / "tests" / "fixtures" / "specs").glob("power_board_v1.yaml"),
    ]
    assert files
    with warnings.catch_warnings():
        warnings.simplefilter("error", ConfigWarning)
        for path in files:
            if "instruments" in path.parts:
                load_catalog_entry(path)
            else:
                load_part(path)
