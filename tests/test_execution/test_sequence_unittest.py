"""A step that names a method of a ``unittest.TestCase`` runs it as pytest runs it (#322)."""

from __future__ import annotations

import signal
import textwrap
import unittest

import pytest

from testerkit.cli.validate import validate_project
from testerkit.pytest_plugin import unittest_step
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_on_fail import outcomes, run_all_steps
from tests.test_execution.test_sequence_roles import STATION
from tests.test_execution.test_sequence_run import DEFAULTS, write_project

pytest_plugins = ["pytester"]

TESTS = textwrap.dedent(
    """
    import asyncio
    import functools
    import os
    import signal
    import time
    import unittest
    from unittest import mock
    import pytest

    def passes_three(method):
        @functools.wraps(method)
        def wrapper(self, *mocks):
            return method(self, 3, *mocks)
        return wrapper

    def log(*words):
        with open("log", "a") as handle:
            handle.write(" ".join(str(w) for w in words) + " ")

    def time_runs_out():
        signal.raise_signal(signal.SIGALRM)  # as the step's clock does

    class TestSupply(unittest.TestCase):
        @classmethod
        def setUpClass(cls):
            log("setUpClass")

        @classmethod
        def tearDownClass(cls):
            log("tearDownClass")

        def setUp(self):
            self.rail = 3.3
            log("setUp")

        def tearDown(self):
            log("tearDown")

        def test_rail(self):
            self.addCleanup(log, "cleanup")
            self.assertEqual(self.rail, 3.3)
            log("test")

        def test_vin(self, vin=0):
            self.assertEqual(self.rail, 3.3)
            log("vin", vin)

        def helper(self):
            log("helper", self.rail)

        def test_bad(self):
            self.assertEqual(1, 2)

        def test_skips(self):
            self.skipTest("no load fitted")

        @unittest.skip("broken jig")
        def test_skipped(self):
            log("never")

        @unittest.expectedFailure
        def test_known(self):
            self.assertEqual(1, 2)

        @unittest.expectedFailure
        def test_fixed(self):
            pass

        @unittest.expectedFailure
        def test_known_hangs(self):
            time.sleep(30)

        def test_hangs(self):
            time.sleep(30)

        def test_second_time(self):
            with open("tried", "a") as tries:
                tries.write("x")
            with open("tried") as tries:
                self.assertEqual(tries.read(), "xx")

        def test_stopped(self):
            raise KeyboardInterrupt

        def test_needs(self, verify):
            pass

    class TestJudged(unittest.TestCase):
        @pytest.fixture(autouse=True)
        def _take(self, verify):
            self.verify = verify

        def test_rail(self):
            self.verify("v_rail", 3.3)

    class TestSlowAround(unittest.TestCase):
        def setUp(self):
            time.sleep(0.4)

        def tearDown(self):
            time.sleep(0.4)
            log("switched-off")

        def test_rail(self):
            pass

    class TestNoSupply(unittest.TestCase):
        def setUp(self):
            raise RuntimeError("no supply")

        def test_rail(self):
            pass

    @unittest.skip("no such board")
    class TestAbsent(unittest.TestCase):
        def test_rail(self):
            log("never")

    class TestNotNamed(unittest.TestCase):
        def test_rail(self):
            log("not-a-step")

    class TestLoops(unittest.TestCase):
        def tearDown(self):
            log("tearDown")

        def test_sweeps_itself(self):
            for i in range(4):
                with self.subTest(i=i):
                    log(i)
                    time_runs_out()
                    time.sleep(1.5)

        def test_stopped_inside(self):
            for i in range(4):
                with self.subTest(i=i):
                    log(i)
                    os.kill(os.getpid(), signal.SIGINT)
                    time.sleep(5)

        def test_second_time(self):
            with self.subTest("jig"):
                with open("tried", "a") as tries:
                    tries.write("x")
                with open("tried") as tries:
                    self.assertEqual(tries.read(), "xx")

    class TestPairs(unittest.TestCase):
        def setUp(self):
            self.down = "passed"

        def tearDown(self):
            if self.down == "failed":
                self.assertEqual("down", "")

        def end(self, how):
            if how == "failed":
                self.assertEqual(1, 2)
            if how == "errored":
                raise RuntimeError("boom")
            if how == "skipped":
                self.skipTest("no load fitted")

        def test_pair(self, sub="passed", body="passed", down="passed"):
            self.down = down
            with self.subTest("first"):
                self.end(sub)
            self.end(body)

    class TestSkipsInside(unittest.TestCase):
        @pytest.fixture(autouse=True)
        def _take(self, verify):
            self.verify = verify

        def test_rail(self):
            with self.subTest("no load"):
                self.skipTest("no load fitted")
            with self.subTest("expected"):
                pytest.xfail("known")
            with self.subTest("rail"):
                self.verify("v_rail", 3.3)

    def test_blocks(subtests):
        for i in range(4):
            with subtests.test(i=i):
                log(i)
                time_runs_out()
                time.sleep(1.5)

    class TestDecorated(unittest.TestCase):
        @mock.patch("os.getcwd", return_value="here")
        @mock.patch("os.getpid")
        def test_patched(self, getpid, getcwd):
            self.assertTrue(getpid is not None and getcwd is not None)

        @mock.patch.multiple("os", getcwd=mock.DEFAULT)
        def test_patched_by_name(self, getcwd):
            pass

        @mock.patch("os.getcwd")
        @passes_three
        def test_patched_over(self, value, getcwd):
            self.assertEqual(value, 3)

        @passes_three
        @mock.patch("os.getcwd")
        def test_patched_under(self, getcwd, value):
            pass

        @mock.patch("os.getcwd")
        def test_patched_and_more(self, getcwd, vin):
            pass

        @passes_three
        def test_passed(self, value):
            self.assertEqual(value, 3)

        def test_vectors(self, vectors):
            pass

    class TestAsyncJudged(unittest.IsolatedAsyncioTestCase):
        @pytest.fixture(autouse=True)
        def _take(self, verify, measure, context, observe):
            self.verify, self.measure = verify, measure
            self.context, self.observe = context, observe

        async def asyncSetUp(self):
            self.context.configure("vin", 12)

        async def test_rail(self):
            await asyncio.sleep(0)
            self.observe("ambient", 21)
            self.measure("i_in", 0.5)
            self.verify("v_rail", 3.3)

        async def test_bad(self):
            self.verify("v_rail", 9.9)

        async def test_hangs(self):
            await asyncio.sleep(30)

        async def test_stopped(self):
            os.kill(os.getpid(), signal.SIGINT)
            await asyncio.sleep(5)

    class TestAsync(unittest.IsolatedAsyncioTestCase):
        async def asyncSetUp(self):
            self.rail = 3.3

        async def test_vin(self, vin=0):
            await asyncio.sleep(0)
            self.assertEqual(vin, 5)
    """
)


