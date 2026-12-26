"""``testerkit setup`` writes where the assistant reads."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from testerkit.cli.setup_cmd import setup


@pytest.mark.parametrize(
    ("env", "folder"),
    [
        ({}, ".cline/data/settings"),
        ({"CLINE_DIR": "{home}/other"}, "other/data/settings"),
        ({"CLINE_DATA_DIR": "{home}/data"}, "data/settings"),
    ],
)
def test_cline_setup_writes_the_file_cline_reads(
    env: dict[str, str], folder: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    for name in ("CLINE_DIR", "CLINE_DATA_DIR", "CLINE_MCP_SETTINGS_PATH"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value.format(home=tmp_path))
    settings = tmp_path / folder / "cline_mcp_settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}}))

    result = CliRunner().invoke(setup, ["cline"])

    assert result.exit_code == 0, result.output
    servers = json.loads(settings.read_text())["mcpServers"]
    assert servers["other"] == {"command": "x"}
    assert servers["testerkit"]["args"] == ["mcp", "serve"]
