"""``on_error`` — ``stop`` (default) or ``continue``: what a step does when it ERRORED.

``on_fail`` acts on a failure (a verdict that missed); ``on_error`` acts on an error (no verdict
was possible: an exception in the test body, an empty reading). Same places and order, retries
first (Y218 (190)).
"""

from __future__ import annotations

import textwrap

import pytest

from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_on_fail import (
    CONFTEST,
    outcomes,
    power_log,
    run_all_steps,
)
from tests.test_execution.test_sequence_run import DEFAULTS, write_default_profile, write_project

pytest_plugins = ["pytester"]

TESTS = textwrap.dedent(
    """
    import pathlib

    import pytest

    def test_ok(context, verify):
        verify("v_rail", 3.3)

    def test_bad(context, verify):
        verify("v_rail", 9.9)

    def test_assert(context):
        assert 1 == 2, "not equal"

    def test_boom(context):
        raise RuntimeError("dmm did not answer")

    def test_none(context, verify):
        verify("v_rail", None)

    def test_flaky_boom(context, verify):
        mark = pathlib.Path("seen_flaky")
        first = not mark.exists()
        mark.write_text("x")
        if first:
            raise RuntimeError("first time")
        verify("v_rail", 3.3)

    @pytest.mark.xfail(reason="known")
    def test_xfail_mark(context):
        raise RuntimeError("known problem")

    @pytest.mark.xfail(reason="known")
    def test_xfail_missed_limit(context, verify):
        verify("v_rail", 9.9)

    def test_xfail_call(context):
        pytest.xfail("known problem")

    @pytest.mark.xfail(strict=True)
    def test_xpass_strict(context):
        pass

    def test_caught_miss(context, verify):
        try:
            verify("v_rail", 9.9)
        except AssertionError:
            pass

    @pytest.mark.xfail(reason="known")
    def test_xfail_caught_miss(context, verify):
        try:
            verify("v_rail", 9.9)
        except AssertionError:
            pass

    def test_exit(context):
        pytest.exit("the test left")

    @pytest.fixture
    def breaks_on_setup():
        raise RuntimeError("the supply would not switch on")

    @pytest.mark.xfail(reason="known")
    def test_xfail_fixture_raises(context, breaks_on_setup):
        pass

    @pytest.fixture
    def breaks_on_teardown_known():
        yield
        raise RuntimeError("the supply would not switch off")

    @pytest.mark.xfail(reason="known")
    def test_xfail_teardown_raises(context, breaks_on_teardown_known):
        pass

    @pytest.mark.xfail(raises=ValueError, reason="known")
    def test_xfail_other_error(context):
        raise RuntimeError("not the expected one")

    @pytest.mark.xfail(strict=True, reason="known")
    def test_xfail_strict_passes(context):
        pass

    @pytest.fixture
    def breaks_on_teardown():
        yield
        raise RuntimeError("the supply would not switch off")

    def test_miss_then_broken_teardown(context, verify, breaks_on_teardown):
        verify("v_rail", 9.9)

    def test_assert_then_broken_teardown(context, breaks_on_teardown):
        assert 1 == 2, "not equal"

    def test_miss_then_raise(context, verify):
        try:
            verify("v_rail", 9.9)
        except AssertionError:
            pass
        raise RuntimeError("dmm did not answer")

    def test_vec(context, verify, vin=5.0):
        if vin == 3:
            raise RuntimeError("bad vin")
        verify("v_rail", 3.3)
    """
)


def write(pytester: pytest.Pytester, steps: str, *, top: str = "") -> None:
    write_project(pytester, f"{DEFAULTS}{top}\nsteps:\n{steps}", test_src=TESTS)
    (pytester.path / "conftest.py").write_text(CONFTEST)


def by_path(rows) -> dict[str, str | None]:
    return {r.step_path: r.outcome for r in rows}


def run(pytester: pytest.Pytester, *args: str, want: int):
    return run_all_steps(pytester, "--sequence", "buck", *args, want=want)


