"""A limit that names a characteristic the part lacks is certain before the run."""

from __future__ import annotations

import textwrap
from uuid import uuid4

import pytest
from click.testing import CliRunner

from testerkit.cli import main
from tests.test_execution.inner_run import INI, run_pytest

pytest_plugins = ["pytester"]

_PART = """
name: Board
characteristics:
  rail_3v3: {function: dc_voltage, direction: output, unit: V, pin: VOUT,
             bands: [{nominal: 3.3}]}
pins:
  VOUT: {designator: "1", net: VOUT}
"""


def _project(pytester: pytest.Pytester, test: str, sequence: str = "") -> None:
    pytester.makeini(INI)
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "parts").mkdir()
    (pytester.path / "parts" / "board.yaml").write_text(_PART)
    pytester.makepyfile(test_rail=textwrap.dedent(test))
    if sequence:
        (pytester.path / "sequences").mkdir()
        (pytester.path / "sequences" / "rail.yaml").write_text(textwrap.dedent(sequence))


def _run(pytester: pytest.Pytester, *args: str) -> pytest.RunResult:
    return run_pytest(pytester, f"--uut-serial-number={uuid4().hex}", *args)


_TEST = """
    from pathlib import Path

    def test_first():
        Path("ran").touch()

    def test_rail(verify):
        verify("v_rail", 3.3)
"""

_LIMIT = "{characteristic: rail_3v, tolerance_pct: 2}"


@pytest.mark.parametrize(
    "where",
    ["marker", "class"],
)
def test_on_a_test_or_class_it_stops_the_run_before_the_first_step(
    pytester: pytest.Pytester, where: str
) -> None:
    mark = 'pytest.mark.testerkit_limits(v_rail={"characteristic": "rail_3v", "tolerance_pct": 2})'
    indented = textwrap.indent(textwrap.dedent(_TEST).strip(), "")
    test = f"import pytest\n{indented}\n"
    if where == "marker":
        test = test.replace("def test_rail", f"@{mark}\ndef test_rail")
    else:
        test += f"\nclass TestA:\n    pytestmark = {mark}\n\n    def test_a(self):\n        pass\n"
    _project(pytester, test)
    result = _run(pytester)
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    result.stderr.fnmatch_lines(["*'rail_3v' is not on part*did you mean 'rail_3v3'*"])
    assert not (pytester.path / "ran").exists()


def test_on_a_step_it_stops_the_run_and_at_the_top_it_warns(pytester: pytest.Pytester) -> None:
    step = f"""
        steps:
          - name: first
            test: test_rail.py::test_first
          - name: rail
            test: test_rail.py::test_rail
            limits:
              v_rail: {_LIMIT}
    """
    _project(pytester, _TEST, step)
    result = _run(pytester, "--sequence=rail")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    result.stderr.fnmatch_lines(["*'rail_3v' is not on part*"])
    assert not (pytester.path / "ran").exists()

    (pytester.path / "sequences" / "rail.yaml").write_text(
        textwrap.dedent(
            f"""
            limits:
              v_other: {_LIMIT}
            steps:
              - name: first
                test: test_rail.py::test_first
            """
        )
    )
    result = _run(pytester, "--sequence=rail")
    result.assert_outcomes(passed=1)
    assert "'rail_3v' is not on part" in result.stdout.str() + result.stderr.str()


def test_validate_says_the_same(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        _TEST,
        f"""
        limits:
          v_other: {_LIMIT}
        steps:
          - name: rail
            test: test_rail.py::test_rail
        """,
    )
    at_the_top = CliRunner().invoke(main, ["validate", str(pytester.path)])
    assert at_the_top.exit_code == 0, at_the_top.output
    assert "'rail_3v' is not on part" in at_the_top.output

    (pytester.path / "sequences" / "rail.yaml").write_text(
        textwrap.dedent(
            """
            steps:
              - name: rail
                test: test_rail.py::test_rail
                limits:
                  v_rail: {characteristic: rail_3v, low: 1, high: 4, unit: V}
            """
        )
    )
    on_the_step = CliRunner().invoke(main, ["validate", str(pytester.path)])
    assert on_the_step.exit_code != 0, on_the_step.output
    assert "'rail_3v' is not on part" in on_the_step.output
