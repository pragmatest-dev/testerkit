"""``timeout_seconds`` on a sequence's steps: running out of time is an error (Y218 (192)).

The clock covers one attempt at one sweep value of a test or action step's body: not the wait
for instruments, fixture setup or teardown, or a person at a prompt.
"""

from __future__ import annotations

import signal
import textwrap

import pytest

from testerkit.pytest_plugin.helpers import skipped_finally_warning
from tests.test_execution.test_sequence_on_fail import CONFTEST, outcomes, run_all_steps
from tests.test_execution.test_sequence_run import DEFAULTS, write_default_profile, write_project

pytest_plugins = ["pytester"]

TESTS = textwrap.dedent(
    """
    import os
    import signal
    import time
    import pytest

    def time_runs_out():
        signal.raise_signal(signal.SIGALRM)  # as the step's clock does, at a certain place

    @pytest.fixture
    def slow_fixture():
        time.sleep(1.5)
        yield
        time.sleep(1.5)

    def test_ok(context, verify):
        verify("v_rail", 3.3)

    def test_hangs(context):
        time.sleep(60)

    def test_hangs_and_catches(context):
        try:
            time.sleep(60)
        except BaseException:
            pass

    def test_ramps_down_slowly(context):
        try:
            time_runs_out()
            time.sleep(60)
        finally:
            time.sleep(1.5)  # outlasts the limit
            open("off_reached", "w").write("x")

    def test_quick_with_slow_fixture(context, slow_fixture, verify):
        verify("v_rail", 3.3)

    def test_half_a_second_then_misses(context, verify):
        time.sleep(0.6)
        verify("v_rail", 9.9)

    def test_vec(context, verify, vin=5.0):
        time.sleep(0.6)
        verify("v_rail", 3.3)

    def test_vecs(context, verify, vectors):
        for v in vectors:
            time.sleep(0.6)
            verify("v_rail", 3.3)

    def test_vecs_one_hangs(context, verify, vectors):
        for v in vectors:
            if v["vin"] == 2:
                time.sleep(60)
            verify("v_rail", 3.3)

    def test_stop_in_finally(context):
        try:
            os.kill(os.getpid(), signal.SIGINT)
            time.sleep(5)
        finally:
            if signal.getitimer(signal.ITIMER_REAL)[0]:  # the clock still runs: time is up
                time_runs_out()

    def test_records_until_it_times_out(context, verify):
        while True:
            try:
                verify("v_rail", 3.3)  # the second one is refused: the path is still walked
            except Exception:
                pass
            context.observe("seen", 1)

    def test_times_out_then_is_stopped_in_finally(context):
        try:
            time_runs_out()
            time.sleep(60)
        finally:
            os.kill(os.getpid(), signal.SIGINT)
            time.sleep(0.2)
            open("off_reached", "w").write("x")

    def test_hangs_the_first_time(context, verify):
        if not os.path.exists("tried"):
            open("tried", "w").write("x")
            time_runs_out()
            time.sleep(60)
        verify("v_rail", 3.3)

    @pytest.fixture(scope="module")
    def rig():
        with open("rig", "a") as log:
            log.write("on ")
        yield
        with open("rig", "a") as log:
            log.write("off ")

    @pytest.mark.xfail(reason="known")
    def test_xfail_hangs_the_first_time(context, verify, rig):
        if not os.path.exists("tried_xfail"):
            open("tried_xfail", "w").write("x")
            time_runs_out()
            time.sleep(60)
        verify("v_rail", 3.3)

    def test_hangs_the_first_time_then_is_stopped(context):
        with open("tried", "a") as tries:
            tries.write("x")
        if os.path.getsize("tried") == 1:
            time_runs_out()
            time.sleep(60)
        try:
            os.kill(os.getpid(), signal.SIGINT)
            time.sleep(5)
        finally:
            open("off_reached", "w").write("x")

    def test_stop_then_hangs(context):
        os.kill(os.getpid(), signal.SIGINT)
        time.sleep(4)

    def test_sigterm_then_hangs(context):
        os.kill(os.getpid(), signal.SIGTERM)
        time.sleep(4)

    def test_interrupted(context):
        raise KeyboardInterrupt
    """
)


