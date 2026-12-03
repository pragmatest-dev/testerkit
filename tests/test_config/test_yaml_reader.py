"""Strict YAML reader: duplicate keys are an error; line lookup by key path."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from testerkit.cli.validate import validate
from testerkit.config_errors import ConfigError
from testerkit.store import format_file_inplace, read_yaml, read_yaml_line, remove_project_key


def _write(path: Path, content: str) -> Path:
    path.write_text(content)
    return path


class TestDuplicateKeys:
    def test_duplicate_top_level_key(self, tmp_path: Path) -> None:
        path = _write(tmp_path / "a.yaml", "name: one\nother: 1\nname: two\n")
        with pytest.raises(ConfigError) as exc:
            read_yaml(path)
        assert exc.value.file == path
        assert exc.value.line == 3
        assert exc.value.field == "name"
        assert exc.value.problem == "duplicate key"
        assert exc.value.fix == "keep one 'name:' entry"

    def test_duplicate_nested_key_reports_second_occurrence(self, tmp_path: Path) -> None:
        path = _write(tmp_path / "a.yaml", "outer:\n  inner: 1\n  keep: 2\n  inner: 3\n")
        with pytest.raises(ConfigError) as exc:
            read_yaml(path)
        assert exc.value.line == 4
        assert exc.value.field == "inner"

    def test_same_key_in_different_mappings_loads(self, tmp_path: Path) -> None:
        path = _write(tmp_path / "a.yaml", "a:\n  x: 1\nb:\n  x: 2\n")
        assert read_yaml(path) == {"a": {"x": 1}, "b": {"x": 2}}

    def test_empty_file_returns_empty_dict(self, tmp_path: Path) -> None:
        assert read_yaml(_write(tmp_path / "a.yaml", "")) == {}

    def test_format_file_inplace_rejects_duplicate_key(self, tmp_path: Path) -> None:
        path = _write(tmp_path / "a.yaml", "x: 1\nx: 2\n")
        with pytest.raises(ConfigError):
            format_file_inplace(path)

    def test_validate_command_prints_file_line_and_key(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        (tmp_path / "stations").mkdir()
        path = _write(tmp_path / "stations" / "s.yaml", "id: s\ninstruments: {}\nid: t\n")
        result = CliRunner().invoke(validate, [str(path)])
        assert result.exit_code != 0
        assert f"{path}:3" in result.output
        assert "id" in result.output
        assert "duplicate key" in result.output


class TestReadYamlLine:
    def test_nested_key_and_list_entry(self, tmp_path: Path) -> None:
        path = _write(
            tmp_path / "a.yaml",
            "name: p\nphases:\n  production:\n    require:\n"
            "      - a\n      - b\n      - c\n    mode: x\n",
        )
        assert read_yaml_line(path, ["name"]) == 1
        assert read_yaml_line(path, ["phases", "production", "mode"]) == 8
        assert read_yaml_line(path, ["phases", "production", "require", 2]) == 7

    def test_mapping_key_is_its_own_line(self, tmp_path: Path) -> None:
        path = _write(tmp_path / "a.yaml", "name: p\nphases:\n  production:\n    require: [a]\n")
        assert read_yaml_line(path, ["phases"]) == 2
        assert read_yaml_line(path, ["phases", "production"]) == 3
        assert read_yaml_line(path, ["phases", "production", "require"]) == 4
        assert read_yaml_line(path, ["phases", "production", "require", 0]) == 4

    def test_absent_path_is_none(self, tmp_path: Path) -> None:
        path = _write(tmp_path / "a.yaml", "a:\n  b: 1\nl:\n  - 1\n")
        assert read_yaml_line(path, ["a", "z"]) is None
        assert read_yaml_line(path, ["l", 5]) is None
        assert read_yaml_line(path, ["a", "b", "c"]) is None
        assert read_yaml_line(path, ["missing"]) is None


class TestRemoveProjectKey:
    def test_removes_key_and_keeps_comments(self, tmp_path: Path) -> None:
        path = _write(tmp_path / "testerkit.yaml", "# keep me\nname: p\ndata_dir: data\n")
        assert remove_project_key(path, "data_dir") is True
        text = path.read_text()
        assert "# keep me" in text
        assert "data_dir" not in text
        assert "name: p" in text

    def test_absent_key_leaves_file_untouched(self, tmp_path: Path) -> None:
        path = _write(tmp_path / "testerkit.yaml", "name: p\n")
        assert remove_project_key(path, "data_dir") is False
        assert path.read_text() == "name: p\n"
