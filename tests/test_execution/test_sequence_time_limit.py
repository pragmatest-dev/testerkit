"""``timeout_seconds`` on a sequence limits the whole sequence; on a call, one run of the
called sequence (Y320)."""

from __future__ import annotations

import textwrap
import time

import pytest

from testerkit.execution.step_timeout import (
    SequenceClock,
    drop_step_timeout,
    interrupt_by,
    paused_step_timeout,
    reset_sequence_clocks,
    step_timeout,
)
from tests.test_execution.test_sequence_on_fail import outcomes, run_all_steps
from tests.test_execution.test_sequence_run import DEFAULTS, write_default_profile, write_project

pytest_plugins = ["pytester"]

TESTS = textwrap.dedent(
    """
    import os
    import time
    import unittest
    import pytest
    from testerkit.execution import step_timeout
    from testerkit.execution.step_timeout import paused_step_timeout

    @pytest.fixture
    def slow_setup():
        time.sleep(30)

    @pytest.fixture
    def slow_teardown():
        yield
        time.sleep(2.2)

    def test_blocks(subtests):
        for i in range(4):
            with subtests.test(i=i):
                with open("log", "a") as handle:
                    handle.write(str(i))
                time.sleep(1.5)

    def test_ok(context):
        pass

    def test_hangs(context):
        time.sleep(30)

    def test_off(context):
        time.sleep(1.2)

    def test_hangs_with_little_time_left(context):
        # The limit is made to run out 0.3 s from here, however long opening the run took.
        with paused_step_timeout():
            for clock in step_timeout._clocks:
                clock.deadline = time.monotonic() + 0.3
        time.sleep(30)

    def test_takes_a_while(context):
        time.sleep(0.4)

    def test_slow_after(context, slow_teardown):
        pass

    def test_needs_slow_setup(context, slow_setup):
        pass

    def test_misses(context, verify):
        verify("v_rail", 9.9)

    def test_at(context, temp=25):
        time.sleep(0.6)

    class TestSupply(unittest.TestCase):
        def setUp(self):
            time.sleep(30)

        def test_rail(self):
            pass
    """
)

HANGS = "tests/test_rail.py::test_hangs"
OK = "tests/test_rail.py::test_ok"
WHILE = "tests/test_rail.py::test_takes_a_while"
OFF = "tests/test_rail.py::test_off"


def step(name: str, test: str = OK, extra: str = "") -> str:
    return f'  - {{name: {name}, test: "{test}"{extra}}}\n'


def write(pytester: pytest.Pytester, buck: str, **callees: str) -> None:
    write_project(pytester, f"{DEFAULTS}\n{buck}", test_src=TESTS)
    for name, callee in callees.items():
        (pytester.path / "sequences" / f"{name}.yaml").write_text(f"{DEFAULTS}\n{callee}")


def run(pytester: pytest.Pytester, *, want: int):
    return run_all_steps(pytester, "--sequence", "buck", want=want)


def message_of(rows, name: str) -> str:
    return next(r.message or "" for r in rows if r.step_name == name)


def ran_past(name: str, limit: str) -> str:
    return f"sequence '{name}' ran past its limit of {limit} s (`timeout_seconds`)"


# --- the run's own sequence ---


def test_cleanup_is_never_cut_off(pytester: pytest.Pytester) -> None:
    write(pytester, f"timeout_seconds: 1.1\nsteps:\n{step('a')}cleanup:\n{step('power_off', OFF)}")
    _, _, rows = run(pytester, want=2)
    assert outcomes(rows) == {"a": "done", "power_off": "done"}


@pytest.mark.parametrize("section", ["setup", "steps"])
def test_the_running_step_is_interrupted_and_nothing_more_starts(
    pytester: pytest.Pytester, section: str
) -> None:
    hang = step("a", HANGS, ", on_error: continue")
    steps = f"setup:\n{hang}steps:\n" if section == "setup" else f"steps:\n{hang}"
    write(pytester, f"timeout_seconds: 0.4\n{steps}{step('b')}cleanup:\n{step('power_off')}")
    _, run_row, rows = run(pytester, want=3)
    assert outcomes(rows) == {"a": "errored", "b": None, "power_off": "done"}
    assert message_of(rows, "a").endswith(ran_past("buck", "0.4"))
    assert ran_past("buck", "0.4") in message_of(rows, "b")
    assert run_row.outcome == "errored"
    assert ran_past("buck", "0.4") in (run_row.message or "")