def write(pytester: pytest.Pytester, steps: str, *, top: str = "") -> None:
    write_project(pytester, f"{DEFAULTS}{top}\nsteps:\n{steps}", test_src=TESTS)
    (pytester.path / "conftest.py").write_text(CONFTEST)


def run(pytester: pytest.Pytester, *args: str, want: int):
    return run_all_steps(pytester, "--sequence", "buck", *args, want=want)


def run_to_be_stopped(pytester: pytest.Pytester, *, want: int):
    """``run`` for a test that presses Ctrl-C: the suite's own session holds the stop signals,
    so the inner run takes them as it would in a process of its own."""
    held = {num: signal.getsignal(num) for num in (signal.SIGINT, signal.SIGTERM)}
    for num in held:
        signal.signal(num, signal.SIG_DFL)
    try:
        return run(pytester, want=want)
    finally:
        for num, handler in held.items():
            signal.signal(num, handler)


def test_a_step_that_runs_out_of_time_is_errored_naming_the_step_and_the_limit(
    pytester: pytest.Pytester,
) -> None:
    write(
        pytester,
        """
  - {name: a, test: "tests/test_rail.py::test_hangs", timeout_seconds: 1}
  - {name: b, test: "tests/test_rail.py::test_ok"}
""",
    )
    result, run_row, rows = run(pytester, want=2)
    warning = skipped_finally_warning()
    assert result.stdout.str().count("can skip a `finally`") == (1 if warning else 0)
    # An error, so ``on_error`` (default stop) decides: the next step never starts.
    assert outcomes(rows) == {"a": "errored", "b": None}
    message = next(r.message for r in rows if r.step_name == "a")
    assert message is not None and "'a'" in message and "1 s" in message
    assert "timeout_seconds" in message
    assert (next(r.duration_s for r in rows if r.step_name == "a") or 0) < 20
    assert run_row.message == "run stopped after `a` errored (on_error: stop)"


def test_on_error_continue_carries_on_after_a_timeout(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        """
  - {name: a, test: "tests/test_rail.py::test_hangs", timeout_seconds: 1, on_error: continue}
  - {name: b, test: "tests/test_rail.py::test_ok"}
""",
    )
    _, _, rows = run(pytester, want=2)
    assert outcomes(rows) == {"a": "errored", "b": "passed"}


def test_an_action_step_takes_it_too(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        """
  - {name: a, action: "tests/test_rail.py::test_hangs", timeout_seconds: 1, on_error: continue}
""",
    )
    _, _, rows = run(pytester, want=1)
    assert outcomes(rows) == {"a": "errored"}


def test_a_test_that_catches_the_timeout_still_errors(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        """
  - {name: a, test: "tests/test_rail.py::test_hangs_and_catches", timeout_seconds: 1}
""",
    )
    _, _, rows = run(pytester, want=1)
    assert outcomes(rows) == {"a": "errored"}


def test_a_test_is_interrupted_once_so_its_ramp_down_in_a_finally_runs_to_the_end(
    pytester: pytest.Pytester,
) -> None:
    write(
        pytester,
        """
  - {name: a, test: "tests/test_rail.py::test_ramps_down_slowly", timeout_seconds: 60,
     on_error: continue}
""",
    )
    _, _, rows = run(pytester, want=1)
    assert outcomes(rows) == {"a": "errored"}
    assert (pytester.path / "off_reached").exists()
    assert "ran past its limit" in (rows[0].message or "")


def test_the_clock_does_not_count_fixture_setup_or_teardown(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        """
  - {name: a, test: "tests/test_rail.py::test_quick_with_slow_fixture", timeout_seconds: 1}
""",
    )
    result, _, rows = run(pytester, want=1)
    assert outcomes(rows) == {"a": "passed"}
    result.assert_outcomes(passed=1)


def test_the_clock_is_one_attempt_so_each_retry_starts_it_again(
    pytester: pytest.Pytester,
) -> None:
    write(
        pytester,
        """
  - name: a
    test: tests/test_rail.py::test_half_a_second_then_misses
    timeout_seconds: 1.5
    retry: {max_retries: 2}
""",
    )
    _, _, rows = run(pytester, want=1)
    # Three attempts of 0.6 s each: over the limit together, inside it one by one.
    assert outcomes(rows) == {"a": "failed"}


