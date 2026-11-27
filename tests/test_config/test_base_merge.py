"""The one ``base:`` merge rule (Y78) applied to station definitions (Y37, Y56, Y63)."""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit.config_errors import ConfigError
from testerkit.store import load_station, merge_definition

_BASE = """\
name: Family
description: the design
instruments:
  psu:
    type: psu
    mock: true
    description: base supply
    mock_config: {measure_voltage: 5.0}
  dmm:
    type: dmm
    mock: true
"""


def _write(root: Path, name: str, text: str) -> Path:
    path = root / "stations" / f"{name}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


class TestMergeDefinition:
    def test_a_named_entry_replaces_the_inherited_entry_whole(self):
        base = {"instruments": {"psu": {"type": "psu", "mock": True, "description": "base"}}}
        variant = {"instruments": {"psu": {"type": "psu", "mock": True}}}

        merged = merge_definition(base, variant, ("instruments",))

        assert merged["instruments"] == {"psu": {"type": "psu", "mock": True}}

    def test_a_new_name_adds(self):
        base = {"instruments": {"psu": {"type": "psu"}}}
        variant = {"instruments": {"hv": {"type": "psu"}}}

        merged = merge_definition(base, variant, ("instruments",))

        assert list(merged["instruments"]) == ["psu", "hv"]

    def test_null_removes_an_entry(self):
        base = {"instruments": {"psu": {"type": "psu"}, "dmm": {"type": "dmm"}}}

        merged = merge_definition(base, {"instruments": {"psu": None}}, ("instruments",))

        assert merged["instruments"] == {"dmm": {"type": "dmm"}}

    def test_null_on_a_missing_name_is_an_error(self):
        with pytest.raises(ConfigError, match="'scope'") as info:
            merge_definition(
                {"instruments": {"psu": {"type": "psu"}}},
                {"instruments": {"scope": None}},
                ("instruments",),
            )
        assert info.value.field == "instruments.scope"

    def test_plain_values_and_lists_replace_whole_and_unstated_keys_are_inherited(self):
        base = {"name": "A", "location": "lab", "tags": ["x", "y"], "description": "d"}
        variant = {"name": "B", "tags": ["z"]}

        merged = merge_definition(base, variant, ())

        assert merged == {"name": "B", "location": "lab", "tags": ["z"], "description": "d"}

    def test_the_inputs_are_not_mutated(self):
        base = {"instruments": {"psu": {"type": "psu"}}}
        variant = {"instruments": {"psu": None}}

        merge_definition(base, variant, ("instruments",))

        assert base == {"instruments": {"psu": {"type": "psu"}}}
        assert variant == {"instruments": {"psu": None}}


class TestStationBase:
    def test_a_variant_replaces_adds_and_removes_roles(self, tmp_path):
        _write(tmp_path, "family", _BASE)
        variant = _write(
            tmp_path,
            "bench_hv",
            "base: family\n"
            "name: HV bench\n"
            "instruments:\n"
            "  psu:\n"
            "    type: psu\n"
            "    mock: true\n"
            "  hv:\n"
            "    type: psu\n"
            "    mock: true\n"
            "  dmm: null\n",
        )

        station = load_station(variant)

        assert station.id == "bench_hv"
        assert station.base == "family"
        assert station.name == "HV bench"
        assert station.description == "the design"
        assert list(station.instruments) == ["psu", "hv"]
        assert station.instruments["psu"].description is None
        assert station.instruments["psu"].mock_config == {}

    def test_null_on_a_role_the_base_lacks_errors_with_the_file(self, tmp_path):
        _write(tmp_path, "family", _BASE)
        variant = _write(tmp_path, "bench", "base: family\nname: B\ninstruments:\n  scope: null\n")

        with pytest.raises(ConfigError, match="'scope'") as info:
            load_station(variant)
        assert info.value.file == variant

    def test_a_three_file_chain(self, tmp_path):
        _write(tmp_path, "root", _BASE)
        _write(
            tmp_path,
            "mid",
            "base: root\nname: Mid\ninstruments:\n  hv:\n    type: psu\n    mock: true\n",
        )
        leaf = _write(
            tmp_path,
            "leaf",
            "base: mid\nname: Leaf\ninstruments:\n  dmm: null\n",
        )

        station = load_station(leaf)

        assert station.name == "Leaf"
        assert list(station.instruments) == ["psu", "hv"]

    def test_a_cycle_errors_naming_the_chain(self, tmp_path):
        a = _write(tmp_path, "a", "base: b\nname: A\n")
        _write(tmp_path, "b", "base: c\nname: B\n")
        _write(tmp_path, "c", "base: a\nname: C\n")

        with pytest.raises(ConfigError, match=r"a -> b -> c -> a") as info:
            load_station(a)
        assert info.value.field == "base"

    def test_an_unknown_base_errors(self, tmp_path):
        variant = _write(tmp_path, "bench", "base: nope\nname: B\n")

        with pytest.raises(ConfigError, match="'nope' not found"):
            load_station(variant)
