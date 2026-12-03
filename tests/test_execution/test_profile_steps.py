"""A profile's ``steps:`` overrides the steps of its sequence, and the tests of a plain run."""

from __future__ import annotations

import textwrap

import pytest

from tests.test_execution.test_sequence_run import (
    DEFAULTS,
    TEST_RAIL,
    run_sequence,
    write_project,
)

pytest_plugins = ["pytester"]

TWO_STEPS = f"""
{DEFAULTS}
steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
  - name: rail_b
    test: tests/test_rail.py::test_rail
"""


def _profile(pytester: pytest.Pytester, text: str, name: str = "p", **project: str) -> None:
    extra = "".join(f"{key}: {value}\n" for key, value in project.items())
    (pytester.path / "testerkit.yaml").write_text(f"name: demo\n{extra}")
    (pytester.path / "profiles").mkdir(exist_ok=True)
    (pytester.path / "profiles" / f"{name}.yaml").write_text(textwrap.dedent(text))


def _output(result: pytest.RunResult) -> str:
    return result.stdout.str() + result.stderr.str()


def test_a_profile_limit_replaces_the_sequence_limit_for_that_step_only(
    pytester: pytest.Pytester,
) -> None:
    write_project(pytester, TWO_STEPS)
    _profile(
        pytester,
        """
        sequence: buck
        steps:
          rail_a:
            limits:
              v_rail: {low: 9.0, high: 10.0, unit: V}
        """,
    )
    result, _, rows = run_sequence(pytester, "--test-profile=p", want=2)
    by_name = {r.step_name: r.outcome for r in rows}
    assert by_name == {"rail_a": "failed", "rail_b": "passed"}
    assert result.ret != 0


def test_a_profile_key_matching_no_step_is_an_error_naming_the_steps(
    pytester: pytest.Pytester,
) -> None:
    write_project(pytester, TWO_STEPS)
    _profile(pytester, "sequence: buck\nsteps:\n  rail_c: {skip: true}\n")
    result = pytester.runpytest_subprocess("--test-profile=p", "--collect-only")
    out = _output(result)
    assert result.ret != 0
    assert "rail_c" in out
    assert "rail_a" in out


def test_a_key_narrowed_away_by_k_is_silent_but_a_typo_is_not(pytester: pytest.Pytester) -> None:
    write_project(pytester, TWO_STEPS)
    _profile(pytester, "sequence: buck\nsteps:\n  rail_b: {retry: {max_retries: 1}}\n")
    narrowed = pytester.runpytest_subprocess("--test-profile=p", "-k", "rail_a", "--collect-only")
    assert narrowed.ret == 0, _output(narrowed)
    _profile(pytester, "sequence: buck\nsteps:\n  rail_typo: {skip: true}\n")
    typo = pytester.runpytest_subprocess("--test-profile=p", "-k", "rail_a", "--collect-only")
    assert typo.ret != 0
    assert "rail_typo" in _output(typo)


def test_skip_true_skips_the_step_naming_the_profile(pytester: pytest.Pytester) -> None:
    write_project(pytester, TWO_STEPS)
    _profile(pytester, "sequence: buck\nsteps:\n  rail_b: {skip: true}\n")
    result, _, rows = run_sequence(pytester, "--test-profile=p", want=2)
    by_name = {r.step_name: r for r in rows}
    assert by_name["rail_a"].outcome == "passed"
    assert by_name["rail_b"].outcome == "skipped"
    assert "p" in (by_name["rail_b"].message or "")
    result.assert_outcomes(passed=1, deselected=1)


def test_profile_on_fail_replaces_the_sequence_default_but_not_a_steps_own(
    pytester: pytest.Pytester,
) -> None:
    sequence = f"""
{DEFAULTS}
on_fail: continue
steps:
  - name: bad
    test: tests/test_rail.py::test_bad
  - name: after
    test: tests/test_rail.py::test_rail
"""
    test_src = TEST_RAIL + textwrap.dedent(
        """
        def test_bad(context, verify):
            verify("v_rail", 9.9)
        """
    )
    write_project(pytester, sequence, test_src=test_src)
    _profile(pytester, "sequence: buck\non_fail: stop\n")
    _, _, rows = run_sequence(pytester, "--test-profile=p", want=1)
    assert [(r.step_name, r.outcome) for r in rows] == [("bad", "failed")]