def test_time_that_runs_out_between_two_steps_errors_the_run(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        f"timeout_seconds: 1.5\nsteps:\n{step('a', 'tests/test_rail.py::test_slow_after')}"
        f"{step('b')}cleanup:\n{step('power_off')}",
    )
    _, run_row, rows = run(pytester, want=3)
    assert outcomes(rows) == {"a": "done", "b": None, "power_off": "done"}
    assert ran_past("buck", "1.5") in message_of(rows, "b")
    assert run_row.outcome == "errored"
    assert ran_past("buck", "1.5") in (run_row.message or "")


def test_fixture_setup_counts_and_is_interrupted(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        f"timeout_seconds: 0.4\nsteps:\n{step('a', 'tests/test_rail.py::test_needs_slow_setup')}",
    )
    _, _, rows = run(pytester, want=1)
    assert outcomes(rows) == {"a": "errored"}
    assert ran_past("buck", "0.4") in message_of(rows, "a")


def test_a_unittest_set_up_is_interrupted(pytester: pytest.Pytester) -> None:
    case = "tests/test_rail.py::TestSupply::test_rail"
    write(pytester, f"timeout_seconds: 0.4\nsteps:\n{step('a', case)}")
    _, _, rows = run(pytester, want=1)
    assert outcomes(rows) == {"a": "errored"}
    assert ran_past("buck", "0.4") in message_of(rows, "a")


def test_the_time_counts_over_retries_and_their_delays(pytester: pytest.Pytester) -> None:
    retry = ", retry: {max_retries: 3, delay_seconds: 0.5}"
    write(
        pytester,
        f"timeout_seconds: 0.4\nsteps:\n{step('a', 'tests/test_rail.py::test_misses', retry)}"
        f"{step('b')}",
    )
    _, _, rows = run(pytester, want=2)
    attempts = sorted((r.step_retry, r.outcome) for r in rows if r.step_name == "a")
    # The limit ends the delay: the attempt that was made is errored, and no more follow.
    assert attempts == [(0, "errored")]
    assert ran_past("buck", "0.4") in message_of(rows, "a")
    assert outcomes(rows)["b"] is None


@pytest.mark.parametrize(("profile", "ran"), [("30", "done"), ("null", "done"), ("0.2", "errored")])
def test_a_profile_value_replaces_the_one_at_the_top_of_the_sequence(
    pytester: pytest.Pytester, profile: str, ran: str
) -> None:
    write(pytester, f"timeout_seconds: {0.2 if ran == 'done' else 30}\nsteps:\n{step('a', WHILE)}")
    write_default_profile(pytester, f"sequence: buck\ntimeout_seconds: {profile}\n")
    _, _, rows = run(pytester, want=1)
    assert outcomes(rows) == {"a": ran}


# --- a called sequence ---

# The first step takes no time, so on a busy machine too the limit runs out in the second.
SLOW = f"steps:\n{step('one')}{step('two', HANGS)}cleanup:\n{step('power_off', OFF)}"
SECOND_HANGS = f"steps:\n{step('one')}{step('two', HANGS)}"
TWO_WHILES = f"steps:\n{step('one', WHILE)}{step('two', WHILE)}"


def call(extra: str = "", section: str = "steps") -> str:
    return f"{section}:\n  - {{name: warm, sequence: warm{extra}}}\n"


@pytest.mark.parametrize(
    ("on_call", "in_file", "limit"),
    [
        (1.5, None, "1.5"),
        (None, 1.5, "1.5"),
        (1.5, 30, "1.5"),
        (30, 0.1, None),
        ("null", 0.1, None),
    ],
)
def test_the_value_on_the_call_comes_before_the_called_files(
    pytester: pytest.Pytester, on_call: object, in_file: float | None, limit: str | None
) -> None:
    extra = "" if on_call is None else f", timeout_seconds: {on_call}"
    top = "" if in_file is None else f"timeout_seconds: {in_file}\n"
    write(pytester, call(extra) + step("after"), warm=top + (SECOND_HANGS if limit else TWO_WHILES))
    _, _, rows = run(pytester, want=4)
    ran = outcomes(rows)
    if limit is None:
        assert ran["warm"] == ran["two"] == ran["after"] == "done"
    else:
        assert ran["warm"] == ran["two"] == "errored"
        assert ran_past("warm", limit) in message_of(rows, "two")
        # The caller's `on_error` (stop) decides.
        assert ran["after"] is None


def test_a_profile_step_gives_a_call_its_value_before_the_called_files(
    pytester: pytest.Pytester,
) -> None:
    write(pytester, call(), warm="timeout_seconds: 30\n" + SECOND_HANGS)
    write_default_profile(pytester, "sequence: buck\nsteps:\n  warm: {timeout_seconds: 1.5}\n")
    _, _, rows = run(pytester, want=3)
    assert outcomes(rows)["warm"] == "errored"
    assert ran_past("warm", "1.5") in message_of(rows, "two")


