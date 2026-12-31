"""Wherever a sequence's time runs out, the run ends the same way (Y320): the run or the call is
errored with the sequence's message, pytest does not exit 0, nothing more of the sequence
starts, and everything that was switched on is switched off."""

from __future__ import annotations

import textwrap
import time
from xml.etree import ElementTree

import pytest

from tests.test_execution.test_sequence_on_fail import outcomes, run_all_steps
from tests.test_execution.test_sequence_run import DEFAULTS, write_project
from tests.test_execution.test_sequence_time_limit import message_of, ran_past, run, step

pytest_plugins = ["pytester"]

TESTS = textwrap.dedent(
    """
    import threading
    import time
    import pytest

    def note(text):
        with open("log", "a") as handle:
            handle.write(text + "\\n")

    @pytest.fixture(scope="module", autouse=True)
    def bench():
        note("BENCH ON")
        yield
        note("BENCH OFF")

    def slow(before, after):
        time.sleep(before)
        note("on")
        yield
        time.sleep(after)
        note("off")

    @pytest.fixture
    def function_setup():
        yield from slow(30, 0)

    @pytest.fixture
    def function_teardown():
        yield from slow(0, 1.0)

    @pytest.fixture(scope="class")
    def class_setup():
        yield from slow(30, 0)

    @pytest.fixture(scope="class")
    def class_teardown():
        yield from slow(0, 1.0)

    @pytest.fixture(scope="module")
    def module_setup():
        yield from slow(30, 0)

    @pytest.fixture(scope="module")
    def module_teardown():
        yield from slow(0, 1.0)

    @pytest.fixture(scope="session")
    def session_setup():
        yield from slow(30, 0)

    @pytest.fixture(scope="session")
    def session_teardown():
        yield from slow(0, 1.0)

    def test_ok(context):
        pass

    def test_hangs(context):
        time.sleep(30)

    def test_misses(context, verify):
        note("attempt")
        verify("v_rail", 9.9)

    def test_stopped_in_the_delay(context, verify, request):
        note("attempt")
        # What the handler of Ctrl-C and of the operator's Stop does.
        gate = request.config.pluginmanager.get_plugin("testerkit-sequence-cleanup")
        threading.Timer(0.3, gate.stop_arrived).start()
        verify("v_rail", 9.9)

    def test_function_setup(context, function_setup):
        pass

    def test_function_teardown(context, function_teardown):
        pass

    class TestSupply:
        def test_class_setup(self, context, class_setup):
            pass

        def test_class_teardown(self, context, class_teardown):
            pass

    def test_module_setup(context, module_setup):
        pass

    def test_module_teardown(context, module_teardown):
        pass

    def test_session_setup(context, session_setup):
        pass

    def test_session_teardown(context, session_teardown):
        pass
    """
)

RAIL = "tests/test_rail.py::"
# Long enough that opening the run never uses it up.
LIMIT_S = 0.8
# Where the time runs out: the step's test, and whether the step was cut off.
WHERE = {
    "in the step": ("test_hangs", True),
    "function fixture setup": ("test_function_setup", True),
    "function fixture teardown": ("test_function_teardown", False),
    "class fixture setup": ("TestSupply::test_class_setup", True),
    "class fixture teardown": ("TestSupply::test_class_teardown", False),
    "module fixture setup": ("test_module_setup", True),
    "module fixture teardown": ("test_module_teardown", False),
    "session fixture setup": ("test_session_setup", True),
    "session fixture teardown": ("test_session_teardown", False),
    "retry delay": ("test_misses", True),
}
RETRY = ", retry: {max_retries: 2, delay_seconds: 30}"
CLEANUP = f"cleanup:\n{step('power_off')}"


def the_step(where: str, name: str = "a") -> str:
    test, _ = WHERE[where]
    return step(name, RAIL + test, RETRY if where == "retry delay" else "")


def write(pytester: pytest.Pytester, buck: str, **callees: str) -> None:
    write_project(pytester, f"{DEFAULTS}\n{buck}", test_src=TESTS)
    for name, callee in callees.items():
        (pytester.path / "sequences" / f"{name}.yaml").write_text(f"{DEFAULTS}\n{callee}")