def test_a_steps_own_on_fail_wins_over_the_profile(pytester: pytest.Pytester) -> None:
    sequence = f"""
{DEFAULTS}
steps:
  - name: bad
    on_fail: continue
    test: tests/test_rail.py::test_bad
  - name: after
    test: tests/test_rail.py::test_rail
"""
    test_src = TEST_RAIL + textwrap.dedent(
        """
        def test_bad(context, verify):
            verify("v_rail", 9.9)
        """
    )
    write_project(pytester, sequence, test_src=test_src)
    _profile(pytester, "sequence: buck\non_fail: stop\n")
    _, _, rows = run_sequence(pytester, "--test-profile=p", want=2)
    by_name = {r.step_name: r.outcome for r in rows}
    assert by_name == {"bad": "failed", "after": "passed"}


def test_a_plain_run_profile_overrides_a_test_by_name(pytester: pytest.Pytester) -> None:
    pytester.makeini("[pytest]\naddopts = -p no:testerkit -p testerkit.pytest_plugin\n")
    pytester.makepyfile(test_seq="def test_m(verify):\n    verify('m', 7)\n")
    _profile(
        pytester,
        "steps:\n  test_m:\n    limits:\n      m: {low: 0, high: 5}\n",
        default_profile="p",
    )
    pytester.runpytest_subprocess().assert_outcomes(failed=1)


def test_a_plain_run_key_matching_no_test_is_an_error(pytester: pytest.Pytester) -> None:
    pytester.makeini("[pytest]\naddopts = -p no:testerkit -p testerkit.pytest_plugin\n")
    pytester.makepyfile(test_seq="def test_m():\n    pass\n")
    _profile(pytester, "steps:\n  test_nope: {skip: true}\n", default_profile="p")
    result = pytester.runpytest_subprocess()
    assert result.ret != 0
    assert "test_nope" in _output(result)


def test_a_plain_run_key_a_k_expression_narrowed_away_is_silent(
    pytester: pytest.Pytester,
) -> None:
    pytester.makeini("[pytest]\naddopts = -p no:testerkit -p testerkit.pytest_plugin\n")
    pytester.makepyfile(test_seq="def test_m():\n    pass\n\ndef test_n():\n    pass\n")
    _profile(pytester, "steps:\n  test_n: {skip: true}\n", default_profile="p")
    result = pytester.runpytest_subprocess("-k", "test_m")
    result.assert_outcomes(passed=1)


PLAIN_INI = "[pytest]\naddopts = -p no:testerkit -p testerkit.pytest_plugin\n"


def test_a_plain_run_class_method_key_overrides_that_method(pytester: pytest.Pytester) -> None:
    pytester.makeini(PLAIN_INI)
    pytester.makepyfile(
        test_seq="class TestA:\n    def test_m(self, verify):\n        verify('m', 7)\n"
        "class TestB:\n    def test_m(self, verify):\n        verify('m', 7)\n"
    )
    _profile(
        pytester,
        "steps:\n  TestA/test_m:\n    limits:\n      m: {low: 0, high: 5}\n"
        "  TestB/test_m:\n    limits:\n      m: {low: 0, high: 9}\n",
        default_profile="p",
    )
    pytester.runpytest_subprocess().assert_outcomes(failed=1, passed=1)


def test_a_plain_run_node_id_key_overrides_that_test(pytester: pytest.Pytester) -> None:
    pytester.makeini(PLAIN_INI)
    pytester.makepyfile(test_seq="def test_m(verify):\n    verify('m', 7)\n")
    _profile(
        pytester,
        "steps:\n  test_seq.py::test_m:\n    limits:\n      m: {low: 0, high: 5}\n",
        default_profile="p",
    )
    pytester.runpytest_subprocess().assert_outcomes(failed=1)


