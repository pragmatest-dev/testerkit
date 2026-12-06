"""``testerkit sequence list`` and ``sequence show <name>`` (Y136)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from testerkit.cli import main

_BUCK = """\
params: {temp: 25, vin: 5.0}
steps:
  - name: rail
    description: Output rail at nominal input
    test: tests/test_rail.py::test_rail
  - name: idle
    test: tests/test_rail.py::test_idle
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "sequences").mkdir()
    (tmp_path / "sequences" / "buck.yaml").write_text(_BUCK)
    (tmp_path / "sequences" / "plain.yaml").write_text(
        "steps:\n  - {name: a, test: tests/test_a.py::test_a}\n"
    )
    return tmp_path


def _invoke(*args: str):
    return CliRunner().invoke(main, list(args))


def test_list_prints_each_id_with_its_interface(project: Path) -> None:
    result = _invoke("sequence", "list")

    assert result.exit_code == 0
    assert result.output.splitlines() == ["buck(temp=25, vin=5.0)", "plain()"]


def test_list_json_has_sequences_and_problems(project: Path) -> None:
    (project / "sequences" / "broken.yaml").write_text("steps: [unclosed\n")

    result = _invoke("sequence", "list", "--json")

    assert result.exit_code == 0
    body = json.loads(result.output)
    assert body["sequences"] == [
        {
            "id": "buck",
            "interface": "buck(temp=25, vin=5.0)",
            "description": None,
            "step_count": 2,
        },
        {"id": "plain", "interface": "plain()", "description": None, "step_count": 1},
    ]
    assert [p["id"] for p in body["problems"]] == ["broken"]


def test_list_with_no_sequences_says_how_to_add_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    result = _invoke("sequence", "list")

    assert result.exit_code == 0
    assert "sequences/<name>.yaml" in result.output


def test_show_prints_params_and_steps_with_descriptions(project: Path) -> None:
    result = _invoke("sequence", "show", "buck")

    assert result.exit_code == 0
    assert result.output.splitlines() == [
        "sequence: buck(temp=25, vin=5.0)",
        "params:",
        "  temp: 25",
        "  vin: 5.0",
        "steps:",
        "  rail  (tests/test_rail.py::test_rail)",
        "    Output rail at nominal input",
        "  idle  (tests/test_rail.py::test_idle)",
    ]


def test_show_prints_the_sequences_own_description(project: Path) -> None:
    (project / "sequences" / "described.yaml").write_text(
        "description: Buck converter bring-up\nsteps:\n  - {name: a, test: t.py::t}\n"
    )

    result = _invoke("sequence", "show", "described")

    assert result.exit_code == 0
    assert result.output.splitlines()[:2] == [
        "sequence: described()",
        "  Buck converter bring-up",
    ]


def test_show_unknown_sequence_exits_1(project: Path) -> None:
    result = _invoke("sequence", "show", "nope")

    assert result.exit_code == 1
    assert "Sequence not found: nope" in result.output


def test_show_a_file_that_does_not_load_exits_1_with_its_error(project: Path) -> None:
    (project / "sequences" / "bad.yaml").write_text("id: bad\nsteps: []\n")

    result = _invoke("sequence", "show", "bad")

    assert result.exit_code == 1
    assert "no id key" in result.output