def _step(name: str, method: str, case: str = "TestSupply", extra: str = "") -> str:
    return f'  - {{name: {name}, test: "tests/test_rail.py::{case}::{method}"{extra}}}\n'


def _run(pytester: pytest.Pytester, steps: str, *, want: int):
    write_project(pytester, f"{DEFAULTS}\nsteps:\n{steps}", test_src=TESTS)
    return run_all_steps(pytester, "--sequence", "buck", want=want)


def _log(pytester: pytest.Pytester) -> str:
    return (pytester.path / "log").read_text().strip()


def test_a_method_runs_with_its_set_up_tear_down_and_cleanups(
    pytester: pytest.Pytester,
) -> None:
    _, _, rows = _run(
        pytester,
        _step("rail", "test_rail")
        + _step("vin", "test_vin", extra=", sweeps: [{vin: [1, 2]}]")
        + _step("fixed", "test_vin", extra=", params: {vin: 7}")
        + '  - {name: help, action: "tests/test_rail.py::TestSupply::helper"}\n',
        want=4,
    )
    assert outcomes(rows) == {"rail": "done", "vin": "done", "fixed": "done", "help": "done"}
    one = "setUp {} tearDown "
    assert _log(pytester) == (
        "setUpClass setUp test tearDown cleanup "
        + one.format("vin 1")
        + one.format("vin 2")
        + one.format("vin 7")
        + one.format("helper 3.3")
        + "tearDownClass"
    )


