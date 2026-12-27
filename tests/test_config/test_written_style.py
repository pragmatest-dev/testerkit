"""How a new entry is written into a file, and how a file that is not YAML is reported."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from testerkit import store
from testerkit.cli.validate import validate
from testerkit.config_errors import ConfigError
from testerkit.editing import Workspace

_BLOCK = """\
connections:
  rail:
    uut_pin: VOUT  # the rail
    instrument_role: dmm
    instrument_channel: '1'
"""
_NEW = {"uut_pin": "TP_GND", "instrument_role": "dmm", "instrument_channel": "1"}


def _added(text: str, path: tuple[str, ...], name: str, entry: object) -> str:
    """What the writer adds to *text* for one new entry at *path*."""
    content = store.parse_definition_text(text, Path("f.yaml"))
    node = content
    for key in path:
        node = node.setdefault(key, {})
    node[name] = entry
    written = store.patched_definition_text(text, content, Path("f.yaml"))
    assert store.parse_definition_text(written, Path("f.yaml")) == content
    return written


def test_a_new_entry_is_written_like_its_neighbours() -> None:
    block = _added(_BLOCK, ("connections",), "gnd", _NEW)
    assert block == _BLOCK + (
        "  gnd:\n    uut_pin: TP_GND\n    instrument_role: dmm\n    instrument_channel: '1'\n"
    )
    flow = "connections:\n  rail: {uut_pin: VOUT, instrument_role: dmm}\n"
    assert _added(flow, ("connections",), "gnd", _NEW) == flow + (
        '  gnd: {uut_pin: TP_GND, instrument_role: dmm, instrument_channel: "1"}\n'
    )
    # quoted where the neighbours quote what YAML does not need quoted
    quoted = 'connections:\n  rail: {uut_pin: "VOUT"}\n'
    assert _added(quoted, ("connections",), "gnd", {"uut_pin": "TP_GND"}) == quoted + (
        '  gnd: {uut_pin: "TP_GND"}\n'
    )
    # no neighbour: block for more than two settings, else one line
    assert _added("name: J\n", (), "connections", {"gnd": _NEW}) == (
        "name: J\nconnections:\n  gnd:\n    uut_pin: TP_GND\n    instrument_role: dmm\n"
        '    instrument_channel: "1"\n'
    )
    assert _added("connections: {}\n", ("connections",), "g", {"uut_pin": "on"}) == (
        'connections:\n  g: {uut_pin: "on"}\n'
    )
    # an empty entry, filled, is written like the entries beside it
    empty = "connections:\n  rail:\n    uut_pin: VOUT\n  gnd: {}\n"
    content = {"connections": {"rail": {"uut_pin": "VOUT"}, "gnd": {"uut_pin": "TP_GND"}}}
    assert store.patched_definition_text(empty, content, Path("f.yaml")) == (
        "connections:\n  rail:\n    uut_pin: VOUT\n  gnd:\n    uut_pin: TP_GND\n"
    )
    # list items, and a list below a new key, keep the file's way
    rows = "sites:\n  - name: left\n    uut_resource_name: a\n"
    content = {"sites": [{"name": "left", "uut_resource_name": "a"}, {"name": "right"}]}
    assert store.patched_definition_text(rows, content, Path("f.yaml")) == (
        rows + "  - name: right\n"
    )


def test_a_new_wire_from_the_editor_is_a_block(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "fixtures").mkdir()
    (tmp_path / "fixtures" / "jig.yaml").write_text(_BLOCK, encoding="utf-8")
    ws = Workspace(tmp_path)
    ws.open("fixture", "jig")
    from testerkit.editing import SetValue

    ws.change("w", [SetValue(kind="fixture", id="jig", path=("connections", "gnd"), value=_NEW)])
    assert "  gnd:\n    uut_pin: TP_GND\n" in ws.text("fixture", "jig")


@pytest.mark.parametrize("folder", ["stations", "parts", "fixtures", "instruments", "sequences"])
def test_a_file_that_is_not_yaml_is_named(
    folder: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "testerkit.yaml").write_text("name: demo\n", encoding="utf-8")
    (tmp_path / folder).mkdir()
    (tmp_path / folder / "broken.yaml").write_text("name: [\n", encoding="utf-8")
    with pytest.raises(ConfigError) as raised:
        store.read_yaml(tmp_path / folder / "broken.yaml")
    assert raised.value.line == 2
    result = CliRunner().invoke(validate, [str(tmp_path)])
    assert result.exit_code == 1, result.output
    assert f"{folder}/broken.yaml" in result.output
    assert not result.exception or isinstance(result.exception, SystemExit)
    assert [p.file for p in Workspace(tmp_path).problems()] == [f"{folder}/broken.yaml"]
