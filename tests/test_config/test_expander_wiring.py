"""Wiring check: every YAML read through ``store`` runs ``expand_ranges``."""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit.config_errors import ConfigError
from testerkit.store import load_part, read_yaml


def _write(path: Path, content: str) -> Path:
    path.write_text(content)
    return path


class TestReadYamlWiring:
    def test_expander_fires_at_top_level_list_position(self, tmp_path: Path) -> None:
        path = _write(
            tmp_path / "cfg.yaml", "values: {linear: {start: 0.0, stop: 1.0, count: 5}}\n"
        )
        data = read_yaml(path)
        assert data["values"] == pytest.approx([0.0, 0.25, 0.5, 0.75, 1.0])

    def test_expander_fires_nested_deeply(self, tmp_path: Path) -> None:
        yaml_src = """
        a:
          b:
            c:
              - vin
              - {linear: {start: 0, stop: 2, step: 1}}
        """
        path = _write(tmp_path / "cfg.yaml", yaml_src)
        data = read_yaml(path)
        assert data["a"]["b"]["c"] == ["vin", [0, 1, 2]]

    def test_unknown_single_key_dict_passes_through(self, tmp_path: Path) -> None:
        path = _write(tmp_path / "cfg.yaml", "values: {mystery: [1, 2, 3]}\n")
        data = read_yaml(path)
        assert data["values"] == {"mystery": [1, 2, 3]}

    def test_old_form_in_a_file_errors_with_file_field_and_fix(self, tmp_path: Path) -> None:
        path = _write(tmp_path / "cfg.yaml", "a:\n  values: {linspace: [0.0, 1.0, 5]}\n")
        with pytest.raises(ConfigError) as caught:
            read_yaml(path)
        text = str(caught.value)
        assert str(path) in text
        assert "a.values" in text
        assert "'linspace' was removed" in text
        assert "use {linear: {start, stop, count}}" in text

    def test_a_param_reference_argument_is_left_for_the_resolver(self, tmp_path: Path) -> None:
        path = _write(
            tmp_path / "cfg.yaml",
            "values: {linear: {start: {param: vmin}, stop: 5, step: 1}}\n",
        )
        assert read_yaml(path)["values"] == {
            "linear": {"start": {"param": "vmin"}, "stop": 5, "step": 1}
        }

    def test_scalar_and_plain_list_untouched(self, tmp_path: Path) -> None:
        path = _write(tmp_path / "cfg.yaml", "name: hello\nnums: [1, 2, 3]\n")
        data = read_yaml(path)
        assert data == {"name": "hello", "nums": [1, 2, 3]}


class TestLoadPartWiring:
    def test_when_clause_list_expands_through_pydantic(self, tmp_path: Path) -> None:
        """A ``when:`` clause with a list-expander resolves to an expanded list
        by the time Pydantic validates, and the part loads without error."""
        yaml_src = """
        name: Demo Part
        characteristics:
          rail:
            function: dc_voltage
            direction: output
            unit: V
            pin: TP
            bands:
              - when: {load: {linear: {start: 0.1, stop: 0.8, count: 4}}}
                nominal: 3.3
                accuracy: {pct_reading: 2.0}
        """
        path = _write(tmp_path / "demo.yaml", yaml_src)
        part = load_part(path)
        band = part.characteristics["rail"].bands[0]
        assert band.when["load"] == pytest.approx([0.1, 0.3333333, 0.5666666, 0.8])