def test_each_way_a_method_can_end_is_saved_as_pytest_reports_it(
    pytester: pytest.Pytester,
) -> None:
    on = ", on_error: continue"
    result, _, rows = _run(
        pytester,
        _step("no_supply", "test_rail", "TestNoSupply", on)
        + _step("bad", "test_bad")
        + _step("skips", "test_skips")
        + _step("skipped", "test_skipped")
        + _step("absent", "test_rail", "TestAbsent")
        + _step("known", "test_known")
        + _step("fixed", "test_fixed", extra=on)
        + _step("hangs", "test_hangs", extra=", timeout_seconds: 0.3" + on)
        + _step("known_hangs", "test_known_hangs", extra=", timeout_seconds: 0.3" + on)
        + _step("again", "test_second_time", extra=", retry: {max_retries: 1}")
        + _step("async", "test_vin", "TestAsync", ", params: {vin: 5}")
        + _step("judged", "test_rail", "TestJudged")
        + _step("slow", "test_rail", "TestSlowAround", ", timeout_seconds: 0.3"),
        want=14,
    )
    ended = {(r.step_name, r.step_retry): r.outcome for r in rows}
    assert ended == {
        ("no_supply", 0): "errored",
        ("bad", 0): "failed",
        ("skips", 0): "skipped",
        ("skipped", 0): "skipped",
        ("absent", 0): "skipped",
        ("known", 0): "passed",
        ("fixed", 0): "errored",  # an unexpected success, as in a run without a sequence
        ("hangs", 0): "errored",
        ("known_hangs", 0): "errored",
        ("again", 0): "failed",
        ("again", 1): "done",
        ("async", 0): "done",
        ("judged", 0): "passed",  # an autouse fixture hands the case its ``verify``
        ("slow", 0): "done",  # setUp and tearDown are not counted
    }
    said = {r.step_name: r.message or "" for r in rows if r.step_retry == 0}
    assert "no supply" in said["no_supply"]
    assert "no load fitted" in said["skips"]
    assert "broken jig" in said["skipped"]
    assert said["known"].startswith("expected failure")
    assert "ran past its limit" in said["hangs"]
    assert "ran past its limit" in said["known_hangs"]
    assert "never" not in _log(pytester) and "not-a-step" not in _log(pytester)
    # The step that ran out of time was torn down, and so was each attempt of the retried one.
    assert "switched-off" in _log(pytester)
    words = _log(pytester).split()
    assert words.count("setUp") == words.count("tearDown")
    assert "Unexpected success" in said["fixed"]
    result.stdout.fnmatch_lines(["*no supply*"])


def test_a_stop_in_a_method_runs_its_tear_down_and_the_cleanup_steps(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        f"{DEFAULTS}\nsteps:\n{_step('stop', 'test_stopped')}{_step('after', 'test_rail')}"
        f"cleanup:\n{_step('power_off', 'helper')}",
        test_src=TESTS,
    )
    _, run_row, rows = run_all_steps(pytester, "--sequence", "buck", want=3)
    assert run_row.outcome == "terminated"
    assert outcomes(rows) == {"stop": "terminated", "after": None, "power_off": "done"}
    assert _log(pytester) == "setUpClass setUp tearDown setUp helper 3.3 tearDown tearDownClass"


def test_an_argument_that_unittest_cannot_fill_is_refused_before_the_first_step(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        f"{DEFAULTS}\nsteps:\n{_step('rail', 'test_rail')}{_step('needs', 'test_needs')}",
        test_src=TESTS,
    )
    result = run_pytest(pytester, "--sequence", "buck")
    assert result.ret != 0
    out = "\n".join(result.outlines + result.errlines)
    assert "steps.needs.params.verify" in out and "no fixtures" in out
    assert not (pytester.path / "log").exists()


def test_validate_says_that_unittest_gives_a_method_no_fixtures(
    pytester: pytest.Pytester,
) -> None:
    write_project(pytester, f"{DEFAULTS}\nsteps:\n{_step('needs', 'test_needs')}", test_src=TESTS)
    (pytester.path / "testerkit.yaml").write_text("name: cases\n")
    said = validate_project(pytester.path).model_dump_json()
    assert "gets no value, and `unittest` gives a method no fixtures" in said


def test_a_step_with_re_pointed_roles_runs_the_case(pytester: pytest.Pytester) -> None:
    source = textwrap.dedent(
        """
        import unittest
        import pytest

        @pytest.mark.usefixtures("dmm")
        class TestMeter(unittest.TestCase):
            @classmethod
            def setUpClass(cls):
                cls.ready = True

            def setUp(self):
                self.assertTrue(self.ready)

            def test_meter(self):
                pass
        """
    )
    write_project(
        pytester,
        f"{DEFAULTS}\nsteps:\n"
        '  - {name: m, test: "tests/test_rail.py::TestMeter::test_meter", roles: {dmm: dmm_b}}\n',
        test_src=source,
    )
    (pytester.path / "stations").mkdir()
    (pytester.path / "stations" / "bench.yaml").write_text(STATION)
    _, _, rows = run_all_steps(
        pytester, "--sequence", "buck", "--station-definition=bench", "--mock-instruments", want=1
    )
    assert outcomes(rows) == {"m": "done"}