def switched_off(pytester: pytest.Pytester) -> None:
    log = (pytester.path / "log").read_text().splitlines()
    assert log.count("BENCH ON") == log.count("BENCH OFF") == 1
    assert log.count("on") == log.count("off")
    assert log.count("attempt") <= 1


def run_and_be_told(pytester: pytest.Pytester, *, want: int):
    """``run``, with the terminal's summary in full and a JUnit file."""
    return run_all_steps(pytester, "--sequence", "buck", "-vv", "--junitxml=junit.xml", want=want)


def told_as_failed(pytester: pytest.Pytester, result: pytest.RunResult, reason: str) -> None:
    """The step whose delay the limit ended is told as failed, with both reasons."""
    counts = result.parseoutcomes()
    assert (counts["failed"], counts.get("rerun")) == (1, None)
    summary = next(line for line in result.outlines if line.startswith("FAILED "))
    assert reason in summary and "v_rail" in summary
    cases = ElementTree.parse(pytester.path / "junit.xml").findall(".//testcase")
    ((name, message),) = [
        (case.get("name"), problem.get("message", ""))
        for case in cases
        for problem in [*case.findall("failure"), *case.findall("error")]
    ]
    assert reason in message and "v_rail" in message
    assert [case.get("name") for case in cases].count(name) == 1


# The teardown of a module or session fixture comes with the last step of the run, so it is
# inside the limit only where no cleanup step follows.
WIDE = ["module fixture teardown", "session fixture teardown"]


@pytest.mark.parametrize("where", WIDE)
def test_a_wider_teardown_after_the_last_step_counts(pytester: pytest.Pytester, where: str) -> None:
    write(pytester, f"timeout_seconds: {LIMIT_S}\nsteps:\n{the_step(where)}")
    result, run_row, rows = run(pytester, want=1)
    assert result.ret == pytest.ExitCode.TESTS_FAILED
    assert run_row.outcome == "errored"
    assert ran_past("buck", str(LIMIT_S)) in (run_row.message or "")
    assert outcomes(rows) == {"a": "done"}
    switched_off(pytester)


@pytest.mark.parametrize("more", [True, False], ids=["more steps", "last step"])
@pytest.mark.parametrize("where", [name for name in WHERE if name not in WIDE])
def test_the_runs_own_sequence(pytester: pytest.Pytester, where: str, more: bool) -> None:
    after = step("b") if more else ""
    write(pytester, f"timeout_seconds: {LIMIT_S}\nsteps:\n{the_step(where)}{after}{CLEANUP}")
    result, run_row, rows = run_and_be_told(pytester, want=3 if more else 2)
    ran = outcomes(rows)
    if where == "retry delay":
        told_as_failed(pytester, result, ran_past("buck", str(LIMIT_S)))
    assert result.ret == pytest.ExitCode.TESTS_FAILED
    assert run_row.outcome == "errored"
    assert ran_past("buck", str(LIMIT_S)) in (run_row.message or "")
    cut = WHERE[where][1]
    # A teardown is never cut off, so the step in whose teardown it ran out keeps its outcome.
    assert ran["a"] == ("errored" if cut else "done")
    if cut:
        assert ran_past("buck", str(LIMIT_S)) in message_of(rows, "a")
    if more:
        assert ran["b"] is None
        assert ran_past("buck", str(LIMIT_S)) in message_of(rows, "b")
    assert ran["power_off"] == "done"
    assert "StashKey" not in result.stdout.str()
    assert len([r for r in rows if r.step_name == "a"]) == 1
    switched_off(pytester)


def called(levels: int, extra: str, inner: str) -> tuple[str, dict[str, str]]:
    """A call `warm` of *levels* levels whose limit is on *extra*, around *inner*."""
    if levels == 1:
        return f"  - {{name: warm, sequence: warm{extra}}}\n", {"warm": inner}
    deep = "steps:\n  - {name: deep, sequence: deep}\n"
    return (
        f"  - {{name: warm, sequence: warm{extra}}}\n",
        {"warm": deep, "deep": inner},
    )


