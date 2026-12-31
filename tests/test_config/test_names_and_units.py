"""The shipped names-and-units file: units and quantities, conversion, and free condition names."""

from __future__ import annotations

import warnings
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from testerkit.config_errors import ConfigError, ConfigWarning
from testerkit.execution.limits import limit_in_unit
from testerkit.models import capability
from testerkit.models.capability import Capability, SpecBand, band_matches
from testerkit.models.names_and_units import (
    NamesAndUnits,
    Unit,
    check_when_name,
    convert,
    get_names_and_units,
    merge_names_and_units,
    project_condition_names,
    project_names_and_units,
    resolve_unit,
)
from testerkit.models.test_config import Limit
from testerkit.store import load_catalog_entry, load_names_and_units, load_part
from testerkit.ui.pages.designer.matching import _unit_scale_factor


@pytest.fixture(scope="module")
def names() -> NamesAndUnits:
    return load_names_and_units()


def test_the_shipped_file_holds_units_only(names: NamesAndUnits) -> None:
    assert set(NamesAndUnits.model_fields) == {"quantities", "typographic", "units"}
    for unit in names.units.values():
        assert unit.quantity in names.quantities


def test_there_is_no_condition_key_enum() -> None:
    assert not hasattr(capability, "ConditionKey")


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


# --- project units ------------------------------------------------------------------


def _merge(names: NamesAndUnits, units: dict | None = None) -> NamesAndUnits:
    project = {k: Unit.model_validate(v) for k, v in (units or {}).items()}
    return merge_names_and_units(names, project)


def test_a_project_adds_a_unit(names: NamesAndUnits) -> None:
    merged = _merge(names, {"LSB": {"quantity": "dimensionless"}})
    assert resolve_unit("LSB", merged).quantity == "dimensionless"


def test_a_project_unit_equal_to_a_shipped_unit(names: NamesAndUnits) -> None:
    with pytest.raises(ConfigError, match="already a shipped unit"):
        _merge(names, {"V": {"quantity": "voltage"}})


def test_a_project_unit_reading_as_prefix_and_shipped_unit(names: NamesAndUnits) -> None:
    with pytest.raises(ConfigError, match="SI prefix on a shipped unit"):
        _merge(names, {"mV": {"quantity": "voltage"}})


def test_a_project_unit_takes_no_prefix_and_needs_a_known_quantity(names: NamesAndUnits) -> None:
    with pytest.raises(ConfigError, match="no SI prefixes"):
        _merge(names, {"LSB": {"quantity": "dimensionless", "si_prefix": True}})
    with pytest.raises(ConfigError, match="unknown quantity"):
        _merge(names, {"LSB": {"quantity": "nonsense"}})


def test_comparing_two_different_project_units_errors(names: NamesAndUnits) -> None:
    merged = _merge(
        names,
        {"LSB": {"quantity": "dimensionless"}, "count": {"quantity": "dimensionless"}},
    )
    with pytest.raises(ConfigError, match="does not convert"):
        convert(Decimal("1"), "LSB", "count", merged)
    assert convert(Decimal("1"), "LSB", "LSB", merged) == Decimal("1")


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


# --- condition names are free ------------------------------------------------------


def test_vin_and_input_voltage_are_two_unrelated_names() -> None:
    band = SpecBand.model_validate({"when": {"input_voltage": 5}})
    assert band_matches(band, {"input_voltage": 5})
    assert not band_matches(band, {"vin": 5})


def test_a_former_synonym_is_just_another_name() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error", ConfigWarning)
        band = SpecBand.model_validate({"when": {"freq": 5, "frequency": 6}})
    assert list(band.when) == ["freq", "frequency"]
    assert not band_matches(band, {"frequency": 5})


def test_a_name_near_another_name_does_not_warn_without_project_names() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error", ConfigWarning)
        check_when_name("frequncy")
        check_when_name("rail_state")


def test_bands_in_different_units_compare_in_the_unit_of_their_quantity() -> None:
    band = SpecBand.model_validate({"when": {"vin": {"low": 100, "high": 500, "unit": "mV"}}})
    assert band_matches(band, {"vin": 0.2})
    assert not band_matches(band, {"vin": 200})


def test_two_bands_that_differ_only_in_prefix_describe_the_same_region() -> None:
    with pytest.raises(ValidationError, match="same region"):
        Capability.model_validate(
            {
                "function": "dc_voltage",
                "direction": "input",
                "bands": [
                    {"when": {"vin": {"low": 1, "high": 2, "unit": "V"}}},
                    {"when": {"vin": {"low": 1000, "high": 2000, "unit": "mV"}}},
                ],
            }
        )