@pytest.mark.parametrize(
    "test", ["TestLoops::test_sweeps_itself", "test_blocks"], ids=["subTest", "subtests"]
)
def test_a_time_limit_leaves_a_loop_of_subtests(pytester: pytest.Pytester, test: str) -> None:
    """The loop fires the step's clock itself after its first line, so the limit cannot run out
    before the loop has begun."""
    step = f'  - {{name: a, test: "tests/test_rail.py::{test}", timeout_seconds: 0.5}}\n'
    _, _, rows = _run(pytester, step, want=1)
    assert outcomes(rows) == {"a": "errored"}
    assert _log(pytester) == ("0 tearDown" if "::" in test else "0")


def test_a_stop_leaves_a_loop_of_subtests(pytester: pytest.Pytester) -> None:
    held = signal.getsignal(signal.SIGINT)
    signal.signal(signal.SIGINT, signal.SIG_DFL)  # the inner run takes it, as a process of its own
    try:
        _, _, rows = _run(pytester, _step("a", "test_stopped_inside", "TestLoops"), want=1)
    finally:
        signal.signal(signal.SIGINT, held)
    assert outcomes(rows) == {"a": "terminated"}
    assert _log(pytester) == "0 tearDown"


def test_a_failed_subtest_is_retried(pytester: pytest.Pytester) -> None:
    step = _step("a", "test_second_time", "TestLoops", ", retry: {max_retries: 1}")
    _, _, rows = _run(pytester, step, want=2)
    assert sorted((r.step_retry, r.outcome) for r in rows) == [(0, "failed"), (1, "done")]


@pytest.mark.parametrize("sub", ["passed", "failed", "errored"])
def test_method_skip_after_subtest(pytester: pytest.Pytester, sub: str) -> None:
    params = f", params: {{sub: {sub}, body: skipped}}"
    step = _step("a", "test_pair", "TestPairs", params + ", retry: {max_retries: 1}")
    expected = ["skipped"] if sub == "passed" else [sub, sub]
    result, _, rows = _run(pytester, step, want=len(expected))
    assert sorted((r.step_retry, r.outcome) for r in rows) == list(enumerate(expected))
    assert result.parseoutcomes().get("rerun", 0) == len(expected) - 1


@pytest.mark.parametrize(
    "method",
    [
        "test_patched",
        "test_passed",
        "test_patched_by_name",
        "test_patched_over",
        "test_patched_under",
    ],
)
def test_an_argument_a_decorator_passes_is_not_asked_for(
    pytester: pytest.Pytester, method: str
) -> None:
    _, _, rows = _run(pytester, _step("a", method, "TestDecorated"), want=1)
    assert outcomes(rows) == {"a": "done"}


@pytest.mark.parametrize(
    ("method", "extra", "argument"),
    [("test_patched_and_more", "", "vin"), ("test_vectors", ", sweeps: [{vin: [1]}]", "vectors")],
)
def test_the_run_and_validate_name_the_argument_unittest_cannot_fill(
    pytester: pytest.Pytester, method: str, extra: str, argument: str
) -> None:
    write_project(
        pytester,
        f"{DEFAULTS}\nsteps:\n{_step('a', method, 'TestDecorated', extra)}",
        test_src=TESTS,
    )
    (pytester.path / "testerkit.yaml").write_text("name: cases\n")
    why = f"argument `{argument}` of `tests/test_rail.py::TestDecorated::{method}` gets no value"
    result = run_pytest(pytester, "--sequence", "buck")
    assert result.ret != 0 and why in "\n".join(result.outlines + result.errlines)
    assert why in validate_project(pytester.path).model_dump_json()


def test_an_async_method_records_on_its_step(pytester: pytest.Pytester) -> None:
    _, _, rows = _run(pytester, _step("rail", "test_rail", "TestAsyncJudged"), want=1)
    assert outcomes(rows) == {"rail": "passed"}
    row = rows[0]
    assert (row.inputs, row.outputs, row.measurement_count) == ({"vin": 12}, {"ambient": 21}, 2)


def test_a_time_limit_and_a_stop_interrupt_an_async_method(pytester: pytest.Pytester) -> None:
    held = signal.getsignal(signal.SIGINT)
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    try:
        _, _, rows = _run(
            pytester,
            _step(
                "hangs",
                "test_hangs",
                "TestAsyncJudged",
                ", timeout_seconds: 0.3, on_error: continue",
            )
            + _step("stop", "test_stopped", "TestAsyncJudged"),
            want=2,
        )
    finally:
        signal.signal(signal.SIGINT, held)
    assert outcomes(rows) == {"hangs": "errored", "stop": "terminated"}


