"""Step ``roles:`` re-point a test's role name to another station role; ``marks:`` rules (L3a-8).

Pytester subprocess runs write to the project data dir;
runs are found by a unique ``--uut-serial-number``.
"""

from __future__ import annotations

import textwrap

import pytest

from tests.test_execution.inner_run import run_pytest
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

    def test_by_helper(context, verify, instruments, settled_dmm, expected="dmm"):
        assert settled_dmm is instruments[expected]
        verify("v_rail", 3.3)
        verify("v_aux", 1.5)

    def test_by_rig(context, verify, instruments, rig, expected="dmm"):
        assert rig is instruments[expected]
        verify("v_rail", 3.3)
        verify("v_aux", 1.5)
    """
)

CONFTEST = textwrap.dedent(
    """
    import pytest

    @pytest.fixture
    def settled_dmm(dmm):
        return dmm

    @pytest.fixture(scope="session")
    def rig(dmm):
        return dmm
    """
)


def _project(pytester: pytest.Pytester, sequence: str) -> None:
    write_project(pytester, sequence, test_src=ROLE_TEST)
    (pytester.path / "stations").mkdir()
    (pytester.path / "stations" / "bench.yaml").write_text(STATION)
    pytester.makeconftest(CONFTEST)


ARGS = ("--sequence", "buck", "--station-definition=bench", "--mock-instruments")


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


def test_a_helper_fixture_that_takes_the_role_follows_the_re_point(
    pytester: pytest.Pytester,
) -> None:
    _project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: meter_a
    test: tests/test_rail.py::test_by_helper
  - name: meter_b
    test: tests/test_rail.py::test_by_helper
    roles: {{dmm: dmm_b}}
    params: {{expected: dmm_b}}
""",
    )
    result, _, _ = run_sequence(pytester, *ARGS, want=2)
    result.assert_outcomes(passed=2)


def test_a_session_fixture_that_takes_a_re_pointed_role_is_a_load_error(
    pytester: pytest.Pytester,
) -> None:
    _project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: meter_a
    test: tests/test_rail.py::test_by_rig
  - name: meter_b
    test: tests/test_rail.py::test_by_rig
    roles: {{dmm: dmm_b}}
""",
    )
    result = run_pytest(pytester, *ARGS)
    assert result.ret != 0
    out = "\n".join(result.outlines + result.errlines)
    assert "steps.meter_b.roles.dmm" in out
    assert "`rig`" in out
    assert "session" in out


def test_a_session_fixture_is_fine_when_the_role_is_not_re_pointed(
    pytester: pytest.Pytester,
) -> None:
    _project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: meter_a
    test: tests/test_rail.py::test_by_rig
""",
    )
    result, _, _ = run_sequence(pytester, *ARGS, want=1)
    result.assert_outcomes(passed=1)


def test_declared_roles_are_the_only_targets(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        f"""
roles: [dmm]
{DEFAULTS}
steps:
  - name: meter_b
    test: tests/test_rail.py::test_rail
    roles: {{dmm: dmm_b}}
""",
    )
    result = run_pytest(pytester, *ARGS)
    assert result.ret != 0
    out = "\n".join(result.outlines + result.errlines)
    assert "`dmm_b` is not a role of the sequence" in out
    assert "dmm" in out


def test_declared_roles_are_re_pointed_by_name(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        f"""
roles: [dmm, dmm_b]
{DEFAULTS}
steps:
  - name: meter_b
    test: tests/test_rail.py::test_rail
    roles: {{dmm: dmm_b}}
    params: {{expected: dmm_b}}
""",
    )
    result, _, _ = run_sequence(pytester, *ARGS, want=1)
    result.assert_outcomes(passed=1)


def test_a_declared_role_the_station_lacks_is_a_load_error(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        f"""
roles: [dmm, scope]
{DEFAULTS}
steps:
  - name: meter_a
    test: tests/test_rail.py::test_rail
""",
    )
    result = run_pytest(pytester, *ARGS)
    assert result.ret != 0
    out = "\n".join(result.outlines + result.errlines)
    assert "`scope` is not a role of station" in out
    assert "'bench'" in out


def test_an_unbound_role_names_the_profile_mapping(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        f"""
roles: [dmm]
{DEFAULTS}
steps:
  - name: meter_a
    test: tests/test_rail.py::test_rail
""",
    )
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "profiles").mkdir(exist_ok=True)
    (pytester.path / "profiles" / "bench_p.yaml").write_text("sequence: buck\nroles: {dmm: dmm2}\n")
    result = run_pytest(
        pytester, "--test-profile=bench_p", "--station-definition=bench", "--mock-instruments"
    )
    assert result.ret != 0
    out = "\n".join(result.outlines + result.errlines)
    assert "`dmm` -> `dmm2` (profile `bench_p` `roles:`) is not a role of station 'bench'" in out
    assert "profile `bench_p`" in out.split("Fix:")[-1]
    assert "bench_p.yaml" in out and "roles.dmm:" in out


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
    result = run_pytest(pytester, *ARGS)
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
    result = run_pytest(pytester, *ARGS)
    assert result.ret != 0
    assert "does not request the role `psu`" in "\n".join(result.outlines + result.errlines)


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
    result = run_pytest(pytester, "--sequence", "buck")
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