def test_an_exception_stops_the_run_by_default(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        """
  - {name: a, test: "tests/test_rail.py::test_ok"}
  - {name: b, test: "tests/test_rail.py::test_boom"}
  - {name: c, test: "tests/test_rail.py::test_ok"}
""",
    )
    result, run_row, rows = run(pytester, want=3)
    assert outcomes(rows) == {"a": "passed", "b": "errored", "c": None}
    assert run_row.message == "run stopped after `b` errored (on_error: stop)"
    result.stdout.fnmatch_lines(["*step 'b' errored and its `on_error` is `stop`*"])
    # Like -x: the stopping step's teardown ran, nothing else started.
    assert power_log(pytester) == ["a", "off:a", "b", "off:b"]


def test_an_assertion_error_is_a_failure_not_an_error(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        """
  - {name: a, test: "tests/test_rail.py::test_assert"}
  - {name: b, test: "tests/test_rail.py::test_ok"}
""",
    )
    _, _, rows = run(pytester, want=2)
    assert outcomes(rows) == {"a": "failed", "b": "passed"}


def test_on_fail_stop_stops_on_a_failure_and_names_on_fail(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        """
  - {name: a, test: "tests/test_rail.py::test_assert", on_fail: stop}
  - {name: b, test: "tests/test_rail.py::test_ok"}
""",
    )
    result, run_row, rows = run(pytester, want=2)
    assert outcomes(rows) == {"a": "failed", "b": None}
    assert run_row.message == "run stopped after `a` failed (on_fail: stop)"


def test_on_fail_does_not_decide_what_an_error_does(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        """
  - {name: a, test: "tests/test_rail.py::test_boom", on_fail: stop, on_error: continue}
  - {name: b, test: "tests/test_rail.py::test_ok"}
""",
    )
    _, _, rows = run(pytester, want=2)
    assert outcomes(rows) == {"a": "errored", "b": "passed"}


def test_on_error_does_not_decide_what_a_failure_does(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        """
  - {name: a, test: "tests/test_rail.py::test_bad", on_error: stop}
  - {name: b, test: "tests/test_rail.py::test_ok"}
""",
    )
    _, _, rows = run(pytester, want=2)
    assert outcomes(rows) == {"a": "failed", "b": "passed"}


def test_on_error_continue_carries_on(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        """
  - {name: a, test: "tests/test_rail.py::test_boom", on_error: continue}
  - {name: b, test: "tests/test_rail.py::test_ok"}
""",
    )
    _, _, rows = run(pytester, want=2)
    assert outcomes(rows) == {"a": "errored", "b": "passed"}


def test_the_sequence_default_applies_and_a_step_overrides_it(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        """
  - {name: a, test: "tests/test_rail.py::test_boom"}
  - {name: b, test: "tests/test_rail.py::test_boom", on_error: stop}
  - {name: c, test: "tests/test_rail.py::test_ok"}
""",
        top="\non_error: continue",
    )
    _, _, rows = run(pytester, want=3)
    assert outcomes(rows) == {"a": "errored", "b": "errored", "c": None}


def test_an_empty_reading_errors_the_step_and_follows_on_error(pytester: pytest.Pytester) -> None:
    steps = """
  - {name: a, test: "tests/test_rail.py::test_none"}
  - {name: b, test: "tests/test_rail.py::test_ok"}
"""
    write(pytester, steps)
    _, run_row, rows = run(pytester, want=2)
    assert outcomes(rows) == {"a": "errored", "b": None}
    assert run_row.message == "run stopped after `a` errored (on_error: stop)"


def test_an_empty_reading_with_continue_carries_on(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        """
  - {name: a, test: "tests/test_rail.py::test_none", on_error: continue}
  - {name: b, test: "tests/test_rail.py::test_ok"}
""",
    )
    _, _, rows = run(pytester, want=2)
    assert outcomes(rows) == {"a": "errored", "b": "passed"}


