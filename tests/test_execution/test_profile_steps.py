"""A profile's ``steps:`` overrides the steps of its sequence, and the tests of a plain run."""

from __future__ import annotations

import textwrap
import uuid

import pytest
import yaml
from click.testing import CliRunner

from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepsQuery
from testerkit.cli.validate import validate
from testerkit.config_errors import ConfigError
from testerkit.execution.profile_steps import check_profile
from testerkit.models.project import ProfileConfig
from tests.test_execution.test_sequence_run import (
    DEFAULTS,
    TEST_RAIL,
    read_back,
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


def _b_skipped(value: str) -> str:
    """TWO_STEPS with ``skip: <value>`` on ``rail_b``."""
    return f"{TWO_STEPS}    skip: {value}\n"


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
    assert by_name["rail_b"].message == "skipped by profile p"
    result.assert_outcomes(passed=1, skipped=1)


def test_a_sequence_skip_records_the_sequence_and_reason(pytester: pytest.Pytester) -> None:
    write_project(pytester, _b_skipped('"no load fitted"'))
    result, _, rows = run_sequence(pytester, "--sequence", "buck", want=2)
    by_name = {r.step_name: r for r in rows}
    assert by_name["rail_a"].outcome == "passed"
    assert by_name["rail_b"].outcome == "skipped"
    assert by_name["rail_b"].message == "skipped by sequence buck: no load fitted"
    result.assert_outcomes(passed=1, skipped=1)


def test_a_profile_skip_reason_is_recorded(pytester: pytest.Pytester) -> None:
    write_project(pytester, TWO_STEPS)
    _profile(pytester, 'sequence: buck\nsteps:\n  rail_b: {skip: "bench has no load"}\n')
    _, _, rows = run_sequence(pytester, "--test-profile=p", want=2)
    by_name = {r.step_name: r for r in rows}
    assert by_name["rail_b"].message == "skipped by profile p: bench has no load"


def test_a_session_whose_steps_are_all_skipped_records_a_skipped_run(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
    skip: true
  - name: rail_b
    test: tests/test_rail.py::test_rail
    skip: true
""",
    )
    result, run, rows = run_sequence(pytester, "--sequence", "buck", want=2)
    assert {r.step_name: r.outcome for r in rows} == {"rail_a": "skipped", "rail_b": "skipped"}
    assert {r.message for r in rows} == {"skipped by sequence buck"}
    assert run.outcome == "skipped"
    assert result.ret == 0


def test_collect_only_on_an_all_skipped_sequence_records_no_run(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
    skip: true
""",
    )
    serial = uuid.uuid4().hex
    result = pytester.runpytest_subprocess(
        "--sequence", "buck", "--collect-only", f"--uut-serial={serial}"
    )
    assert result.ret == 0
    with RunsQuery() as rq:
        assert rq.list_recent(limit=1, serial=serial) == []


def test_a_profile_un_skips_a_sequence_skip(pytester: pytest.Pytester) -> None:
    write_project(pytester, _b_skipped("true"))
    _profile(pytester, "sequence: buck\nsteps:\n  rail_b: {skip: false}\n")
    result, _, rows = run_sequence(pytester, "--test-profile=p", want=2)
    assert {r.step_name: r.outcome for r in rows} == {"rail_a": "passed", "rail_b": "passed"}
    result.assert_outcomes(passed=2)


def test_a_profile_un_skipping_the_required_step_lets_the_requiring_step_run(
    pytester: pytest.Pytester,
) -> None:
    sequence = f"""
{DEFAULTS}
steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
    skip: true
  - name: rail_b
    test: tests/test_rail.py::test_rail
    requires: [rail_a]
"""
    write_project(pytester, sequence)
    _profile(pytester, "sequence: buck\nsteps:\n  rail_a: {skip: false}\n")
    _, _, rows = run_sequence(pytester, "--test-profile=p", want=2)
    assert {r.step_name: r.outcome for r in rows} == {"rail_a": "passed", "rail_b": "passed"}


def test_when_both_skip_the_profile_names_itself(pytester: pytest.Pytester) -> None:
    write_project(pytester, _b_skipped('"a"'))
    _profile(pytester, 'sequence: buck\nsteps:\n  rail_b: {skip: "b"}\n')
    _, _, rows = run_sequence(pytester, "--test-profile=p", want=2)
    by_name = {r.step_name: r for r in rows}
    assert by_name["rail_b"].message == "skipped by profile p: b"


def test_a_skip_inside_a_called_sequence_names_the_callee(pytester: pytest.Pytester) -> None:
    _call_then_run_project(pytester)
    (pytester.path / "sequences" / "called.yaml").write_text(
        CALLED.replace(
            "    test: tests/test_rail.py::test_rail\n",
            "    test: tests/test_rail.py::test_rail\n    skip: true\n",
        )
    )
    _, _, rows = run_sequence(pytester, "--sequence", "buck", want=2)
    by_path = {r.step_path: r for r in rows}
    assert by_path["down/rail"].outcome == "skipped"
    assert by_path["down/rail"].message == "skipped by sequence called"
    assert by_path["after"].outcome == "passed"


def test_a_profile_skipped_call_skips_its_steps_naming_the_profile(
    pytester: pytest.Pytester,
) -> None:
    _call_then_run_project(pytester)
    _profile(pytester, "sequence: buck\nsteps:\n  down: {skip: true}\n")
    _, _, rows = run_sequence(pytester, "--test-profile=p", want=3)
    assert {r.step_path for r in rows} == {"down", "down/rail", "after"}
    for row in rows:
        if row.step_path == "after":
            assert row.outcome == "passed"
            continue
        assert row.outcome == "skipped"
        assert row.message == "skipped by profile p"


def test_a_sequence_skipping_a_required_step_skips_the_requiring_step(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    sequence = f"""
{DEFAULTS}
steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
    skip: true
  - name: rail_b
    test: tests/test_rail.py::test_rail
    requires: [rail_a]
"""
    write_project(pytester, sequence)
    result, _, rows = run_sequence(pytester, "--sequence", "buck", want=2)
    by_name = {r.step_name: r for r in rows}
    assert by_name["rail_a"].message == "skipped by sequence buck"
    assert by_name["rail_b"].outcome == "skipped"
    assert "requires 'rail_a', which was skipped" in (by_name["rail_b"].message or "")
    monkeypatch.chdir(pytester.path)
    checked = CliRunner().invoke(validate, ["sequences/buck.yaml"])
    assert "FAIL" not in checked.output
    assert "rail_b: skipped, requires 'rail_a', which was skipped" in checked.output


def test_un_skipping_a_step_that_requires_a_skipped_one_skips_it_anyway(
    pytester: pytest.Pytester,
) -> None:
    sequence = f"""
{DEFAULTS}
steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
    skip: true
  - name: rail_b
    test: tests/test_rail.py::test_rail
    requires: [rail_a]
    skip: true
"""
    write_project(pytester, sequence)
    _profile(pytester, "sequence: buck\nsteps:\n  rail_b: {skip: false}\n")
    _, _, rows = run_sequence(pytester, "--test-profile=p", want=2)
    by_name = {r.step_name: r for r in rows}
    assert by_name["rail_b"].outcome == "skipped"
    assert "requires 'rail_a', which was skipped" in (by_name["rail_b"].message or "")


def test_a_profile_un_skip_inside_a_skipped_call_does_not_run_and_is_no_error(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    _call_then_run_project(pytester)
    _profile(pytester, "sequence: buck\nsteps:\n  down: {skip: true}\n  down/rail: {skip: false}\n")
    result, _, rows = run_sequence(pytester, "--test-profile=p", want=3)
    assert "un-skips a step of call" not in _output(result)
    assert result.ret == 0
    by_path = {r.step_path: r for r in rows}
    assert by_path["down/rail"].outcome == "skipped"
    assert by_path["after"].outcome == "passed"
    monkeypatch.chdir(pytester.path)
    checked = CliRunner().invoke(validate, ["profiles/p.yaml"])
    assert "FAIL" not in checked.output
    assert "down/rail: not run, skipped by profile p (call down)" in checked.output


def test_a_call_row_keeps_a_reason_only_when_the_call_itself_is_skipped(
    pytester: pytest.Pytester,
) -> None:
    _call_then_run_project(pytester)
    # Its only step is skipped by the sequence; the call itself states no skip.
    (pytester.path / "sequences" / "called.yaml").write_text(
        CALLED.replace(
            "    test: tests/test_rail.py::test_rail\n",
            "    test: tests/test_rail.py::test_rail\n    skip: true\n",
        )
    )
    _, run, _ = run_sequence(pytester, "--sequence", "buck", want=2)
    # Read every row, including the ones with no end time: the default read hides a row that
    # never ran, which would let "no row" and "never-ran row" look alike.
    with StepsQuery() as sq:
        rows = sq.list_for_run(str(run.run_id), include_incomplete=True)
    by_path = {r.step_path: r for r in rows}
    assert by_path["down/rail"].message == "skipped by sequence called"
    assert by_path["down"].outcome == "skipped"
    assert by_path["down"].message is None


def test_a_call_whose_steps_a_profile_skips_is_skipped_with_no_message(
    pytester: pytest.Pytester,
) -> None:
    _call_then_run_project(pytester)
    _profile(pytester, "sequence: buck\nsteps:\n  down/rail: {skip: true}\n")
    serial = uuid.uuid4().hex
    pytester.runpytest_subprocess("--test-profile=p", "-v", f"--uut-serial={serial}")
    _, rows = read_back(serial, want=2)
    with StepsQuery() as sq:
        by_path = {
            r.step_path: r for r in sq.list_for_run(str(rows[0].run_id), include_incomplete=True)
        }
    assert by_path["down"].outcome == "skipped"
    assert by_path["down"].message is None
    assert "profile p" in (by_path["down/rail"].message or "")


def test_a_call_skipped_by_its_own_skip_keeps_its_reason_and_its_steps_say_call_down(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_project(
        pytester,
        f"{DEFAULTS}\nsteps:\n  - {{name: down, sequence: called, skip: true}}\n"
        "  - name: after\n    test: tests/test_rail.py::test_rail\n",
    )
    (pytester.path / "sequences" / "called.yaml").write_text(CALLED)
    _, run, _ = run_sequence(pytester, "--sequence", "buck", want=2)
    with StepsQuery() as sq:
        rows = sq.list_for_run(str(run.run_id), include_incomplete=True)
    by_path = {r.step_path: r for r in rows}
    assert by_path["down"].outcome == "skipped"
    assert by_path["down"].message == "skipped by sequence buck"
    assert by_path["down/rail"].outcome == "skipped"
    # A step of the skipped call that a profile un-skips is contained: it carries the call.
    _profile(pytester, "sequence: buck\nsteps:\n  down/rail: {skip: false}\n")
    monkeypatch.chdir(pytester.path)
    checked = CliRunner().invoke(validate, ["profiles/p.yaml"])
    assert "down/rail: not run, skipped by sequence buck (call down)" in checked.output


def test_k_on_a_skipped_step_does_not_pull_in_its_requirement(pytester: pytest.Pytester) -> None:
    sequence = f"""
{DEFAULTS}
steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
  - name: rail_b
    test: tests/test_rail.py::test_rail
    requires: [rail_a]
    skip: true
  - name: rail_c
    test: tests/test_rail.py::test_rail
"""
    write_project(pytester, sequence)
    narrowing = "rail_b or rail_c"
    result, _, rows = run_sequence(pytester, "--sequence", "buck", "-k", narrowing, want=3)
    by_name = {r.step_name: r for r in rows}
    assert by_name["rail_a"].outcome == "skipped"
    assert by_name["rail_a"].message == f"not selected (narrowed by -k {narrowing})"
    assert by_name["rail_b"].outcome == "skipped"
    assert by_name["rail_b"].message == "skipped by sequence buck"
    assert by_name["rail_c"].outcome == "passed"
    result.assert_outcomes(passed=1, skipped=1, deselected=1)


def test_marks_skip_in_a_profile_is_a_load_error(pytester: pytest.Pytester) -> None:
    write_project(pytester, TWO_STEPS)
    _profile(pytester, "sequence: buck\nsteps:\n  rail_a: {marks: [{skip: {}}]}\n")
    result = pytester.runpytest_subprocess("--test-profile=p")
    assert result.ret != 0
    assert "use the `skip:` key" in _output(result)


def test_a_code_level_skip_is_recorded_with_its_reason(pytester: pytest.Pytester) -> None:
    src = TEST_RAIL + '\n@pytest.mark.skip(reason="no hardware")\ndef test_off(): ...\n'
    write_project(
        pytester,
        f"{DEFAULTS}\nsteps:\n  - name: gated\n    test: tests/test_rail.py::test_off\n"
        "  - name: after\n    test: tests/test_rail.py::test_rail\n",
        test_src="import pytest\n" + src,
    )
    _, _, rows = run_sequence(pytester, "--sequence", "buck", want=2)
    assert [(r.step_name, r.outcome, r.message) for r in rows] == [
        ("gated", "skipped", "no hardware"),
        ("after", "passed", None),
    ]


def test_a_stated_skip_false_lifts_the_functions_own_skip(pytester: pytest.Pytester) -> None:
    src = (
        "import pytest\n"
        + TEST_RAIL
        + '\n@pytest.mark.skip(reason="no hardware")\ndef test_off(context, verify):\n'
        '    verify("v_rail", 3.3)\n'
    )
    write_project(
        pytester,
        f"{DEFAULTS}\nsteps:\n  - name: gated\n    test: tests/test_rail.py::test_off\n"
        "    skip: false\n",
        test_src=src,
    )
    result, _, rows = run_sequence(pytester, "--sequence", "buck", want=1)
    assert [(r.step_name, r.outcome) for r in rows] == [("gated", "passed")]
    result.assert_outcomes(passed=1)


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


def test_a_sequence_less_profile_with_steps_gives_way_the_default_sequence(
    pytester: pytest.Pytester,
) -> None:
    write_project(pytester, TWO_STEPS)
    pytester.makepyfile(test_plain="def test_m(verify):\n    verify('m', 7)\n")
    _profile(
        pytester,
        "steps:\n  test_m:\n    limits:\n      m: {low: 0, high: 5}\n",
        default_profile="p",
        default_sequence="buck",
    )
    out = _output(pytester.runpytest_subprocess())
    assert "sequence:  buck" not in out
    assert "test_plain.py" in out


def test_a_sequence_less_profile_with_steps_and_sequence_flag_is_an_error(
    pytester: pytest.Pytester,
) -> None:
    write_project(pytester, TWO_STEPS)
    _profile(pytester, "steps:\n  test_m: {skip: true}\n", name="bench_quick")
    result = pytester.runpytest_subprocess("--test-profile=bench_quick", "--sequence", "buck")
    assert result.ret != 0
    assert (
        "profile `bench_quick` sets steps for the plain pytest run; "
        "sequence `buck` was selected with `--sequence`. Drop one."
    ) in _output(result)


def test_a_plain_run_profile_removes_a_limit_with_null(pytester: pytest.Pytester) -> None:
    pytester.makeini(PLAIN_INI)
    pytester.makepyfile(
        test_seq="import pytest\n\n"
        "@pytest.mark.testerkit_limits(m={'low': 0, 'high': 5})\n"
        "def test_m(verify):\n    verify('m', 7)\n"
    )
    pytester.runpytest_subprocess().assert_outcomes(failed=1)
    _profile(pytester, "steps:\n  test_m:\n    limits:\n      m: null\n", default_profile="p")
    result = pytester.runpytest_subprocess()
    result.assert_outcomes(passed=1)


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
    pytester.makeini(PLAIN_INI)
    pytester.makepyfile(test_seq="def test_m():\n    pass\n\ndef test_n():\n    pass\n")
    _profile(pytester, "steps:\n  test_n: {skip: true}\n", default_profile="p")
    serial = uuid.uuid4().hex
    result = pytester.runpytest_subprocess(f"--uut-serial={serial}")
    result.assert_outcomes(passed=1, skipped=1)
    _, rows = read_back(serial, want=2)
    by_name = {r.step_name: r for r in rows}
    assert by_name["test_n"].outcome == "skipped"
    assert by_name["test_n"].message == "skipped by profile p"


def test_a_plain_run_whose_tests_are_all_skipped_records_a_skipped_run(
    pytester: pytest.Pytester,
) -> None:
    pytester.makeini(PLAIN_INI)
    pytester.makepyfile(test_seq="def test_m():\n    pass\n\ndef test_n():\n    pass\n")
    _profile(
        pytester,
        'steps:\n  test_m: {skip: true}\n  test_n: {skip: "no load"}\n',
        default_profile="p",
    )
    serial = uuid.uuid4().hex
    result = pytester.runpytest_subprocess(f"--uut-serial={serial}")
    result.assert_outcomes(skipped=2)
    assert result.ret == 0
    run, rows = read_back(serial, want=2)
    by_name = {r.step_name: r for r in rows}
    assert {r.outcome for r in rows} == {"skipped"}
    assert by_name["test_m"].message == "skipped by profile p"
    assert by_name["test_n"].message == "skipped by profile p: no load"
    assert run.outcome == "skipped"


def test_a_plain_run_skip_reason_is_recorded(pytester: pytest.Pytester) -> None:
    pytester.makeini(PLAIN_INI)
    pytester.makepyfile(test_seq="def test_m():\n    pass\n\ndef test_n():\n    pass\n")
    _profile(pytester, 'steps:\n  test_n: {skip: "flaky fixture"}\n', default_profile="p")
    serial = uuid.uuid4().hex
    pytester.runpytest_subprocess(f"--uut-serial={serial}").assert_outcomes(passed=1, skipped=1)
    _, rows = read_back(serial, want=2)
    by_name = {r.step_name: r for r in rows}
    assert by_name["test_n"].message == "skipped by profile p: flaky fixture"


def test_a_plain_run_skip_false_lifts_the_tests_own_skip(pytester: pytest.Pytester) -> None:
    pytester.makeini(PLAIN_INI)
    pytester.makepyfile(
        test_seq="import pytest\n\ndef test_m():\n    pass\n\n"
        '@pytest.mark.skip(reason="no hardware")\ndef test_n():\n    pass\n'
    )
    _profile(pytester, "steps:\n  test_n: {skip: false}\n", default_profile="p")
    pytester.runpytest_subprocess().assert_outcomes(passed=2)


def test_a_plain_runs_code_level_skip_is_recorded_with_its_reason(
    pytester: pytest.Pytester,
) -> None:
    pytester.makeini(PLAIN_INI)
    pytester.makepyfile(
        test_seq="import pytest\n\ndef test_m():\n    pass\n\n"
        '@pytest.mark.skip(reason="no hardware")\ndef test_n():\n    pass\n'
    )
    serial = uuid.uuid4().hex
    pytester.runpytest_subprocess(f"--uut-serial={serial}").assert_outcomes(passed=1, skipped=1)
    _, rows = read_back(serial, want=2)
    by_name = {r.step_name: r for r in rows}
    assert (by_name["test_n"].outcome, by_name["test_n"].message) == ("skipped", "no hardware")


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
    assert "propagate" in out
    assert "`continue` or `stop`" in out


# -- L7-2: a profile selects the sequence and sets its interface -----------------------------

VIN_TEST = textwrap.dedent(
    """
    def test_rail(context, verify, vin=5.0):
        context.observe("vin_seen", vin)
        verify("v_rail", 3.3)
        verify("v_aux", 1.5)
    """
)


def test_a_profiles_sequence_is_the_run_and_the_session_line_names_the_profile(
    pytester: pytest.Pytester,
) -> None:
    write_project(pytester, TWO_STEPS)
    _profile(pytester, "sequence: buck\n")
    result = pytester.runpytest_subprocess("--test-profile=p", "--collect-only")
    assert "sequence:  buck   (from profile p)" in "\n".join(result.outlines)


def test_sequence_flag_for_another_sequence_conflicts_with_the_profile(
    pytester: pytest.Pytester,
) -> None:
    write_project(pytester, TWO_STEPS)
    (pytester.path / "sequences" / "other.yaml").write_text(
        "steps:\n  - name: x\n    test: tests/test_rail.py::test_rail\n"
    )
    _profile(pytester, "sequence: buck\n")
    result = pytester.runpytest_subprocess("--test-profile=p", "--sequence", "other")
    out = _output(result)
    assert result.ret != 0
    assert "'other'" in out and "'p'" in out and "'buck'" in out


def test_no_sequence_flag_conflicts_with_a_profile_that_names_a_sequence(
    pytester: pytest.Pytester,
) -> None:
    write_project(pytester, TWO_STEPS)
    _profile(pytester, "sequence: buck\n")
    result = pytester.runpytest_subprocess("--test-profile=p", "--no-sequence")
    out = _output(result)
    assert result.ret != 0
    assert "--no-sequence" in out and "'p'" in out and "'buck'" in out


def test_profile_params_are_the_lowest_tier(pytester: pytest.Pytester) -> None:
    sequence = f"""
{DEFAULTS}
params: {{vin: 5.0}}
steps:
  - name: from_profile
    test: tests/test_rail.py::test_rail
    params: {{vin: {{param: vin}}}}
  - name: from_step
    test: tests/test_rail.py::test_rail
    params: {{vin: 3.3}}
"""
    write_project(pytester, sequence, test_src=VIN_TEST)
    _profile(pytester, "sequence: buck\nparams: {vin: 4.0}\n")
    _, _, rows = run_sequence(pytester, "--test-profile=p", want=2)
    assert {r.step_name: r.outcome for r in rows} == {
        "from_profile": "passed",
        "from_step": "passed",
    }
    assert {r.step_name: r.outputs["vin_seen"] for r in rows} == {
        "from_profile": 4.0,
        "from_step": 3.3,
    }


def test_validate_lists_the_steps_a_profile_skip_knocks_out(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
  - name: rail_b
    test: tests/test_rail.py::test_rail
    requires: [rail_a]
""",
    )
    _profile(pytester, "sequence: buck\nsteps:\n  rail_a: {skip: true}\n")
    monkeypatch.chdir(pytester.path)
    out = CliRunner().invoke(validate, ["profiles/p.yaml"]).output
    assert "FAIL" not in out
    assert "rail_b: skipped, requires 'rail_a', which was skipped" in out


def test_a_profile_param_of_the_wrong_type_is_an_error(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
params: {{vin: 5.0}}
steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
    params: {{vin: {{param: vin}}}}
""",
        test_src=VIN_TEST,
    )
    _profile(pytester, 'sequence: buck\nparams: {vin: "high"}\n')
    result = pytester.runpytest_subprocess("--test-profile=p")
    out = _output(result)
    assert result.ret != 0
    assert "`vin`" in out
    assert "number" in out
    assert "text" in out
    assert "profile 'p'" in out


def test_a_profile_param_the_sequence_does_not_declare_is_an_error(
    pytester: pytest.Pytester,
) -> None:
    write_project(pytester, TWO_STEPS)
    _profile(pytester, "sequence: buck\nparams: {vin: 4.0}\n")
    result = pytester.runpytest_subprocess("--test-profile=p")
    assert result.ret != 0
    assert "`params.vin` is not a param of sequence 'buck'" in _output(result)


# -- L7-3: what a step entry may change, and how --------------------------------------------

CALLED = f"""
{DEFAULTS}
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
"""


def _call_project(pytester: pytest.Pytester, **kwargs: str) -> None:
    write_project(pytester, "steps:\n  - {name: down, sequence: called}\n", **kwargs)
    (pytester.path / "sequences" / "called.yaml").write_text(CALLED)


def _call_then_run_project(pytester: pytest.Pytester) -> None:
    """A call to ``called`` and a step after it, so a run opens when the call is skipped."""
    write_project(
        pytester,
        f"{DEFAULTS}\nsteps:\n  - {{name: down, sequence: called}}\n"
        "  - name: after\n    test: tests/test_rail.py::test_rail\n",
    )
    (pytester.path / "sequences" / "called.yaml").write_text(CALLED)


def test_a_call_child_key_overrides_a_step_inside_the_call(pytester: pytest.Pytester) -> None:
    _call_project(pytester)
    _profile(
        pytester,
        "sequence: buck\nsteps:\n  down/rail:\n    limits:\n"
        "      v_rail: {low: 9.0, high: 10.0, unit: V}\n",
    )
    _, _, rows = run_sequence(pytester, "--test-profile=p", want=2)
    assert {r.step_path: r.outcome for r in rows}["down/rail"] == "failed"


def test_a_call_child_key_naming_no_step_says_where_it_stopped(pytester: pytest.Pytester) -> None:
    _call_project(pytester)
    _profile(pytester, "sequence: buck\nsteps:\n  down/nope: {skip: true}\n")
    out = _output(pytester.runpytest_subprocess("--test-profile=p"))
    assert "stopped after 'down'" in out
    assert "rail" in out


def test_null_removes_a_sequence_limit_so_the_measurement_is_recorded_and_done(
    pytester: pytest.Pytester,
) -> None:
    write_project(pytester, TWO_STEPS)
    _profile(
        pytester,
        "sequence: buck\nsteps:\n  rail_a:\n    limits:\n      v_rail: null\n      v_aux: null\n",
    )
    _, _, rows = run_sequence(pytester, "--test-profile=p", want=2)
    assert {r.step_name: r.outcome for r in rows} == {"rail_a": "done", "rail_b": "passed"}


def test_a_profile_list_replaces_the_steps_list_whole(pytester: pytest.Pytester) -> None:
    sequence = f"""
{DEFAULTS}
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    sweeps:
      - {{vin: [3.3, 5.0, 5.5]}}
"""
    test_src = textwrap.dedent(
        """
        def test_rail(context, verify, vin=5.0):
            verify("v_rail", 3.3)
            verify("v_aux", 1.5)
        """
    )
    write_project(pytester, sequence, test_src=test_src)
    _profile(pytester, "sequence: buck\nsteps:\n  rail:\n    sweeps:\n      - {vin: [3.3]}\n")
    _, run, _ = run_sequence(pytester, "--test-profile=p", want=1)
    assert run.run_id is not None
    with StepsQuery() as sq:
        vectors = sq.list_vectors_for_run(run.run_id)
    assert [v.inputs["vin"] for v in vectors] == [3.3]


def test_profile_params_merge_by_key_with_the_steps(pytester: pytest.Pytester) -> None:
    sequence = f"""
{DEFAULTS}
params: {{vin: 5.0, load: 0.1}}
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    params: {{vin: 4.0, load: 0.5}}
"""
    test_src = textwrap.dedent(
        """
        def test_rail(context, verify, vin=5.0, load=0.1):
            context.observe("vin_seen", vin)
            context.observe("load_seen", load)
            verify("v_rail", 3.3)
            verify("v_aux", 1.5)
        """
    )
    write_project(pytester, sequence, test_src=test_src)
    _profile(pytester, "sequence: buck\nsteps:\n  rail:\n    params: {vin: 3.3}\n")
    _, _, rows = run_sequence(pytester, "--test-profile=p", want=1)
    assert (rows[0].outputs["vin_seen"], rows[0].outputs["load_seen"]) == (3.3, 0.5)


def test_a_profile_prompt_replaces_the_prompt_step_whole_and_auto_answer_overrides(
    pytester: pytest.Pytester,
) -> None:
    sequence = """
steps:
  - name: reading
    prompt: {message: Chamber reading, prompt_type: number, unit: degC, limit: {low: 24, high: 26}}
    auto_answer: 25
  - name: lid
    prompt: Close the lid
"""
    write_project(pytester, sequence)
    _profile(
        pytester,
        "sequence: buck\nauto_confirm: true\nsteps:\n  reading:\n    auto_answer: 30\n"
        "  lid:\n    prompt: {message: Lid is closed, prompt_type: confirm}\n",
    )
    _, _, rows = run_sequence(pytester, "--test-profile=p", want=2)
    by_name = {r.step_name: r for r in rows}
    assert by_name["reading"].outcome == "failed"
    assert by_name["lid"].step_target == "Lid is closed"


def test_a_profile_skipping_a_required_step_skips_the_requiring_step(
    pytester: pytest.Pytester,
) -> None:
    sequence = f"""
{DEFAULTS}
steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
  - name: rail_b
    test: tests/test_rail.py::test_rail
    requires: [rail_a]
"""
    write_project(pytester, sequence)
    _profile(pytester, "sequence: buck\nsteps:\n  rail_a: {skip: true}\n")
    _, _, rows = run_sequence(pytester, "--test-profile=p", want=2)
    by_name = {r.step_name: r for r in rows}
    assert by_name["rail_a"].message == "skipped by profile p"
    assert by_name["rail_b"].outcome == "skipped"
    assert "requires 'rail_a', which was skipped" in (by_name["rail_b"].message or "")


def test_a_field_the_step_kind_does_not_take_is_an_error(pytester: pytest.Pytester) -> None:
    _call_project(pytester)
    _profile(
        pytester,
        "sequence: buck\nsteps:\n  down:\n    limits:\n      v_rail: {low: 1, high: 2}\n",
    )
    result = pytester.runpytest_subprocess("--test-profile=p")
    assert result.ret != 0
    assert "`steps.down` is a call step, which has no `limits:`" in _output(result)


# -- L7-1 / L7-5: the profile line, the tip and the recorded profile ------------------------


def _tip_lines(pytester: pytest.Pytester, *args: str) -> list[str]:
    result = pytester.runpytest_subprocess("--collect-only", *args)
    return [line for line in result.outlines if line.startswith("testerkit: no profile")]


def test_profiles_present_and_none_selected_prints_the_tip(pytester: pytest.Pytester) -> None:
    pytester.makeini(PLAIN_INI)
    pytester.makepyfile(test_a="def test_m():\n    pass\n")
    _profile(pytester, "description: one\n", name="prod")
    assert _tip_lines(pytester) == [
        "testerkit: no profile (available: prod — use --test-profile <name>)"
    ]


def test_no_tip_with_no_test_profile_or_a_selected_profile(pytester: pytest.Pytester) -> None:
    pytester.makeini(PLAIN_INI)
    pytester.makepyfile(test_a="def test_m():\n    pass\n")
    _profile(pytester, "description: one\n", name="prod")
    assert _tip_lines(pytester, "--no-test-profile") == []
    assert _tip_lines(pytester, "--test-profile=prod") == []


def test_two_profile_files_with_one_name_are_an_error(pytester: pytest.Pytester) -> None:
    pytester.makeini(PLAIN_INI)
    pytester.makepyfile(test_a="def test_m():\n    pass\n")
    _profile(pytester, "description: one\n", name="prod")
    (pytester.path / "profiles" / "lab").mkdir()
    (pytester.path / "profiles" / "lab" / "prod.yaml").write_text("description: two\n")
    result = pytester.runpytest_subprocess("--test-profile=prod")
    assert result.ret != 0
    assert "prod" in _output(result)


def _declared_call_project(root, profile_text: str):
    """A project whose sequence ``outer`` calls ``inner`` (which declares only ``a``)."""
    (root / "sequences").mkdir()
    (root / "sequences" / "inner.yaml").write_text(
        "params: {a: 1}\nsteps:\n  - {name: s, test: tests/test_rail.py::test_rail}\n"
    )
    (root / "sequences" / "outer.yaml").write_text("steps:\n  - {name: go, sequence: inner}\n")
    return ProfileConfig.model_validate(yaml.safe_load(profile_text))


def test_a_profile_param_the_called_sequence_does_not_declare_is_a_load_error(tmp_path) -> None:
    profile = _declared_call_project(
        tmp_path, "sequence: outer\nsteps:\n  go: {params: {typo: 5}}\n"
    )
    with pytest.raises(ConfigError) as caught:
        check_profile("p", profile, tmp_path)
    assert "typo" in caught.value.problem
    assert "does not declare" in caught.value.problem


def test_a_profile_sweep_the_called_sequence_does_not_declare_is_a_load_error(tmp_path) -> None:
    profile = _declared_call_project(
        tmp_path, "sequence: outer\nsteps:\n  go: {sweeps: [{typo: [1, 2]}]}\n"
    )
    with pytest.raises(ConfigError, match="does not declare"):
        check_profile("p", profile, tmp_path)


def test_a_profile_param_of_the_wrong_type_is_a_load_error(tmp_path) -> None:
    profile = _declared_call_project(
        tmp_path, "sequence: outer\nsteps:\n  go: {params: {a: not_a_number}}\n"
    )
    with pytest.raises(ConfigError):
        check_profile("p", profile, tmp_path)


def test_a_profile_param_the_called_sequence_declares_passes(tmp_path) -> None:
    profile = _declared_call_project(tmp_path, "sequence: outer\nsteps:\n  go: {params: {a: 7}}\n")
    assert check_profile("p", profile, tmp_path) is not None
