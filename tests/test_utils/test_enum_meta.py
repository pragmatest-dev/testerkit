"""Tests for enum metadata registry and abbreviation lookup."""

from testerkit.models.enums import MeasurementFunction
from testerkit.utils import enum_meta
from testerkit.utils.enum_meta import (
    MEASUREMENT_FUNCTION_META,
    LookupResult,
    lookup_enum,
    render_enum_reference,
)


class TestRegistryCompleteness:
    """Every enum value has metadata and vice versa."""

    def test_all_measurement_functions_have_meta(self):
        enum_values = {m.value for m in MeasurementFunction}
        meta_keys = set(MEASUREMENT_FUNCTION_META.keys())
        missing = enum_values - meta_keys
        assert not missing, f"Enum values missing metadata: {missing}"

    def test_no_stale_measurement_function_meta(self):
        enum_values = {m.value for m in MeasurementFunction}
        meta_keys = set(MEASUREMENT_FUNCTION_META.keys())
        stale = meta_keys - enum_values
        assert not stale, f"Stale metadata keys (no enum value): {stale}"

    def test_all_meta_entries_have_required_fields(self):
        for value, meta in MEASUREMENT_FUNCTION_META.items():
            assert "abbreviations" in meta, f"{value}: missing abbreviations"
            assert "name" in meta, f"{value}: missing name"
            assert "instrument_classes" in meta, f"{value}: missing instrument_classes"
            assert len(meta["abbreviations"]) > 0, f"{value}: empty abbreviations"

    def test_there_is_no_condition_name_table(self):
        assert not hasattr(enum_meta, "CONDITION_KEY_META")


class TestLookup:
    """Reverse lookup by abbreviation."""

    def test_exact_enum_value(self):
        results = lookup_enum("dc_voltage")
        assert any(r.enum_value == "dc_voltage" for r in results)

    def test_abbreviation_match(self):
        results = lookup_enum("FRES")
        assert len(results) == 1
        assert results[0].enum_value == "resistance_4w"

    def test_case_insensitive(self):
        for term in ["DCV", "dcv", "Dcv"]:
            results = lookup_enum(term)
            assert any(r.enum_value == "dc_voltage" for r in results), f"Failed for {term}"

    def test_ambiguous_q_returns_multiple(self):
        results = lookup_enum("Q")
        values = {r.enum_value for r in results}
        assert "quality_factor" in values
        assert "charge" in values
        assert len(values) >= 2

    def test_scpi_abbreviation(self):
        results = lookup_enum("VOLT:DC")
        assert any(r.enum_value == "dc_voltage" for r in results)

    def test_unknown_term_returns_empty(self):
        assert lookup_enum("XYZNONEXISTENT") == []

    def test_a_condition_name_is_not_looked_up(self):
        assert lookup_enum("NPLC") == []

    def test_result_has_instrument_classes(self):
        results = lookup_enum("FRES")
        assert results[0].instrument_classes == ["dmm", "daq"]

    def test_result_has_matched_on(self):
        results = lookup_enum("FRES")
        assert results[0].matched_on == "FRES"

    def test_lookup_result_type(self):
        results = lookup_enum("DCV")
        assert all(isinstance(r, LookupResult) for r in results)


class TestMarkdownRenderer:
    """render_enum_reference produces valid markdown."""

    def test_renders_non_empty(self):
        md = render_enum_reference()
        assert len(md) > 100

    def test_contains_headers(self):
        md = render_enum_reference()
        assert "## MeasurementFunction Values" in md
        assert "ConditionKey" not in md

    def test_contains_all_functions(self):
        md = render_enum_reference()
        for value in MEASUREMENT_FUNCTION_META:
            assert f"`{value}`" in md

    def test_table_format(self):
        md = render_enum_reference()
        assert "|---|" in md
