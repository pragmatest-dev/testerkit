"""Which sequence a run follows, the bare-run tip, and narrowing by paths / -k / -m."""

from __future__ import annotations

import textwrap
import uuid

import pytest
import yaml

from testerkit.execution.inline import INLINE_SEQUENCE_ENV
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import (
    DEFAULTS,
    INI,
    TEST_RAIL,
    read_back,
    run_sequence,
    write_default_profile,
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

TEST_OTHER = textwrap.dedent(
    """
    def test_other(context, verify):
        verify("v_rail", 3.3)
    """
)

NARROWABLE = f"""
{DEFAULTS}
steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
  - name: rail_b
    test: tests/test_rail.py::test_rail
  - name: other
    test: tests/test_other.py::test_other
"""


def write_narrowable(pytester: pytest.Pytester) -> None:
    write_project(pytester, NARROWABLE)
    (pytester.path / "tests" / "test_other.py").write_text(TEST_OTHER)


def tip_lines(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.startswith("Running without a sequence")]


def test_sequence_flag_is_named_in_the_header(pytester: pytest.Pytester) -> None:
    write_project(pytester, TWO_STEPS)
    result = pytester.runpytest("--sequence", "buck", "--collect-only")
    result.stdout.fnmatch_lines(["sequence:  buck   (--sequence)"])
    assert tip_lines(result.stdout.str()) == []


def test_default_sequence_applies_when_no_test_paths_are_given(pytester: pytest.Pytester) -> None:
    write_project(pytester, TWO_STEPS)
    (pytester.path / "testerkit.yaml").write_text("name: demo\ndefault_sequence: buck\n")
    result = pytester.runpytest("--collect-only")
    result.stdout.fnmatch_lines(["sequence:  buck   (default_sequence)"])
    assert tip_lines(result.stdout.str()) == []


def test_sequence_flag_beats_default_sequence(pytester: pytest.Pytester) -> None:
    write_project(pytester, TWO_STEPS)
    (pytester.path / "sequences" / "other.yaml").write_text(TWO_STEPS)
    (pytester.path / "testerkit.yaml").write_text("name: demo\ndefault_sequence: buck\n")
    result = pytester.runpytest("--sequence", "other", "--collect-only")
    result.stdout.fnmatch_lines(["sequence:  other   (--sequence)"])


def test_test_paths_narrow_the_default_sequence(pytester: pytest.Pytester) -> None:
    write_narrowable(pytester)
    (pytester.path / "testerkit.yaml").write_text("name: demo\ndefault_sequence: buck\n")
    result, run, rows = run_sequence(pytester, "tests/test_other.py", want=3)
    result.stdout.fnmatch_lines(
        ["sequence:  buck   (default_sequence, narrowed by tests/test_other.py)"]
    )
    assert run.sequence_id == "buck"
    assert {r.step_name: r.outcome for r in rows} == {
        "rail_a": "skipped",
        "rail_b": "skipped",
        "other": "passed",
    }
    # --no-sequence is the way to a plain run of the path.
    out = pytester.runpytest("tests/test_rail.py", "--no-sequence", "--collect-only").stdout.str()
    assert "sequence:" not in out
    assert len(tip_lines(out)) == 1


def test_a_test_outside_the_default_sequence_is_an_error_naming_no_sequence(
    pytester: pytest.Pytester,
) -> None:
    write_narrowable(pytester)
    (pytester.path / "testerkit.yaml").write_text("name: demo\ndefault_sequence: buck\n")
    (pytester.path / "tests" / "test_extra.py").write_text(
        TEST_OTHER.replace("test_other", "test_extra")
    )
    extra = "tests/test_extra.py::test_extra"
    result = pytester.runpytest(extra, "--collect-only")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    err = result.stderr.str()
    assert f"{extra} names no step of sequence 'buck'" in err
    assert "--no-sequence" in err
    # A selection that also holds steps of the sequence runs those steps.
    result = pytester.runpytest("tests/test_other.py", extra, "--collect-only", "-q")
    assert result.ret == 0
    assert collected(result) == ["other"]


def test_no_sequence_turns_default_sequence_off(pytester: pytest.Pytester) -> None:
    write_project(pytester, TWO_STEPS)
    (pytester.path / "testerkit.yaml").write_text("name: demo\ndefault_sequence: buck\n")
    result = pytester.runpytest("--no-sequence", "--collect-only")
    out = result.stdout.str()
    assert "sequence:" not in out
    assert len(tip_lines(out)) == 1


def test_one_sequence_file_alone_is_not_picked(pytester: pytest.Pytester) -> None:
    write_project(pytester, TWO_STEPS)
    result = pytester.runpytest("--collect-only")
    out = result.stdout.str()
    assert "sequence:" not in out
    assert tip_lines(out) == [
        "Running without a sequence. Available: buck — use pytest --sequence <name>"
    ]


def test_tip_names_every_available_sequence(pytester: pytest.Pytester) -> None:
    write_project(pytester, TWO_STEPS)
    (pytester.path / "sequences" / "boost.yaml").write_text(TWO_STEPS)
    out = pytester.runpytest("--collect-only").stdout.str()
    assert tip_lines(out) == [
        "Running without a sequence. Available: boost, buck — use pytest --sequence <name>"
    ]


def test_project_without_sequences_gets_the_short_tip_once(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI)
    pytester.makepyfile(test_a="def test_a():\n    pass\n")
    out = pytester.runpytest().stdout.str()
    assert tip_lines(out) == ["Running without a sequence."]


def test_unknown_sequence_id_lists_the_available_ones(pytester: pytest.Pytester) -> None:
    write_project(pytester, TWO_STEPS)
    (pytester.path / "sequences" / "boost.yaml").write_text(TWO_STEPS)
    result = pytester.runpytest("--sequence", "nope", "--collect-only")
    assert result.ret != 0
    result.stderr.fnmatch_lines(
        ["*--sequence 'nope' matches no sequence (available: boost, buck)*"]
    )


def test_unknown_default_sequence_is_a_config_error(pytester: pytest.Pytester) -> None:
    write_project(pytester, TWO_STEPS)
    (pytester.path / "testerkit.yaml").write_text("name: demo\ndefault_sequence: nope\n")
    result = pytester.runpytest("--collect-only")
    assert result.ret != 0
    result.stderr.fnmatch_lines(["*default_sequence 'nope' matches no sequence (available: buck)*"])


def test_tip_prints_once_in_a_multi_site_session(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI)
    pytester.makepyfile(test_simple="def test_always_passes():\n    assert True\n")
    (pytester.path / "fixture.yaml").write_text(
        yaml.safe_dump({"sites": [{"connections": {}}, {"connections": {}}]})
    )
    (pytester.path / "station.yaml").write_text(
        yaml.safe_dump({"name": "Test Station", "instruments": {}})
    )
    result = run_pytest(
        pytester,
        "--fixture-definition=fixture.yaml",
        "--station-definition=station.yaml",
        "--mock-instruments",
        "-v",
    )
    assert result.ret == 0, result.stdout.str() + result.stderr.str()
    assert "site[1]: PASS" in result.stdout.str()
    assert tip_lines(result.stdout.str()) == ["Running without a sequence."]


def test_paths_narrow_the_sequence_the_rest_are_recorded_not_selected(
    pytester: pytest.Pytester,
) -> None:
    write_narrowable(pytester)
    result, _, rows = run_sequence(pytester, "--sequence", "buck", "tests/test_rail.py", want=3)
    result.assert_outcomes(passed=2, deselected=1)
    result.stdout.fnmatch_lines(["sequence:  buck   (--sequence, narrowed by tests/test_rail.py)"])
    # The sequence still decides which steps exist and their order.
    assert [(r.step_name, r.outcome) for r in rows] == [
        ("rail_a", "passed"),
        ("rail_b", "passed"),
        ("other", "skipped"),
    ]
    assert rows[2].message == "not selected (narrowed by tests/test_rail.py)"


def test_a_path_names_one_test(pytester: pytest.Pytester) -> None:
    write_narrowable(pytester)
    result, _, rows = run_sequence(
        pytester, "--sequence", "buck", "tests/test_other.py::test_other", want=3
    )
    result.assert_outcomes(passed=1, deselected=2)
    assert {r.step_name: r.outcome for r in rows} == {
        "rail_a": "skipped",
        "rail_b": "skipped",
        "other": "passed",
    }


def test_a_path_the_sequence_does_not_use_adds_no_step(pytester: pytest.Pytester) -> None:
    write_narrowable(pytester)
    (pytester.path / "tests" / "test_extra.py").write_text(TEST_OTHER)
    result = run_pytest(pytester, "--sequence", "buck", "tests/test_extra.py")
    # Every step is narrowed away: none runs, so there is no run to record them in.
    result.assert_outcomes(deselected=3)


def test_k_narrows_the_sequence(pytester: pytest.Pytester) -> None:
    write_narrowable(pytester)
    result, _, rows = run_sequence(pytester, "--sequence", "buck", "-k", "rail_b", want=3)
    result.assert_outcomes(passed=1, deselected=2)
    result.stdout.fnmatch_lines(["sequence:  buck   (--sequence, narrowed by -k rail_b)"])
    by_name = {r.step_name: r for r in rows}
    assert {n: r.outcome for n, r in by_name.items()} == {
        "rail_a": "skipped",
        "rail_b": "passed",
        "other": "skipped",
    }
    assert by_name["rail_a"].message == "not selected (narrowed by -k rail_b)"


def test_m_narrows_the_sequence(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: quick
    test: tests/test_rail.py::test_rail
  - name: long_one
    test: tests/test_rail.py::test_rail
    marks:
      - slow: null
""",
    )
    result, _, rows = run_sequence(pytester, "--sequence", "buck", "-m", "slow", want=2)
    result.assert_outcomes(passed=1, deselected=1)
    result.stdout.fnmatch_lines(["sequence:  buck   (--sequence, narrowed by -m slow)"])
    by_name = {r.step_name: r for r in rows}
    assert by_name["quick"].message == "not selected (narrowed by -m slow)"
    assert {n: r.outcome for n, r in by_name.items()} == {"quick": "skipped", "long_one": "passed"}


def test_paths_and_k_narrow_together(pytester: pytest.Pytester) -> None:
    write_narrowable(pytester)
    result, _, rows = run_sequence(
        pytester, "--sequence", "buck", "tests/test_rail.py", "-k", "rail_a", want=3
    )
    result.assert_outcomes(passed=1, deselected=2)
    result.stdout.fnmatch_lines(
        ["sequence:  buck   (--sequence, narrowed by tests/test_rail.py, -k rail_a)"]
    )
    assert {r.step_name: r.outcome for r in rows} == {
        "rail_a": "passed",
        "rail_b": "skipped",
        "other": "skipped",
    }


def test_a_run_records_its_sequence_id(pytester: pytest.Pytester) -> None:
    write_project(pytester, TWO_STEPS)
    _, run, _ = run_sequence(pytester, "--sequence", "buck", want=2)
    assert run.sequence_id == "buck"


def test_a_bare_run_has_an_empty_sequence_id(pytester: pytest.Pytester) -> None:
    write_project(pytester, TWO_STEPS, test_src=TEST_RAIL)
    (pytester.path / "tests" / "test_rail.py").write_text(
        textwrap.dedent(
            """
            def test_rail(context, measure):
                measure("v_rail", 3.3)
            """
        )
    )
    serial = uuid.uuid4().hex
    result = run_pytest(pytester, "tests/test_rail.py", f"--uut-serial-number={serial}")
    result.assert_outcomes(passed=1)
    run, _ = read_back(serial, want=1)
    assert run.sequence_id is None


def test_a_path_that_does_not_exist_is_an_error_like_pytest(pytester: pytest.Pytester) -> None:
    write_narrowable(pytester)
    result = run_pytest(pytester, "--sequence", "buck", "tests/nope.py")
    assert result.ret != 0
    assert "file or directory not found: tests/nope.py" in "\n".join(
        result.outlines + result.errlines
    )


def test_sequence_and_no_sequence_together_is_a_usage_error(pytester: pytest.Pytester) -> None:
    write_project(pytester, TWO_STEPS)
    result = run_pytest(pytester, "--sequence", "buck", "--no-sequence")
    assert result.ret != 0
    out = "\n".join(result.outlines + result.errlines)
    assert "--sequence and --no-sequence cannot be used together" in out


def test_a_profile_with_a_sequence_prints_no_warning_it_reaches_the_steps(
    pytester: pytest.Pytester,
) -> None:
    write_project(pytester, TWO_STEPS)
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "profiles").mkdir()
    (pytester.path / "profiles" / "tight.yaml").write_text("description: tighter\n")
    result = run_pytest(pytester, "--sequence", "buck", "--test-profile=tight", "--collect-only")
    assert not [line for line in result.outlines if "do not reach" in line]
    assert any(line.startswith("profile:  tight") for line in result.outlines)


def test_a_deselected_step_says_it_was_deselected_not_narrowed_by_none(
    pytester: pytest.Pytester,
) -> None:
    write_project(pytester, TWO_STEPS)
    result, _, rows = run_sequence(
        pytester, "--sequence", "buck", "--deselect", "sequences/buck.yaml::rail_a", want=2
    )
    assert "narrowed by None" not in "\n".join(result.outlines)
    assert {r.step_name: r.message for r in rows}["rail_a"] == (
        "not selected (narrowed by deselection)"
    )


def test_a_sequence_run_with_xdist_workers_is_a_usage_error(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The inner runs use the real pytest-xdist; the suite itself may be an xdist worker.
    monkeypatch.delenv("PYTEST_XDIST_WORKER", raising=False)
    monkeypatch.delenv("PYTEST_XDIST_WORKER_COUNT", raising=False)
    write_project(pytester, TWO_STEPS)
    flags: tuple[str, ...] = ()
    result = run_pytest(pytester, *flags, "--sequence", "buck", "--numprocesses", "2")
    assert result.ret != 0
    out = "\n".join(result.outlines + result.errlines)
    assert "a sequence runs its steps in order in one process" in out
    assert "-n 0" in out
    # -n 0 (no workers) and a run without a sequence are both fine.
    assert (
        run_pytest(
            pytester, *flags, "--sequence", "buck", "--numprocesses", "0", "--collect-only"
        ).ret
        == 0
    )
    assert (
        run_pytest(pytester, *flags, "--no-sequence", "--numprocesses", "2", "--collect-only").ret
        == 0
    )


def test_a_path_naming_a_class_selects_that_class_steps(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - {{name: idle, test: "tests/test_rail.py::TestIdle::test_idle"}}
  - {{name: load, test: "tests/test_rail.py::TestLoad::test_load"}}
  - {{name: plain, test: "tests/test_rail.py::test_plain"}}
""",
        test_src=textwrap.dedent(
            """
            class TestIdle:
                def test_idle(self, context, verify):
                    verify("v_rail", 3.3)

            class TestLoad:
                def test_load(self, context, verify):
                    verify("v_rail", 3.3)

            def test_plain(context, verify):
                verify("v_rail", 3.3)
            """
        ),
    )
    result, _, rows = run_sequence(
        pytester, "--sequence", "buck", "tests/test_rail.py::TestIdle", want=3
    )
    result.assert_outcomes(passed=1, deselected=2)
    assert {r.step_name: r.outcome for r in rows} == {
        "idle": "passed",
        "load": "skipped",
        "plain": "skipped",
    }


STEP_IDS = f"""
{DEFAULTS}
setup:
  - {{name: power_on, test: "tests/test_rail.py::test_rail"}}
steps:
  - {{name: warm_up, test: "tests/test_rail.py::test_rail"}}
  - name: swept
    test: tests/test_rail.py::test_at
    sweeps: [{{vin: [3.1, 3.3, 3.5]}}]
    requires: [warm_up]
  - {{name: twice, test: "tests/test_rail.py::test_at", sweeps: [{{vin: [5, 5]}}]}}
  - {{name: other, test: "tests/test_rail.py::test_rail"}}
  - {{name: sub, sequence: callee}}
cleanup:
  - {{name: power_off, test: "tests/test_rail.py::test_rail"}}
"""

CALLEE = f"""
{DEFAULTS}
steps:
  - {{name: inner, test: "tests/test_rail.py::test_rail"}}
  - {{name: inner_too, test: "tests/test_rail.py::test_rail"}}
"""

TEST_STEP_IDS = textwrap.dedent(
    """
    def test_rail(context, verify):
        verify("v_rail", 3.3)

    def test_at(context, verify, vin):
        verify("v_rail", 3.3)
    """
)


def write_step_ids(pytester: pytest.Pytester) -> None:
    write_project(pytester, STEP_IDS, test_src=TEST_STEP_IDS)
    (pytester.path / "sequences" / "callee.yaml").write_text(CALLEE)


def collected(result: pytest.RunResult) -> list[str]:
    """The step names ``--collect-only -q`` lists, without their sequence file."""
    return [line.partition("::")[2] for line in result.outlines if line.startswith("sequences/")]


@pytest.mark.parametrize(
    ("ids", "expected"),
    [
        pytest.param(["other"], ["other"], id="one-of-several-steps-on-a-test"),
        pytest.param(["swept[vin=3.3]"], ["warm_up", "swept[vin=3.3]"], id="one-vector"),
        pytest.param(
            ["swept"],
            ["warm_up", "swept[vin=3.1]", "swept[vin=3.3]", "swept[vin=3.5]"],
            id="every-vector",
        ),
        pytest.param(
            ["swept[vin=3.1]", "swept[vin=3.5]", "other"],
            ["warm_up", "swept[vin=3.1]", "swept[vin=3.5]", "other"],
            id="vectors-and-a-step",
        ),
        pytest.param(["twice[vin=5-1]"], ["twice[vin=5-1]"], id="one-of-two-equal-vectors"),
        pytest.param(["sub/inner"], ["sub/inner"], id="step-in-a-call"),
        pytest.param(["sub"], ["sub/inner", "sub/inner_too"], id="a-call"),
    ],
)
def test_a_step_id_selects_that_step_and_its_sequence(
    pytester: pytest.Pytester, ids: list[str], expected: list[str]
) -> None:
    write_step_ids(pytester)
    result = pytester.runpytest(*(f"sequences/buck.yaml::{i}" for i in ids), "--collect-only", "-q")
    assert result.ret == 0
    # What a step requires, and the setup and cleanup around it, come with it.
    assert collected(result) == ["power_on", *expected, "power_off"]


def test_one_vector_brings_only_its_own_pass_of_a_loop(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
params: {{temp: 25}}
sweeps: [{{temp: [25, 85]}}]
setup:
  - {{name: power_on, test: "tests/test_rail.py::test_rail"}}
steps:
  - {{name: sub, sequence: callee}}
  - name: swept
    test: tests/test_rail.py::test_at
    params: {{temp: {{param: temp}}}}
    sweeps: [{{vin: [3, 5]}}]
    requires: [sub]
cleanup:
  - {{name: power_off, test: "tests/test_rail.py::test_rail"}}
""",
        test_src=TEST_STEP_IDS.replace("verify, vin", "verify, vin, temp"),
    )
    (pytester.path / "sequences" / "callee.yaml").write_text(CALLEE)
    expected = ["power_on", "sub/inner", "sub/inner_too", "swept", "power_off"]
    one = [f"{n}[temp=85{'-vin=5' if n == 'swept' else ''}]" for n in expected]
    by_id = pytester.runpytest("sequences/buck.yaml::swept[temp=85-vin=5]", "--collect-only", "-q")
    assert collected(by_id) == one
    by_k = pytester.runpytest(
        "--sequence", "buck", "-k", "swept and 85 and not 3", "--collect-only", "-q"
    )
    assert collected(by_k) == one


def test_a_sequence_file_runs_the_whole_sequence(pytester: pytest.Pytester) -> None:
    write_step_ids(pytester)
    file = "sequences/buck.yaml"
    whole = collected(pytester.runpytest("--sequence", "buck", "--collect-only", "-q"))
    assert len(whole) == 11
    # The file chooses its sequence over the default, and beside its own --sequence.
    (pytester.path / "testerkit.yaml").write_text("name: demo\ndefault_sequence: callee\n")
    for args in ([file], [file, "--sequence", "buck"], [file, f"{file}::swept[vin=3.3]"]):
        result = pytester.runpytest(*args, "--collect-only", "-q")
        assert collected(result) == whole, args
    # Nothing is narrowed away, and the header does not say so.
    header = pytester.runpytest(file, "--collect-only").stdout
    header.fnmatch_lines(["sequence:  buck   (named by its file)"])
    # -k still narrows it.
    result = pytester.runpytest(file, "-k", "other", "--collect-only", "-q")
    assert collected(result) == ["power_on", "other", "power_off"]


def test_a_run_of_one_vector_records_the_rest_as_not_selected(pytester: pytest.Pytester) -> None:
    write_step_ids(pytester)
    step = "sequences/buck.yaml::swept[vin=3.3]"
    result, run, _ = run_sequence(pytester, step, want=9)
    result.assert_outcomes(passed=4, deselected=7)
    result.stdout.fnmatch_lines([f"sequence:  buck   (named by its step, narrowed by {step})"])
    assert run.sequence_id == "buck"


def test_a_step_id_that_cannot_be_run_says_why(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_step_ids(pytester)
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "profiles").mkdir()
    (pytester.path / "profiles" / "bound.yaml").write_text("sequence: callee\n")
    (pytester.path / "profiles" / "plain.yaml").write_text("steps: {test_rail: {skip: true}}\n")
    other = "sequences/buck.yaml::other"
    for args, said in (
        (["sequences/buck.yaml::othr"], ["has no step 'othr'", "'other'"]),
        (["sequences/buck.yaml::swept[vin=9]"], ["has no step 'swept[vin=9]'"]),
        ([other, "--sequence", "callee"], ["--sequence 'callee'", other]),
        ([other, "--no-sequence"], ["--no-sequence", other]),
        ([other, "--test-profile", "bound"], ["profile 'bound'", "'callee'", other]),
        ([other, "--test-profile", "plain"], ["profile 'plain'", "plain pytest run", other]),
        ([other, "sequences/callee.yaml::inner"], ["buck, callee", "one sequence"]),
        (["sequences/buck.yaml", "sequences/callee.yaml"], ["buck, callee", "one sequence"]),
        (["sequences/buck.yaml", "--sequence", "callee"], ["the file of sequence 'buck'"]),
        (["sequences/buck.yaml", "--no-sequence"], ["the file of sequence 'buck'"]),
    ):
        result = pytester.runpytest(*args, "--collect-only")
        assert result.ret != 0, args
        for text in said:
            assert text in result.stderr.str(), (args, result.stderr.str())
    # A launch's own inline sequence never takes the id of a step in a file.
    monkeypatch.setenv(INLINE_SEQUENCE_ENV, str(pytester.path / "sequences" / "callee.yaml"))
    result = pytester.runpytest(other, "--collect-only")
    assert f"an inline sequence cannot be combined with {other}" in result.stderr.str()


@pytest.mark.parametrize("other", ["assert True", "assert False"])
def test_last_failed_runs_the_failed_vector_of_a_swept_step(
    pytester: pytest.Pytester, other: str
) -> None:
    write_project(
        pytester,
        """
steps:
  - name: swept
    test: tests/test_rail.py::test_swept
    sweeps:
      - {load: [1, 2]}
  - name: plain
    test: tests/test_rail.py::test_plain
""",
        test_src=(
            f"def test_swept(load):\n    assert load != 2\n\n\ndef test_plain():\n    {other}\n"
        ),
    )
    run_pytest(pytester, "--sequence", "buck", "-p", "cacheprovider")
    again = run_pytest(pytester, "--sequence", "buck", "-p", "cacheprovider", "--lf", "-v")
    out = again.stdout.str()
    assert "swept[load=2] FAILED" in out, out
    assert "swept[load=1] PASSED" not in out, out
    failures = 1 + (other == "assert False")
    again.assert_outcomes(failed=failures, deselected=3 - failures)


def test_k_finds_a_step_by_the_name_of_its_test(pytester: pytest.Pytester) -> None:
    write_narrowable(pytester)
    result = run_pytest(pytester, "--sequence", "buck", "-k", "test_other", "-v")
    result.assert_outcomes(passed=1, deselected=2)
    result.stdout.fnmatch_lines(["*sequences/buck.yaml::other PASSED*"])


@pytest.mark.parametrize(
    ("args", "chosen"),
    [(["-k", "nothing"], "-k nothing"), (["tests/test_extra.py"], "tests/test_extra.py")],
)
def test_a_choice_that_leaves_no_step_says_which_steps_exist(
    pytester: pytest.Pytester, args: list[str], chosen: str
) -> None:
    write_narrowable(pytester)
    (pytester.path / "tests" / "test_extra.py").write_text(TEST_OTHER)
    result = run_pytest(pytester, "--sequence", "buck", *args)
    result.assert_outcomes(deselected=3)
    result.stdout.fnmatch_lines(
        [f"sequence 'buck': `{chosen}` leaves none of its steps, which are rail_a, rail_b, other.*"]
    )


def test_a_named_test_outside_the_sequence_is_pointed_to_no_sequence(
    pytester: pytest.Pytester,
) -> None:
    write_narrowable(pytester)
    (pytester.path / "tests" / "test_extra.py").write_text(TEST_OTHER)
    unused = run_pytest(pytester, "--sequence", "buck", "tests/test_extra.py")
    assert "--no-sequence" in unused.stdout.str(), unused.stdout.str()
    by_name = run_pytest(pytester, "--sequence", "buck", "-k", "nothing")
    assert "--no-sequence" not in by_name.stdout.str(), by_name.stdout.str()


@pytest.mark.parametrize(
    ("settings", "named", "fix"),
    [
        ("on_fail: stop", "`on_fail` needs", "remove `on_fail` and run `pytest -x`"),
        ("on_error: stop", "`on_error` needs", "remove `on_error`"),
        ("timeout_seconds: 5", "`timeout_seconds` needs", "remove `timeout_seconds`"),
        (
            "{on_fail: stop, on_error: stop, timeout_seconds: 5}",
            "`on_fail`, `on_error` and `timeout_seconds` need",
            "remove `on_fail`, `on_error` and `timeout_seconds` and run `pytest -x`",
        ),
    ],
)
def test_a_profile_setting_for_a_sequence_refuses_a_run_without_one(
    pytester: pytest.Pytester, settings: str, named: str, fix: str
) -> None:
    write_project(pytester, TWO_STEPS)
    write_default_profile(pytester, settings.strip("{}").replace(", ", "\n") + "\n")
    result = run_pytest(pytester, "--collect-only")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    said = result.stderr.str()
    assert f"p.yaml: {named} a sequence, and this run has none" in said
    assert f"Fix: add `sequence:` to the profile, or {fix}\n" in said + "\n"


@pytest.mark.parametrize("source", ["--sequence", "default_sequence", "null"])
def test_a_profile_setting_for_a_sequence_is_accepted(
    pytester: pytest.Pytester, source: str
) -> None:
    write_project(pytester, TWO_STEPS)
    write_default_profile(pytester, "on_fail: null\n" if source == "null" else "on_fail: stop\n")
    if source == "default_sequence":
        (pytester.path / "testerkit.yaml").write_text(
            "name: demo\ndefault_profile: p\ndefault_sequence: buck\n"
        )
    args = ["--sequence", "buck"] if source == "--sequence" else []
    assert run_pytest(pytester, "--collect-only", *args).ret == pytest.ExitCode.OK