def test_the_clock_is_one_sweep_value_so_each_vector_starts_it_again(
    pytester: pytest.Pytester,
) -> None:
    write(
        pytester,
        """
  - name: a
    test: tests/test_rail.py::test_vec
    timeout_seconds: 1.5
    sweeps:
      - vin: [1, 2, 3]
""",
    )
    result, _, rows = run(pytester, want=1)
    assert outcomes(rows) == {"a": "passed"}
    result.assert_outcomes(passed=3)


def test_a_cleanup_step_can_time_out_and_the_next_one_still_runs(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        f"""{DEFAULTS}
steps:
  - {{name: a, test: "tests/test_rail.py::test_ok"}}
cleanup:
  - {{name: off1, test: "tests/test_rail.py::test_hangs", timeout_seconds: 1}}
  - {{name: off2, test: "tests/test_rail.py::test_ok"}}
""",
        test_src=TESTS,
    )
    _, _, rows = run(pytester, want=3)
    assert outcomes(rows) == {"a": "passed", "off1": "errored", "off2": "passed"}


def test_the_sequence_default_applies_and_a_step_overrides_it(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        """
  - {name: a, test: "tests/test_rail.py::test_vec", on_error: continue}
  - {name: b, test: "tests/test_rail.py::test_vec", timeout_seconds: 30}
""",
        top="\ntimeout_seconds: 0.3",
    )
    _, _, rows = run(pytester, want=2)
    assert outcomes(rows) == {"a": "errored", "b": "passed"}


def test_a_profile_default_replaces_the_sequence_default_and_a_profile_entry_the_step(
    pytester: pytest.Pytester,
) -> None:
    write(
        pytester,
        """
  - {name: a, test: "tests/test_rail.py::test_vec", on_error: continue}
  - {name: b, test: "tests/test_rail.py::test_vec", timeout_seconds: 0.3, on_error: continue}
  - {name: c, test: "tests/test_rail.py::test_vec", timeout_seconds: 0.3, on_error: continue}
""",
        top="\ntimeout_seconds: 0.3",
    )
    write_default_profile(
        pytester, "sequence: buck\ntimeout_seconds: 30\nsteps:\n  c: {timeout_seconds: 30}\n"
    )
    _, _, rows = run(pytester, want=3)
    # a: the profile's 30 replaces the sequence's 0.3; b: its own 0.3 beats the profile's;
    # c: the profile's entry replaces its own.
    assert outcomes(rows) == {"a": "passed", "b": "errored", "c": "passed"}


def test_a_stop_in_the_body_is_not_swallowed_by_the_clock(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        """
  - {name: a, test: "tests/test_rail.py::test_interrupted", timeout_seconds: 30}
  - {name: b, test: "tests/test_rail.py::test_ok"}
""",
    )
    _, run_row, rows = run(pytester, want=2)
    assert outcomes(rows)["a"] == "terminated"
    assert outcomes(rows)["b"] is None
    assert run_row.outcome == "terminated"


def test_a_stop_while_the_body_unwinds_is_not_replaced_by_the_timeout(
    pytester: pytest.Pytester,
) -> None:
    """The ``finally:`` of a Ctrl-C outlasts the limit: the step is TERMINATED, the run ends."""
    write(
        pytester,
        """
  - name: a
    test: tests/test_rail.py::test_stop_in_finally
    timeout_seconds: 60
    on_error: continue
  - {name: b, test: "tests/test_rail.py::test_ok"}
""",
    )
    _, run_row, rows = run_to_be_stopped(pytester, want=2)
    assert outcomes(rows)["a"] == "terminated"
    assert outcomes(rows)["b"] is None
    assert run_row.outcome == "terminated"


def test_a_ctrl_c_after_the_timeout_does_not_interrupt_the_test_again(
    pytester: pytest.Pytester,
) -> None:
    write(
        pytester,
        """
  - name: a
    test: tests/test_rail.py::test_times_out_then_is_stopped_in_finally
    timeout_seconds: 60
    on_error: continue
  - {name: b, test: "tests/test_rail.py::test_ok"}
""",
    )
    _, run_row, rows = run_to_be_stopped(pytester, want=2)
    assert (pytester.path / "off_reached").exists()
    assert outcomes(rows) == {"a": "errored", "b": None}
    assert run_row.outcome == "terminated"