def test_a_plain_run_name_matching_two_tests_names_the_node_ids(
    pytester: pytest.Pytester,
) -> None:
    pytester.makeini(PLAIN_INI)
    pytester.makepyfile(test_a="def test_m():\n    pass\n", test_b="def test_m():\n    pass\n")
    _profile(pytester, "steps:\n  test_m: {skip: true}\n", default_profile="p")
    out = _output(pytester.runpytest_subprocess())
    assert "matches 2 tests" in out
    assert "test_a.py::test_m" in out and "test_b.py::test_m" in out


def test_with_a_test_path_a_key_naming_a_test_in_another_file_is_silent(
    pytester: pytest.Pytester,
) -> None:
    pytester.makeini(PLAIN_INI)
    pytester.makepyfile(test_a="def test_m():\n    pass\n", test_b="def test_n():\n    pass\n")
    _profile(pytester, "steps:\n  test_n: {skip: true}\n", default_profile="p")
    pytester.runpytest_subprocess("test_a.py").assert_outcomes(passed=1)


def test_with_a_test_path_a_key_naming_no_test_anywhere_is_an_error(
    pytester: pytest.Pytester,
) -> None:
    pytester.makeini(PLAIN_INI)
    pytester.makepyfile(test_a="def test_m():\n    pass\n", test_b="def test_n():\n    pass\n")
    _profile(pytester, "steps:\n  test_typo: {skip: true}\n", default_profile="p")
    result = pytester.runpytest_subprocess("test_a.py")
    assert result.ret != 0
    assert "test_typo" in _output(result)


def test_a_k_narrowed_key_is_silent_but_a_typo_is_an_error(pytester: pytest.Pytester) -> None:
    pytester.makeini(PLAIN_INI)
    pytester.makepyfile(test_seq="def test_m():\n    pass\n\ndef test_n():\n    pass\n")
    _profile(pytester, "steps:\n  test_n: {skip: true}\n", default_profile="p")
    pytester.runpytest_subprocess("-k", "test_m").assert_outcomes(passed=1)
    _profile(pytester, "steps:\n  test_typo: {skip: true}\n", default_profile="p")
    result = pytester.runpytest_subprocess("-k", "test_m")
    assert result.ret != 0
    assert "test_typo" in _output(result)


def test_a_plain_run_skip_marks_the_test_skipped(pytester: pytest.Pytester) -> None:
    pytester.makeini("[pytest]\naddopts = -p no:testerkit -p testerkit.pytest_plugin\n")
    pytester.makepyfile(test_seq="def test_m():\n    pass\n\ndef test_n():\n    pass\n")
    _profile(pytester, "steps:\n  test_n: {skip: true}\n", default_profile="p")
    pytester.runpytest_subprocess().assert_outcomes(passed=1, skipped=1)


def test_a_call_cycle_with_profile_steps_is_a_readable_error(pytester: pytest.Pytester) -> None:
    write_project(pytester, "steps:\n  - {name: down, sequence: other}\n")
    (pytester.path / "sequences" / "other.yaml").write_text(
        "steps:\n  - {name: back, sequence: buck}\n"
    )
    _profile(pytester, "sequence: buck\nsteps:\n  down: {skip: true}\n")
    out = _output(pytester.runpytest_subprocess("--test-profile=p"))
    assert "buck -> other -> buck" in out
    assert "RecursionError" not in out


def test_a_profile_override_the_step_could_not_have_is_a_load_error(
    pytester: pytest.Pytester,
) -> None:
    write_project(pytester, TWO_STEPS)
    _profile(pytester, "sequence: buck\nsteps:\n  rail_a:\n    on_fail: propagate\n")
    result = pytester.runpytest_subprocess("--test-profile=p")
    out = _output(result)
    assert result.ret != 0
    assert "steps.rail_a" in out
    assert "profile 'p'" in out
