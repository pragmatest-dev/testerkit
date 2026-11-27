"""Step ``roles:`` re-point a test's role name to another station role; ``marks:`` rules (L3a-8).

Pytester subprocess runs write to the project data dir; runs are found by a unique ``--uut-serial``.
"""

from __future__ import annotations

import textwrap

import pytest

from tests.test_execution.test_sequence_run import run_sequence, write_project
from tests.test_execution.test_sequence_sweeps import DEFAULTS

pytest_plugins = ["pytester"]

STATION = """\
name: Bench
instruments:
  dmm:
    type: dmm
    driver: builtins.object
    resource_name: "FAKE::A"
  dmm_b:
    type: dmm
    driver: builtins.object
    resource_name: "FAKE::B"
"""

ROLE_TEST = textwrap.dedent(
    """
    def test_rail(context, verify, instruments, dmm, expected="dmm"):
        assert dmm is instruments[expected]
        verify("v_rail", 3.3)
        verify("v_aux", 1.5)

    def test_by_call(context, verify, instruments, instrument, expected="dmm"):
        assert instrument("dmm") is instruments[expected]
        verify("v_rail", 3.3)
        verify("v_aux", 1.5)
    """
)

CONFTEST = textwrap.dedent(
    """
    import pytest

    @pytest.fixture(scope="session", autouse=True)
    def session_user_of_dmm(dmm, instruments):
        assert dmm is instruments["dmm"]
    """
)


def _project(pytester: pytest.Pytester, sequence: str) -> None:
    write_project(pytester, sequence, test_src=ROLE_TEST)
    (pytester.path / "stations").mkdir()
    (pytester.path / "stations" / "bench.yaml").write_text(STATION)
    pytester.makeconftest(CONFTEST)


ARGS = ("--sequence", "buck", "--station=bench", "--mock-instruments")


def test_one_test_runs_against_two_station_roles_as_two_steps(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: meter_a
    test: tests/test_rail.py::test_rail
  - name: meter_b
    test: tests/test_rail.py::test_rail
    roles: {{dmm: dmm_b}}
    params: {{expected: dmm_b}}
  - name: call_b
    test: tests/test_rail.py::test_by_call
    roles: {{dmm: dmm_b}}
    params: {{expected: dmm_b}}
""",
    )
    result, _, _ = run_sequence(pytester, *ARGS, want=3)
    result.assert_outcomes(passed=3)


def test_the_target_must_be_a_station_role(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: meter_b
    test: tests/test_rail.py::test_rail
    roles: {{dmm: nope}}
""",
    )
    result = pytester.runpytest_subprocess(*ARGS)
    assert result.ret != 0
    out = "\n".join(result.outlines + result.errlines)
    assert "`nope` is not a role of the station" in out
    assert "dmm, dmm_b" in out


def test_the_test_must_use_the_role_name(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: meter_b
    test: tests/test_rail.py::test_rail
    roles: {{psu: dmm_b}}
""",
    )
    result = pytester.runpytest_subprocess(*ARGS)
    assert result.ret != 0
    assert "does not use the role name `psu`" in "\n".join(result.outlines + result.errlines)


def test_usefixtures_in_marks_is_a_load_error(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    marks: [{{usefixtures: [x]}}]
""",
    )
    result = pytester.runpytest_subprocess("--sequence", "buck")
    assert result.ret != 0
    assert "`usefixtures` can't be added from config" in "\n".join(
        result.outlines + result.errlines
    )


def test_a_step_mark_is_prepended_so_it_beats_the_code(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    marks: [{{slow: config}}]
""",
        test_src=textwrap.dedent(
            """
            import pytest

            @pytest.mark.slow("code")
            def test_rail(request, verify):
                assert request.node.get_closest_marker("slow").args == ("config",)
                verify("v_rail", 3.3)
                verify("v_aux", 1.5)
            """
        ),
    )
    result, _, _ = run_sequence(pytester, "--sequence", "buck", want=1)
    result.assert_outcomes(passed=1)