def test_a_self_looping_vectors_test_gets_the_clock_for_each_value(
    pytester: pytest.Pytester,
) -> None:
    write(
        pytester,
        """
  - name: a
    test: tests/test_rail.py::test_vecs
    timeout_seconds: 1.5
    sweeps:
      - vin: [1, 2, 3]
""",
    )
    # Three values of 0.6 s: over the limit together, inside it one by one.
    _, _, rows = run(pytester, want=1)
    assert outcomes(rows) == {"a": "passed"}


def test_a_self_looping_vectors_test_times_out_on_the_value_that_hangs(
    pytester: pytest.Pytester,
) -> None:
    write(
        pytester,
        """
  - name: a
    test: tests/test_rail.py::test_vecs_one_hangs
    timeout_seconds: 0.5
    sweeps:
      - vin: [1, 2, 3]
""",
    )
    _, _, rows = run(pytester, want=1)
    assert outcomes(rows) == {"a": "errored"}


def test_an_interruption_between_two_lines_still_gets_its_report(
    pytester: pytest.Pytester,
) -> None:
    """A signal can land where Python has no line number; pytest's report must not crash on it."""
    pytester.makepyfile(
        test_between="""
        from testerkit.execution.step_timeout import StepTimeout

        def interrupted():
            raise StepTimeout("ran past its limit")

        units = len(interrupted.__code__.co_code) // 2
        no_line = bytes([0xF8 | 7]) * (units // 8)  # up to 8 instructions "without a location"
        if units % 8:
            no_line += bytes([0xF8 | (units % 8 - 1)])
        interrupted.__code__ = interrupted.__code__.replace(co_linetable=no_line)

        def test_direct():
            interrupted()

        def test_as_the_context_of_another():
            try:
                interrupted()
            finally:
                raise ValueError("in the finally")

        def test_after():
            pass
        """
    )
    result = pytester.runpytest_inprocess("-p", "no:randomly", "-p", "no:xdist")
    assert "INTERNALERROR" not in result.stdout.str()
    result.assert_outcomes(failed=2, passed=1)


def test_a_timeout_inside_the_recording_leaves_the_next_steps_whole(
    pytester: pytest.Pytester,
) -> None:
    """Steps that only ``verify`` and ``observe`` until the clock ends them, one after another:
    each ends ERRORED with its message, no step after them is damaged, nothing hangs."""
    steps = "".join(
        f'  - {{name: spin{i}, test: "tests/test_rail.py::test_records_until_it_times_out", '
        "timeout_seconds: 0.3, on_error: continue}\n"
        for i in range(6)
    )
    write(pytester, steps + '  - {name: after, test: "tests/test_rail.py::test_ok"}\n')
    result, run_row, rows = run(pytester, want=7)
    assert "INTERNALERROR" not in result.stdout.str()
    assert outcomes(rows) == {**{f"spin{i}": "errored" for i in range(6)}, "after": "passed"}
    assert all("ran past its limit" in (r.message or "") for r in rows if r.step_name != "after")


@pytest.mark.parametrize("test", ["test_stop_then_hangs", "test_sigterm_then_hangs"])
def test_a_stop_during_cleanup_leaves_the_cleanup_steps_limit_in_force(
    pytester: pytest.Pytester, test: str
) -> None:
    """The stop only notes itself while cleanup runs, so it interrupts nothing: the step that
    hangs still ends at its own limit."""
    write_project(
        pytester,
        f"""{DEFAULTS}
steps:
  - {{name: a, test: "tests/test_rail.py::test_ok"}}
cleanup:
  - {{name: power_off, test: "tests/test_rail.py::{test}", timeout_seconds: 1}}
""",
        test_src=TESTS,
    )
    (pytester.path / "conftest.py").write_text(CONFTEST)
    _, _, rows = run_to_be_stopped(pytester, want=2)
    assert outcomes(rows)["power_off"] == "errored"
    assert "ran past its limit" in (
        [r for r in rows if r.step_path == "power_off"][0].message or ""
    )