def test_the_retries_come_first(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        """
  - name: a
    test: tests/test_rail.py::test_flaky_boom
    retry: {max_retries: 1}
  - {name: b, test: "tests/test_rail.py::test_ok"}
""",
    )
    result, _, rows = run(pytester, want=2)
    assert outcomes(rows) == {"a": "passed", "b": "passed"}
    result.assert_outcomes(passed=2)


def test_stop_acts_after_the_last_retry(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        """
  - name: a
    test: tests/test_rail.py::test_boom
    retry: {max_retries: 2}
  - {name: b, test: "tests/test_rail.py::test_ok"}
""",
    )
    _, _, rows = run(pytester, want=2)
    assert outcomes(rows) == {"a": "errored", "b": None}
    assert power_log(pytester).count("a") == 3


def test_a_swept_step_stops_at_its_first_erroring_vector(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        """
  - name: a
    test: tests/test_rail.py::test_vec
    sweeps:
      - vin: [3, 5]
  - {name: b, test: "tests/test_rail.py::test_ok"}
""",
    )
    _, _, rows = run(pytester, want=2)
    assert outcomes(rows) == {"a": "errored", "b": None}


def test_a_cleanup_step_that_errors_never_stops_the_others(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""{DEFAULTS}
on_error: stop
steps:
  - {{name: a, test: "tests/test_rail.py::test_ok"}}
cleanup:
  - {{name: off1, test: "tests/test_rail.py::test_boom"}}
  - {{name: off2, test: "tests/test_rail.py::test_ok"}}
""",
        test_src=TESTS,
    )
    _, _, rows = run(pytester, want=3)
    assert outcomes(rows) == {"a": "passed", "off1": "errored", "off2": "passed"}


def test_the_profile_default_replaces_the_sequence_default_but_not_a_steps_own(
    pytester: pytest.Pytester,
) -> None:
    write(
        pytester,
        """
  - {name: a, test: "tests/test_rail.py::test_boom"}
  - {name: b, test: "tests/test_rail.py::test_ok"}
""",
    )
    write_default_profile(pytester, "sequence: buck\non_error: continue\n")
    _, _, rows = run(pytester, want=2)
    assert outcomes(rows) == {"a": "errored", "b": "passed"}


def test_a_profile_step_entry_sets_on_error_for_that_step(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        """
  - {name: a, test: "tests/test_rail.py::test_boom"}
  - {name: b, test: "tests/test_rail.py::test_boom"}
  - {name: c, test: "tests/test_rail.py::test_ok"}
""",
    )
    write_default_profile(
        pytester, "sequence: buck\non_error: continue\nsteps:\n  b: {on_error: stop}\n"
    )
    _, _, rows = run(pytester, want=3)
    assert outcomes(rows) == {"a": "errored", "b": "errored", "c": None}


def test_a_profile_cannot_make_a_cleanup_step_stop_on_an_error(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"{DEFAULTS}\nsteps:\n  - {{name: a, test: tests/test_rail.py::test_ok}}\n"
        "cleanup:\n  - {name: power_off, test: tests/test_rail.py::test_ok}\n",
        test_src=TESTS,
    )
    write_default_profile(pytester, "sequence: buck\nsteps:\n  power_off: {on_error: stop}\n")
    result = run_pytest(pytester, "--sequence", "buck")
    assert result.ret != 0
    result.stdout.fnmatch_lines(["*cannot say `on_error: stop`*"])


def test_plain_pytest_without_a_sequence_does_not_stop_on_an_error(
    pytester: pytest.Pytester,
) -> None:
    pytester.makeini("[pytest]\naddopts = -p no:testerkit -p testerkit.pytest_plugin\n")
    pytester.makepyfile(
        test_plain="def test_a():\n    raise RuntimeError('x')\n\ndef test_b():\n    pass\n"
    )
    result = run_pytest(pytester)
    result.assert_outcomes(passed=1, failed=1)


class TestACallStep:
    """A call step follows its result: FAILED uses ``on_fail``, ERRORED uses ``on_error``."""

    CALLEE_BOOM = "steps:\n  - {name: x, test: tests/test_rail.py::test_boom, on_error: continue}\n"
    CALLEE_BAD = "steps:\n  - {name: x, test: tests/test_rail.py::test_bad}\n"

    def _write(self, pytester: pytest.Pytester, call: str, callee: str, top: str = "") -> None:
        write(
            pytester,
            f"  - {{name: kid, sequence: child{call}}}\n"
            "  - {name: after, test: tests/test_rail.py::test_ok}\n",
            top=top,
        )
        (pytester.path / "sequences" / "child.yaml").write_text(DEFAULTS + callee)

    def test_an_errored_call_stops_the_caller_by_default(self, pytester: pytest.Pytester) -> None:
        self._write(pytester, "", self.CALLEE_BOOM)
        _, run_row, rows = run(pytester, want=3)
        assert by_path(rows)["kid/x"] == "errored"
        assert by_path(rows)["after"] is None
        assert run_row.message == "run stopped after `kid` errored (on_error: stop)"

    def test_on_error_continue_on_the_call_contains_the_error(
        self, pytester: pytest.Pytester
    ) -> None:
        self._write(pytester, ", on_error: continue", self.CALLEE_BOOM)
        _, _, rows = run(pytester, want=3)
        assert by_path(rows)["after"] == "passed"

    def test_a_failed_call_uses_on_fail_not_on_error(self, pytester: pytest.Pytester) -> None:
        self._write(pytester, ", on_error: stop", self.CALLEE_BAD)
        _, _, rows = run(pytester, want=3)
        assert by_path(rows)["after"] == "passed"

    def test_on_fail_stop_on_the_call_stops_after_a_failed_call(
        self, pytester: pytest.Pytester
    ) -> None:
        self._write(pytester, ", on_fail: stop", self.CALLEE_BAD)
        _, run_row, rows = run(pytester, want=3)
        assert by_path(rows)["after"] is None
        assert run_row.message == "run stopped after `kid` failed (on_fail: stop)"

    def test_the_callers_sequence_default_never_reaches_into_the_callee(
        self, pytester: pytest.Pytester
    ) -> None:
        callee = (
            "steps:\n"
            "  - {name: x, test: tests/test_rail.py::test_boom}\n"
            "  - {name: y, test: tests/test_rail.py::test_ok}\n"
        )
        self._write(pytester, ", on_error: continue", callee, top="\non_error: continue")
        _, _, rows = run(pytester, want=4)
        # The callee's own default (stop) ended the call at its first error ...
        assert by_path(rows)["kid/x"] == "errored"
        assert by_path(rows)["kid/y"] is None
        # ... and the caller, whose call step says continue, went on.
        assert by_path(rows)["after"] == "passed"


@pytest.mark.parametrize("test", ["test_xfail_mark", "test_xfail_missed_limit", "test_xfail_call"])
def test_an_expected_failure_does_not_stop_the_run(pytester: pytest.Pytester, test: str) -> None:
    write(
        pytester,
        f"""
  - {{name: a, test: "tests/test_rail.py::{test}", on_fail: stop}}
  - {{name: b, test: "tests/test_rail.py::test_ok"}}
""",
    )
    result, run_row, rows = run(pytester, want=2)
    assert outcomes(rows)["b"] == "passed"
    assert "on_error" not in (run_row.message or "") and "on_fail" not in (run_row.message or "")


def test_a_strict_xpass_is_a_failure(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        """
  - {name: a, test: "tests/test_rail.py::test_xpass_strict", on_fail: stop}
  - {name: b, test: "tests/test_rail.py::test_ok"}
""",
    )
    _, run_row, rows = run(pytester, want=2)
    # The run stops on it as a failure; its row keeps what the step recorded when it ended.
    assert outcomes(rows)["b"] is None
    assert run_row.message == "run stopped after `a` failed (on_fail: stop)"


def test_pytest_exit_keeps_its_own_reason(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        """
  - {name: a, test: "tests/test_rail.py::test_exit"}
  - {name: b, test: "tests/test_rail.py::test_ok"}
""",
    )
    _, run_row, rows = run(pytester, want=2)
    assert outcomes(rows)["b"] is None
    assert "the test left" in (run_row.message or "")
    assert "on_error" not in (run_row.message or "")


def test_a_setup_step_that_errors_skips_what_follows_whatever_on_error_says(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        f"""{DEFAULTS}
setup:
  - {{name: s, test: "tests/test_rail.py::test_boom", on_error: stop}}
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


class TestACallsCleanup:
    """A call is weighed once, after the called sequence's cleanup, by its final result."""

    def _write(self, pytester: pytest.Pytester, callee: str, call: str = "") -> None:
        write(
            pytester,
            f"  - {{name: kid, sequence: child{call}}}\n"
            "  - {name: after, test: tests/test_rail.py::test_ok}\n",
        )
        (pytester.path / "sequences" / "child.yaml").write_text(DEFAULTS + callee)

    def test_a_stop_inside_then_a_cleanup_error_stops_the_caller_on_error(
        self, pytester: pytest.Pytester
    ) -> None:
        callee = (
            "steps:\n  - {name: x, test: tests/test_rail.py::test_bad, on_fail: stop}\n"
            "cleanup:\n  - {name: power_off, test: tests/test_rail.py::test_boom}\n"
        )
        self._write(pytester, callee)
        _, run_row, rows = run(pytester, want=3)
        assert by_path(rows)["kid/power_off"] == "errored"
        assert by_path(rows)["after"] is None
        message = run_row.message or ""
        assert message.startswith("run stopped after `kid` errored (on_error: stop)")

    def test_a_stop_inside_and_a_clean_cleanup_leaves_the_caller_to_on_fail(
        self, pytester: pytest.Pytester
    ) -> None:
        callee = (
            "steps:\n  - {name: x, test: tests/test_rail.py::test_bad, on_fail: stop}\n"
            "cleanup:\n  - {name: power_off, test: tests/test_rail.py::test_ok}\n"
        )
        self._write(pytester, callee)
        _, _, rows = run(pytester, want=3)
        assert by_path(rows)["kid/power_off"] == "passed"
        assert by_path(rows)["after"] == "passed"


@pytest.mark.parametrize("test", ["test_xfail_mark", "test_xfail_call"])
@pytest.mark.parametrize(("keys", "stops"), [(", on_fail: stop", True), ("", False)])
def test_an_expected_failure_in_a_call_stops_the_caller_only_on_on_fail_stop(
    pytester: pytest.Pytester, test: str, keys: str, stops: bool
) -> None:
    """The call reacts to what its steps recorded, under ``on_fail`` as before ``on_error``."""
    write(
        pytester,
        f"  - {{name: kid, sequence: child{keys}}}\n"
        "  - {name: after, test: tests/test_rail.py::test_ok}\n",
    )
    (pytester.path / "sequences" / "child.yaml").write_text(
        DEFAULTS + f'steps:\n  - {{name: x, test: "tests/test_rail.py::{test}"}}\n'
    )
    _, run_row, rows = run(pytester, want=3)
    assert by_path(rows)["kid/x"] == "errored"
    assert by_path(rows)["after"] == (None if stops else "passed")
    if stops:
        assert run_row.message == "run stopped after `kid` errored (on_fail: stop)"
    else:
        assert "stopped" not in (run_row.message or "")


@pytest.mark.parametrize(
    "test", ["test_caught_miss", "test_xfail_caught_miss"], ids=["plain", "xfail"]
)
def test_a_missed_limit_the_test_caught_does_not_stop_the_run(
    pytester: pytest.Pytester, test: str
) -> None:
    write(
        pytester,
        f"""
  - {{name: a, test: "tests/test_rail.py::{test}", on_fail: stop}}
  - {{name: b, test: "tests/test_rail.py::test_ok"}}
""",
    )
    _, run_row, rows = run(pytester, want=2)
    assert outcomes(rows) == {"a": "failed", "b": "passed"}
    assert "stopped" not in (run_row.message or "")


@pytest.mark.parametrize(
    "test",
    ["test_miss_then_broken_teardown", "test_assert_then_broken_teardown", "test_miss_then_raise"],
)
@pytest.mark.parametrize(
    ("on_fail", "on_error", "stops"),
    [
        ("stop", "continue", True),
        ("continue", "stop", True),
        ("stop", "stop", True),
        ("continue", "continue", False),
    ],
)
def test_a_step_that_failed_and_errored_stops_if_either_key_says_stop(
    pytester: pytest.Pytester, test: str, on_fail: str, on_error: str, stops: bool
) -> None:
    write(
        pytester,
        f"""
  - {{name: a, test: "tests/test_rail.py::{test}", on_fail: {on_fail}, on_error: {on_error}}}
  - {{name: b, test: "tests/test_rail.py::test_ok"}}
""",
    )
    _, run_row, rows = run(pytester, want=2)
    assert by_path(rows)["a"] in {"failed", "errored"}  # whichever it recorded before
    assert by_path(rows)["b"] == (None if stops else "passed")
    assert ("stopped" in (run_row.message or "")) == stops


class TestACallThatFailedAndErrored:
    """A call is a step: it stops its caller if either key says ``stop`` for what it holds."""

    def _write(
        self, pytester: pytest.Pytester, child_steps: str, call_keys: str, *, nested: bool = False
    ) -> None:
        if nested:
            write(
                pytester,
                f"  - {{name: top, sequence: mid, {call_keys}}}\n"
                "  - {name: after, test: tests/test_rail.py::test_ok}\n",
            )
            (pytester.path / "sequences" / "mid.yaml").write_text(
                DEFAULTS
                + "steps:\n  - {name: inner, sequence: child,"
                + " on_fail: continue, on_error: continue}\n"
            )
        else:
            write(
                pytester,
                f"  - {{name: top, sequence: child, {call_keys}}}\n"
                "  - {name: after, test: tests/test_rail.py::test_ok}\n",
            )
        (pytester.path / "sequences" / "child.yaml").write_text(DEFAULTS + "steps:\n" + child_steps)

    FAIL_THEN_ERROR = (
        "  - {name: x, test: tests/test_rail.py::test_bad, on_fail: continue}\n"
        "  - {name: y, test: tests/test_rail.py::test_boom, on_error: continue}\n"
    )

    @pytest.mark.parametrize("nested", [False, True])
    @pytest.mark.parametrize(
        ("on_fail", "on_error", "stops"),
        [
            ("stop", "continue", True),
            ("continue", "stop", True),
            ("stop", "stop", True),
            ("continue", "continue", False),
        ],
    )
    def test_the_four_combinations(
        self, pytester: pytest.Pytester, on_fail: str, on_error: str, stops: bool, nested: bool
    ) -> None:
        self._write(
            pytester,
            self.FAIL_THEN_ERROR,
            f"on_fail: {on_fail}, on_error: {on_error}",
            nested=nested,
        )
        _, run_row, rows = run(pytester, want=4 if nested else 3)
        assert by_path(rows)["after"] == (None if stops else "passed")
        assert ("stopped" in (run_row.message or "")) == stops

    def test_an_expected_failure_does_not_count_under_on_error(
        self, pytester: pytest.Pytester
    ) -> None:
        child = (
            "  - {name: x, test: tests/test_rail.py::test_xfail_mark, on_error: continue}\n"
            "  - {name: y, test: tests/test_rail.py::test_bad, on_fail: continue}\n"
        )
        self._write(pytester, child, "on_fail: continue, on_error: stop")
        _, _, rows = run(pytester, want=3)
        # Nothing here errored, so ``on_error: stop`` has nothing to stop for.
        assert by_path(rows)["after"] == "passed"

    def test_a_failure_a_retry_cured_is_not_one(self, pytester: pytest.Pytester) -> None:
        child = (
            "  - name: x\n    test: tests/test_rail.py::test_flaky_boom\n"
            "    retry: {max_retries: 1}\n"
            "  - {name: y, test: tests/test_rail.py::test_boom, on_error: continue}\n"
        )
        self._write(pytester, child, "on_fail: stop, on_error: continue")
        _, _, rows = run(pytester, want=3)
        assert by_path(rows)["after"] == "passed"


def test_a_step_that_errors_in_a_call_in_setup_ends_the_call_by_its_own_on_error(
    pytester: pytest.Pytester,
) -> None:
    """Only the innermost level decides whether a step is a setup step."""
    write_project(
        pytester,
        f"""{DEFAULTS}
setup:
  - {{name: kid, sequence: child}}
steps:
  - {{name: a, test: "tests/test_rail.py::test_ok"}}
""",
        test_src=TESTS,
    )
    (pytester.path / "sequences" / "child.yaml").write_text(
        DEFAULTS
        + "steps:\n"
        + '  - {name: x, test: "tests/test_rail.py::test_boom"}\n'
        + '  - {name: y, test: "tests/test_rail.py::test_ok"}\n'
    )
    (pytester.path / "conftest.py").write_text(CONFTEST)
    _, _, rows = run(pytester, want=3)
    assert by_path(rows)["kid/x"] == "errored"
    assert by_path(rows)["kid/y"] is None  # the call ended by x's on_error: stop
    assert by_path(rows)["a"] == "skipped"  # the caller's main steps are skipped


@pytest.mark.parametrize(
    "test", ["test_xfail_mark", "test_xfail_fixture_raises", "test_xfail_teardown_raises"]
)
def test_an_expected_failure_in_setup_skips_nothing(pytester: pytest.Pytester, test: str) -> None:
    write_project(
        pytester,
        f"""{DEFAULTS}
setup:
  - {{name: s, test: "tests/test_rail.py::{test}"}}
steps:
  - {{name: a, test: "tests/test_rail.py::test_ok"}}
""",
        test_src=TESTS,
    )
    (pytester.path / "conftest.py").write_text(CONFTEST)
    _, run_row, rows = run(pytester, want=2)
    assert by_path(rows)["a"] == "passed"
    assert "stopped" not in (run_row.message or "")


@pytest.mark.parametrize("test", ["test_xfail_fixture_raises", "test_xfail_teardown_raises"])
def test_an_expected_failure_in_a_fixture_does_not_stop_the_run(
    pytester: pytest.Pytester, test: str
) -> None:
    write(
        pytester,
        f"""
  - {{name: a, test: "tests/test_rail.py::{test}", on_fail: stop, on_error: stop}}
  - {{name: b, test: "tests/test_rail.py::test_ok"}}
""",
    )
    _, run_row, rows = run(pytester, want=2)
    assert by_path(rows)["b"] == "passed"
    assert "stopped" not in (run_row.message or "")


@pytest.mark.parametrize("test", ["test_xfail_other_error", "test_xfail_strict_passes"])
def test_an_xfail_that_pytest_counts_as_a_failure_still_stops(
    pytester: pytest.Pytester, test: str
) -> None:
    """``raises=`` that does not match, and a strict xpass, are failures to pytest and to us."""
    write(
        pytester,
        f"""
  - {{name: a, test: "tests/test_rail.py::{test}", on_fail: stop, on_error: stop}}
  - {{name: b, test: "tests/test_rail.py::test_ok"}}
""",
    )
    _, _, rows = run(pytester, want=2)
    assert by_path(rows)["b"] is None