@pytest.mark.parametrize("handed_over", [True, False])
def test_a_retried_async_method_never_ends_pytest(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, handed_over: bool
) -> None:
    """Without the attribute ``unittest`` keeps its context in, ``verify`` refuses, and the run
    goes on."""
    if not handed_over:
        monkeypatch.setattr(unittest_step, "_ASYNC_CONTEXT", "_gone")
    steps = _step(
        "a",
        "test_bad",
        "TestAsyncJudged",
        ", retry: {max_retries: 1}, on_fail: continue, on_error: continue",
    )
    steps += _step("after", "test_rail")
    result, _, rows = _run(pytester, steps, want=3)
    assert "INTERNALERROR" not in result.stdout.str()
    ended = "failed" if handed_over else "errored"
    assert sorted((r.step_name, r.step_retry, r.outcome) for r in rows) == [
        ("a", 0, ended),
        ("a", 1, ended),
        ("after", 0, "done"),
    ]
    if not handed_over:
        assert all("run scope" in (r.message or "") for r in rows if r.step_name == "a")


def test_python_keeps_the_context_of_an_async_case_where_testerkit_hands_it_over() -> None:
    case = type("Case", (unittest.IsolatedAsyncioTestCase,), {"test": lambda self: None})("test")
    assert hasattr(case, unittest_step._ASYNC_CONTEXT), (
        f"this Python's IsolatedAsyncioTestCase has no `{unittest_step._ASYNC_CONTEXT}`: "
        "`verify` and `measure` no longer work in an async method that a step runs"
    )


@pytest.mark.parametrize("retry", ["", ", retry: {max_retries: 1}"], ids=["once", "retried"])
def test_a_skip_inside_a_subtest_leaves_the_step_whole(
    pytester: pytest.Pytester, retry: str
) -> None:
    _, _, rows = _run(pytester, _step("a", "test_rail", "TestSkipsInside", retry), want=1)
    assert outcomes(rows) == {"a": "passed"}


@pytest.mark.parametrize("retried", [False, True], ids=["once", "retried"])
@pytest.mark.parametrize("down", ["passed", "failed"])
@pytest.mark.parametrize("body", ["passed", "failed", "errored"])
@pytest.mark.parametrize("sub", ["passed", "failed", "errored"])
def test_a_failed_subtest_and_a_failure_of_the_method_are_one_failure_of_the_step(
    pytester: pytest.Pytester, sub: str, body: str, down: str, retried: bool
) -> None:
    extra = f", params: {{sub: {sub}, body: {body}, down: {down}}}"
    extra += ", retry: {max_retries: 1}" if retried else ""
    steps = _step("a", "test_pair", "TestPairs", extra) + _step("after", "test_rail")
    if "errored" in (sub, body):
        ended = "errored"
    else:
        ended = "failed" if "failed" in (sub, body, down) else "done"
    # A method and a ``tearDown`` that both end badly are two reports to pytest, with or without a
    # subtest: the second is an error of the teardown, and a retry counts both.
    twice = body != "passed" and down == "failed"
    attempts_made = 1 + retried * (ended != "done")
    result, _, rows = _run(pytester, steps, want=1 + attempts_made)
    attempts = sorted((r.step_retry, r.outcome) for r in rows if r.step_name == "a")
    assert attempts == [(attempt, ended) for attempt in range(attempts_made)]
    # `on_error` (stop) keeps the next step from starting; a failure does not.
    assert outcomes(rows)["after"] == (None if ended == "errored" or twice else "done")
    assert result.parseoutcomes().get("rerun", 0) == (attempts_made - 1) * (1 + twice)


def test_a_method_and_its_tear_down_that_both_fail_keep_both_messages(
    pytester: pytest.Pytester,
) -> None:
    # The method's failure is the step's verdict and the ``tearDown`` failure errors the
    # run, so the step's message has to carry both reasons (#370).
    extra = ", params: {sub: passed, body: failed, down: failed}"
    _, run, rows = _run(pytester, _step("a", "test_pair", "TestPairs", extra), want=1)
    assert run.outcome == "errored"
    assert [r.outcome for r in rows] == ["failed"]
    assert rows[0].message is not None
    assert "1 != 2" in rows[0].message
    assert "'down' != ''" in rows[0].message