def test_a_setup_step_that_runs_out_of_time_skips_the_steps_and_cleans_up(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        f"""{DEFAULTS}
setup:
  - {{name: s, test: "tests/test_rail.py::test_hangs", timeout_seconds: 0.3}}
steps:
  - {{name: a, test: "tests/test_rail.py::test_ok"}}
cleanup:
  - {{name: power_off, test: "tests/test_rail.py::test_ok"}}
""",
        test_src=TESTS,
    )
    (pytester.path / "conftest.py").write_text(CONFTEST)
    _, _, rows = run(pytester, want=3)
    assert outcomes(rows) == {"s": "errored", "a": "skipped", "power_off": "passed"}
    assert "ran past its limit" in next(r.message or "" for r in rows if r.step_name == "s")


def test_a_step_that_ran_out_of_time_is_retried(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        """
  - name: a
    test: tests/test_rail.py::test_hangs_the_first_time
    timeout_seconds: 60
    retry: {max_retries: 1}
  - {name: b, test: "tests/test_rail.py::test_ok"}
  - name: c
    test: tests/test_rail.py::test_xfail_hangs_the_first_time
    timeout_seconds: 60
    retry: {max_retries: 1}
""",
    )
    _, _, rows = run(pytester, want=5)
    for step in ("a", "c"):  # an ``xfail`` mark changes nothing about a timeout
        attempts = sorted((r.step_retry, r.outcome) for r in rows if r.step_name == step)
        assert attempts == [(0, "errored"), (1, "passed")]
    assert outcomes(rows)["b"] == "passed"
    first = next(r for r in rows if r.step_name == "c" and r.step_retry == 0)
    assert "timeout_seconds" in (first.message or "")
    # a retry keeps the module's fixture up, as for a test with no mark
    assert (pytester.path / "rig").read_text().split() == ["on", "off"]


@pytest.mark.parametrize("cleanup", [False, True])
def test_a_ctrl_c_stops_the_retry_of_a_step_that_ran_out_of_time(
    pytester: pytest.Pytester, cleanup: bool
) -> None:
    section = 'cleanup:\n  - {name: power_off, test: "tests/test_rail.py::test_ok"}'
    write(
        pytester,
        f"""\
  - name: a
    test: tests/test_rail.py::test_hangs_the_first_time_then_is_stopped
    timeout_seconds: 60
    retry: {{max_retries: 2}}
{section if cleanup else ""}
""",
    )
    _, run_row, rows = run_to_be_stopped(pytester, want=3 if cleanup else 2)
    attempts = sorted((r.step_retry, r.outcome) for r in rows if r.step_name == "a")
    assert attempts == [(0, "errored"), (1, "terminated")]
    assert run_row.outcome == "terminated"
    assert (pytester.path / "tried").read_text() == "xx"
    assert (pytester.path / "off_reached").exists()


@pytest.mark.parametrize(
    ("version", "warns"),
    [
        ((3, 11, 14), False),
        ((3, 12, 12), False),
        ((3, 13, 0), True),
        ((3, 13, 11), True),
        ((3, 14, 0), False),
    ],
)
def test_the_header_warns_on_every_3_13_release_only(
    version: tuple[int, int, int], warns: bool
) -> None:
    assert (skipped_finally_warning(version) is not None) == warns


def test_null_in_a_profile_cancels_an_inherited_limit_and_stop(
    pytester: pytest.Pytester,
) -> None:
    """A key written ``null`` is a clear, not an absent key: at the profile's top over the
    sequence's default, and on a step over the step's own value."""
    write(
        pytester,
        """
  - {name: a, test: "tests/test_rail.py::test_half_a_second_then_misses"}
  - {name: b, test: "tests/test_rail.py::test_half_a_second_then_misses", timeout_seconds: 0.3}
  - {name: c, test: "tests/test_rail.py::test_ok"}
""",
        top="on_fail: stop\ntimeout_seconds: 0.3",
    )
    write_default_profile(
        pytester,
        """
        sequence: buck
        on_fail: null
        timeout_seconds: null
        steps:
          b: {timeout_seconds: null}
        """,
    )
    _, _, rows = run_all_steps(pytester, want=3)
    assert outcomes(rows) == {"a": "failed", "b": "failed", "c": "passed"}