LIMIT = f", timeout_seconds: {LIMIT_S}, on_error: continue"
NEEDS = '  - {name: needs, test: "tests/test_rail.py::test_ok", requires: [warm]}\n'


@pytest.mark.parametrize(
    ("levels", "more"),
    [(1, True), (1, False), (2, False)],
    ids=["one level", "one level, last step", "two levels"],
)
@pytest.mark.parametrize(
    "where", ["in the step", "function fixture teardown", "module fixture setup", "retry delay"]
)
def test_a_called_sequence(pytester: pytest.Pytester, where: str, levels: int, more: bool) -> None:
    inner = f"steps:\n{the_step(where)}{step('b') if more else ''}{CLEANUP}"
    call, callees = called(levels, LIMIT, inner)
    write(pytester, f"steps:\n{call}{NEEDS}{step('after')}", **callees)
    result, run_row, rows = run_and_be_told(pytester, want=4)
    ran = outcomes(rows)
    if where == "retry delay":
        told_as_failed(pytester, result, ran_past("warm", str(LIMIT_S)))
    assert result.ret == pytest.ExitCode.TESTS_FAILED
    assert run_row.outcome == "errored"
    assert ran["warm"] == "errored"
    assert ran["needs"] == "skipped"
    assert "requires 'warm', which errored" in message_of(rows, "needs")
    assert ran["after"] == "done"
    assert ran["power_off"] == "done"
    if more:
        assert ran["b"] is None
        assert ran_past("warm", str(LIMIT_S)) in message_of(rows, "b")
    switched_off(pytester)


@pytest.mark.parametrize("last", [True, False], ids=["last step", "more steps"])
@pytest.mark.parametrize("where", ["in the step", "function fixture teardown", "retry delay"])
def test_a_call_under_setup(pytester: pytest.Pytester, where: str, last: bool) -> None:
    inner = f"steps:\n{the_step(where)}{'' if last else step('b')}"
    write(
        pytester,
        f"setup:\n  - {{name: warm, sequence: warm, timeout_seconds: {LIMIT_S}}}\n"
        f"steps:\n{step('after')}{CLEANUP}",
        warm=inner,
    )
    result, run_row, rows = run(pytester, want=3)
    ran = outcomes(rows)
    assert result.ret == pytest.ExitCode.TESTS_FAILED
    assert run_row.outcome == "errored"
    assert ran["warm"] == "errored"
    assert ran["after"] == "skipped"
    assert "setup step 'warm' errored" in message_of(rows, "after")
    assert ran["power_off"] == "done"
    switched_off(pytester)


def test_a_swept_call_that_runs_out_in_every_row(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        f"steps:\n  - {{name: warm, sequence: warm{LIMIT}, sweeps: [{{temp: [1, 2]}}]}}\n{NEEDS}",
        warm=f"params: {{temp: 25}}\nsteps:\n{the_step('function fixture teardown')}",
    )
    result, run_row, rows = run(pytester, want=4)
    assert result.ret == pytest.ExitCode.TESTS_FAILED
    assert run_row.outcome == "errored"
    # Each row has its own time, so the second one runs too.
    assert [r.outcome for r in rows if r.step_name == "a"] == ["done", "done"]
    assert (outcomes(rows)["warm"], outcomes(rows)["needs"]) == ("errored", "skipped")
    switched_off(pytester)


def test_a_call_that_stops_the_caller_after_its_last_step(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        f"steps:\n  - {{name: warm, sequence: warm, timeout_seconds: {LIMIT_S}}}\n{step('after')}",
        warm=f"steps:\n{the_step('function fixture teardown')}",
    )
    result, _, rows = run(pytester, want=3)
    assert result.ret == pytest.ExitCode.TESTS_FAILED
    assert outcomes(rows) == {"warm": "errored", "a": "done", "after": None}