def test_one_name_in_units_of_two_quantities_is_an_error_naming_both() -> None:
    with pytest.raises(ValidationError, match=r"'vin'.*'V'.*'A'|'vin'.*'A'.*'V'"):
        Capability.model_validate(
            {
                "function": "dc_voltage",
                "direction": "input",
                "bands": [
                    {"when": {"vin": {"low": 1, "high": 2, "unit": "V"}}},
                    {"when": {"vin": {"low": 1, "high": 2, "unit": "A"}}},
                ],
            }
        )


def test_one_name_in_units_that_do_not_convert_is_an_error() -> None:
    with pytest.raises(ValidationError, match="does not convert"):
        Capability.model_validate(
            {
                "function": "temperature",
                "direction": "input",
                "bands": [
                    {"when": {"ambient": {"low": 0, "high": 25, "unit": "degC"}}},
                    {"when": {"ambient": {"low": 300, "high": 350, "unit": "K"}}},
                ],
            }
        )


# --- the project's optional list of names ------------------------------------------


def test_a_name_close_to_a_project_name_warns(
    tmp_path: Path, use_project_root: Callable[[Path | None], None]
) -> None:
    (tmp_path / "testerkit.yaml").write_text(
        "name: p\ncondition_names:\n  input_voltage: {description: Supply at the connector}\n"
    )
    use_project_root(tmp_path)
    assert project_condition_names()["input_voltage"].description == "Supply at the connector"
    with pytest.warns(ConfigWarning, match="close to the project name 'input_voltage'"):
        band = SpecBand.model_validate({"when": {"input_voltge": 5}})
    assert list(band.when) == ["input_voltge"]


def test_a_declared_or_unrelated_name_does_not_warn(
    tmp_path: Path, use_project_root: Callable[[Path | None], None]
) -> None:
    (tmp_path / "testerkit.yaml").write_text("name: p\ncondition_names:\n  input_voltage: {}\n")
    use_project_root(tmp_path)
    with warnings.catch_warnings():
        warnings.simplefilter("error", ConfigWarning)
        check_when_name("input_voltage")
        check_when_name("rail_state")


def test_a_project_name_takes_no_unit_values_or_synonyms(tmp_path: Path) -> None:
    from testerkit.store import load_project

    for extra in ("unit: V", "values: [a]", "synonyms: [x]"):
        (tmp_path / "testerkit.yaml").write_text(
            f"name: p\ncondition_names:\n  load: {{{extra}}}\n"
        )
        with pytest.raises(ConfigError) as caught:
            load_project(tmp_path / "testerkit.yaml")
        assert caught.value.file == tmp_path / "testerkit.yaml"
        assert caught.value.field is not None
        assert caught.value.field.startswith("condition_names.load")


def test_the_old_key_is_refused_with_the_new_one(tmp_path: Path) -> None:
    from testerkit.store import load_project

    (tmp_path / "testerkit.yaml").write_text("name: p\ndimensions:\n  load:\n")
    with pytest.raises(ConfigError) as caught:
        load_project(tmp_path / "testerkit.yaml")
    assert caught.value.field == "dimensions"
    assert "condition_names:" in str(caught.value)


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


@pytest.mark.parametrize(
    ("written", "symbol", "quantity"),
    [
        ("%/V", "%/V", "ratio_per_voltage"),
        ("%/A", "%/A", "ratio_per_current"),
        ("%/°C", "%/degC", "ratio_per_temperature"),
        ("%/degC", "%/degC", "ratio_per_temperature"),
        ("ppm/°C", "ppm/degC", "ratio_per_temperature"),
        ("ppm/degC", "ppm/degC", "ratio_per_temperature"),
    ],
)
def test_the_regulation_and_coefficient_units(written: str, symbol: str, quantity: str) -> None:
    unit = resolve_unit(written, get_names_and_units())
    assert (unit.symbol, unit.quantity) == (symbol, quantity)


@pytest.mark.parametrize(
    ("first", "second"),
    [("%/V", "%/A"), ("%/V", "%"), ("%/A", "%"), ("%/degC", "%"), ("%/degC", "ppm/degC")],
)
def test_a_regulation_unit_converts_into_no_other(first: str, second: str) -> None:
    with pytest.raises(ConfigError):
        convert(Decimal(1), first, second, get_names_and_units())


def test_a_part_in_percent_per_volt_loads_and_its_limit_judges(tmp_path: Path) -> None:
    path = tmp_path / "ldo.yaml"
    path.write_text(
        "name: LDO\npins:\n  VOUT: {designator: '1'}\ncharacteristics:\n  line_regulation:\n"
        "    direction: output\n    function: dc_voltage\n    unit: '%/V'\n    pin: VOUT\n"
        "    bands:\n      - high: 0.01\n"
    )
    assert load_part(path).characteristics["line_regulation"].unit == "%/V"

    drift = Limit(high=50, unit="ppm/degC")
    assert limit_in_unit(drift, "ppm/°C").high == 50
    with pytest.raises(ConfigError):
        limit_in_unit(drift, "%/degC")