def test_on_error_continue_on_the_call_goes_on_after_the_called_cleanup(
    pytester: pytest.Pytester,
) -> None:
    write(
        pytester,
        call(", timeout_seconds: 1.5, on_error: continue") + step("after"),
        warm=SLOW,
    )
    _, run_row, rows = run(pytester, want=5)
    assert outcomes(rows) == {
        "warm": "errored",
        "one": "done",
        "two": "errored",
        "power_off": "done",
        "after": "done",
    }
    assert run_row.outcome == "errored"


def test_a_called_sequence_out_of_time_between_two_steps_errors_the_call(
    pytester: pytest.Pytester,
) -> None:
    slow_after = step("one", "tests/test_rail.py::test_slow_after")
    write(
        pytester,
        call(", timeout_seconds: 1.5, on_error: continue") + step("after"),
        warm=f"steps:\n{slow_after}{step('two')}",
    )
    _, _, rows = run(pytester, want=4)
    ran = outcomes(rows)
    assert (ran["warm"], ran["one"], ran["two"]) == ("errored", "done", None)
    assert ran_past("warm", "1.5") in message_of(rows, "two")
    assert ran["after"] == "done"


def test_the_callers_limit_leaves_the_called_cleanup_alone(pytester: pytest.Pytester) -> None:
    short = "tests/test_rail.py::test_hangs_with_little_time_left"
    warm = f"steps:\n{step('one')}{step('two', short)}cleanup:\n{step('power_off', OFF)}"
    write(pytester, "timeout_seconds: 60\n" + call(), warm=warm)
    _, run_row, rows = run(pytester, want=4)
    assert outcomes(rows) == {
        "warm": "errored",
        "one": "done",
        "two": "errored",
        "power_off": "done",
    }
    assert ran_past("buck", "60") in message_of(rows, "two")
    assert ran_past("buck", "60") in (run_row.message or "")


@pytest.mark.parametrize(("on_call", "ran"), [("", "done"), (", timeout_seconds: 0.3", "errored")])
def test_a_call_under_cleanup_takes_only_the_value_on_the_call(
    pytester: pytest.Pytester, on_call: str, ran: str
) -> None:
    write(
        pytester,
        f"steps:\n{step('a')}" + call(on_call, "cleanup"),
        warm=f"timeout_seconds: 0.1\nsteps:\n{step('one', WHILE)}",
    )
    _, _, rows = run(pytester, want=3)
    assert outcomes(rows)["one"] == ran


@pytest.mark.parametrize(("swept", "ran"), [("call", "done"), ("file", "errored")])
def test_sweeps_on_the_call_give_each_pass_the_time_and_the_files_own_do_not(
    pytester: pytest.Pytester, swept: str, ran: str
) -> None:
    sweeps = "sweeps: [{temp: [1, 2, 3]}]"
    at = 'name: one, test: "tests/test_rail.py::test_at", params: {temp: {param: temp}}'
    inner = f"params: {{temp: 25}}\nsteps:\n  - {{{at}}}\n"
    if swept == "call":
        write(pytester, call(f", timeout_seconds: 1.5, {sweeps}"), warm=inner)
    else:
        own = f'steps:\n  - {{name: one, test: "tests/test_rail.py::test_at", {sweeps}}}\n'
        write(pytester, call(", timeout_seconds: 1.5"), warm=own)
    _, _, rows = run(pytester, want=2)
    assert {r.outcome for r in rows} == {ran}


# --- what counts for no clock ---


@pytest.fixture
def sequence_clock():
    reset_sequence_clocks()
    clock = SequenceClock("buck", 0.2)
    interrupt_by([clock])
    yield clock
    reset_sequence_clocks()


def test_a_wait_for_a_person_stops_a_sequences_clock(sequence_clock: SequenceClock) -> None:
    with step_timeout(None, "a"):
        with paused_step_timeout():
            time.sleep(0.4)
    assert not sequence_clock.expired()
    assert sequence_clock.left() > 0.1


def test_a_debugger_turns_a_sequences_clock_off(sequence_clock: SequenceClock) -> None:
    with step_timeout(None, "a"):
        drop_step_timeout()
        time.sleep(0.4)
    assert not sequence_clock.expired()


def test_a_sequences_time_limit_leaves_a_loop_of_subtests(pytester: pytest.Pytester) -> None:
    test = "tests/test_rail.py::test_blocks"
    write(pytester, f"timeout_seconds: 0.4\nsteps:\n{step('a', test)}")
    _, _, rows = run(pytester, want=1)
    assert outcomes(rows) == {"a": "errored"}
    assert (pytester.path / "log").read_text() == "0"