def test_a_retry_with_a_condition_stops_at_the_limit_too(pytester: pytest.Pytester) -> None:
    retry = ", retry: {max_retries: 2, delay_seconds: 30, when: failed}"
    test = step("a", RAIL + "test_misses", retry)
    write(pytester, f"timeout_seconds: {LIMIT_S}\nsteps:\n{test}")
    result, run_row, rows = run(pytester, want=1)
    assert result.ret == pytest.ExitCode.TESTS_FAILED
    assert (run_row.outcome, outcomes(rows)) == ("errored", {"a": "errored"})
    switched_off(pytester)


def test_a_limit_too_short_for_anything_errors_the_run(pytester: pytest.Pytester) -> None:
    write(pytester, f"timeout_seconds: 0.000001\nsteps:\n{step('a')}")
    result, run_row, rows = run(pytester, want=1)
    assert result.ret == pytest.ExitCode.TESTS_FAILED
    assert run_row.outcome == "errored"
    assert ran_past("buck", "1e-06") in (run_row.message or "")
    assert "StashKey" not in result.stdout.str()


# --- a delay before a retry ---


@pytest.mark.parametrize("limit", [None, 20], ids=["no limit", "a longer limit"])
def test_a_stop_ends_the_delay_and_wins(pytester: pytest.Pytester, limit: int | None) -> None:
    top = f"timeout_seconds: {limit}\n" if limit else ""
    retried = step(
        "a", f"{RAIL}test_stopped_in_the_delay", ", retry: {max_retries: 1, delay_seconds: 30}"
    )
    write(pytester, f"{top}steps:\n{retried}{step('b')}")
    began = time.monotonic()
    result, run_row, rows = run(pytester, want=2)
    assert time.monotonic() - began < 20
    assert result.ret == pytest.ExitCode.INTERRUPTED
    assert run_row.outcome == "terminated"
    assert outcomes(rows) == {"a": "failed", "b": None}
    assert "StashKey" not in result.stdout.str()
    switched_off(pytester)


def test_an_attempt_that_fails_before_its_setup_waits_no_longer_than_the_limit(
    pytester: pytest.Pytester,
) -> None:
    retried = step("b", extra=", retry: {max_retries: 1, delay_seconds: 30}")
    write(pytester, f"timeout_seconds: 2\nsteps:\n{step('a')}{retried}")
    conftest = pytester.path / "conftest.py"
    conftest.write_text(
        (conftest.read_text() if conftest.exists() else "")
        + "\nimport pytest\n\n@pytest.hookimpl(tryfirst=True)\n"
        "def pytest_runtest_setup(item):\n"
        "    if item.name == 'b':\n        raise RuntimeError('hook')\n"
    )
    began = time.monotonic()
    result, run_row, rows = run(pytester, want=2)
    assert time.monotonic() - began < 20
    assert result.ret == pytest.ExitCode.TESTS_FAILED
    assert run_row.outcome == "errored"
    assert [(r.step_name, r.outcome) for r in rows] == [("a", "done"), ("b", "errored")]


@pytest.mark.parametrize("before", ["test_ok", "test_misses"], ids=["passing", "stopping"])
@pytest.mark.parametrize("where", ["function fixture teardown", "retry delay"])
def test_a_call_under_cleanup_that_runs_out_warns_of_the_rig(
    pytester: pytest.Pytester, where: str, before: str
) -> None:
    write(
        pytester,
        f"steps:\n{step('a', RAIL + before)}cleanup:\n"
        f"  - {{name: warm, sequence: warm, timeout_seconds: {LIMIT_S}}}\n",
        warm=f"steps:\n{the_step(where, 'ramp')}{step('power_off')}",
    )
    result, _, rows = run(pytester, want=4)
    assert result.ret == pytest.ExitCode.TESTS_FAILED
    assert outcomes(rows)["power_off"] is None
    assert "cleanup step 'warm' errored" in result.stdout.str()
    assert "The rig may not be in a safe state" in result.stdout.str()
    log = (pytester.path / "log").read_text().splitlines()
    assert log.count("on") == log.count("off")
    assert log.count("BENCH ON") == log.count("BENCH OFF") == 1
