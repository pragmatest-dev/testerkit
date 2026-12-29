"""A sequence's ``parts:`` holds the run to the parts it is for (Y332)."""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit.cli.validate import validate_project
from testerkit.config_errors import ConfigError
from testerkit.store import load_sequence
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import DEFAULTS, write_project

pytest_plugins = ["pytester"]

LISTED = f"""
{DEFAULTS}
parts: [sensor]
steps:
  - {{name: rail, test: "tests/test_rail.py::test_rail"}}
"""
CALLING = f"""
{DEFAULTS}
steps:
  - {{name: inner, sequence: listed}}
"""
REFUSED = "part 'other' is not in the `parts:` list of sequence"


def _write_parts(root: Path) -> None:
    (root / "parts").mkdir(exist_ok=True)
    for name, extra in [("sensor", ""), ("sensor_b", "base: sensor\n"), ("other", "")]:
        (root / "parts" / f"{name}.yaml").write_text(f"part_number: {name}\n{extra}")


@pytest.mark.parametrize("sequence", [LISTED, CALLING], ids=["own", "called"])
def test_another_part_is_refused(pytester: pytest.Pytester, sequence: str) -> None:
    write_project(pytester, sequence)
    (pytester.path / "sequences" / "listed.yaml").write_text(LISTED)
    _write_parts(pytester.path)
    result = run_pytest(pytester, "--sequence", "buck", "--uut-part-number", "other")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert REFUSED in result.stderr.str()


@pytest.mark.parametrize("part", ["sensor", "sensor_b"])
def test_a_listed_part_and_one_built_on_it_are_allowed(
    pytester: pytest.Pytester, part: str
) -> None:
    write_project(pytester, LISTED)
    _write_parts(pytester.path)
    args = ("--collect-only", "--sequence", "buck", "--uut-part-number", part)
    assert run_pytest(pytester, *args).ret == pytest.ExitCode.OK


def test_a_run_with_no_part_warns_and_goes_on(pytester: pytest.Pytester) -> None:
    write_project(pytester, LISTED)
    with pytest.warns(UserWarning, match="lists `parts:` .* and this run has no part"):
        assert run_pytest(pytester, "--sequence", "buck").ret == pytest.ExitCode.OK


def test_an_empty_list_is_an_error(tmp_path: Path) -> None:
    file = tmp_path / "empty.yaml"
    file.write_text("parts: []\nsteps: []\n")
    with pytest.raises(ConfigError, match="empty list"):
        load_sequence(file)


def test_validate_reports_a_missing_part_and_a_profile_with_none_in_common(
    tmp_path: Path,
) -> None:
    files = {
        "testerkit.yaml": "name: demo\n",
        "tests/test_rail.py": "def test_rail():\n    pass\n",
        "sequences/listed.yaml": "parts: [sensor]\n"
        "steps:\n  - {name: rail, test: 'tests/test_rail.py::test_rail'}\n",
        "sequences/gone.yaml": "parts: [nothing]\n"
        "steps:\n  - {name: rail, test: 'tests/test_rail.py::test_rail'}\n",
        "fixtures/nest.yaml": "parts: [other]\nconnections: {}\n",
        "fixtures/variant.yaml": "parts: [sensor_b]\nconnections: {}\n",
        "profiles/bad.yaml": "sequence: listed\nfixture: nest\n",
        "profiles/good.yaml": "sequence: listed\nfixture: variant\n",
    }
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text(text)
    _write_parts(tmp_path)
    results = {r.file: r for r in validate_project(tmp_path).files}
    assert "'nothing' is listed but no part definition" in str(
        results["sequences/gone.yaml"].errors
    )
    assert "no part is in every `parts:` list" in str(results["profiles/bad.yaml"].errors)
    assert results["profiles/good.yaml"].errors == []
