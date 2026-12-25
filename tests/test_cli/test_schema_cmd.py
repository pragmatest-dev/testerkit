"""Print individual YAML schemas without writing project files."""

import json
from pathlib import Path

from click.testing import CliRunner

from testerkit.cli import main
from testerkit.schema_export import SCHEMA_MAP


def test_schema_show_prints_schema():
    runner = CliRunner()
    with runner.isolated_filesystem():
        for yaml_type, model in SCHEMA_MAP.items():
            result = runner.invoke(main, ["schema", "show", yaml_type])
            assert result.exit_code == 0, result.output
            assert json.loads(result.stdout) == model.model_json_schema()
        assert not list(Path.cwd().iterdir())


def test_schema_show_unknown_type_lists_choices():
    result = CliRunner().invoke(main, ["schema", "show", "not-a-type"])
    assert result.exit_code == 2
    assert "not-a-type" in result.output
    for yaml_type in SCHEMA_MAP:
        assert yaml_type in result.output
