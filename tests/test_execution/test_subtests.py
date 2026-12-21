"""pytest catches what a subtest raises and fails the test by counting, so the body ends as if
it passed; the step, the vector that was running and the run must still say what pytest says."""

from __future__ import annotations

import pytest

from tests.test_execution.inner_run import run_inner

pytest_plugins = ["pytester"]
pytestmark = pytest.mark.skipif(
    not hasattr(pytest, "Subtests"), reason="the subtests fixture is part of pytest 9.0 and later"
)


def test_failed_subtests_are_recorded(pytester: pytest.Pytester) -> None:
    _, recorded = run_inner(
        pytester,
        """
        import pytest

        def test_pass_and_skip(subtests):
            for i in range(2):
                with subtests.test(i=i):
                    if i == 1:
                        pytest.skip("not here")
                    assert i == 0

        def test_assert(subtests):
            for i in range(3):
                with subtests.test(i=i):
                    assert i != 1
            assert i == 2

        @pytest.mark.testerkit_sweeps([{"vin": [3, 5, 7]}])
        def test_loop(vectors, subtests):
            for v in vectors:
                with subtests.test(vin=v["vin"]):
                    assert v["vin"] != 5

        def test_error(subtests):
            with subtests.test():
                {}["gone"]
        """,
    )
    assert recorded.steps == [
        ("test_pass_and_skip", "passed"),
        ("test_assert", "failed"),
        ("test_loop", "failed"),
        ("test_error", "errored"),
    ]
    first, second, third = recorded.vectors["test_loop"]
    assert second == "failed" and "failed" not in (first, third)
    assert recorded.run_outcome == "errored"


def test_an_operator_stop_inside_a_subtest_ends_the_run(pytester: pytest.Pytester) -> None:
    result, recorded = run_inner(
        pytester,
        """
        from testerkit.prompts.core import PromptCancelledError

        def test_stop(subtests):
            for i in range(2):
                with subtests.test(i=i):
                    print("BLOCK", i)
                    raise PromptCancelledError("the operator stopped the run")

        def test_after():
            print("AFTER")
        """,
    )
    out = result.stdout.str()
    assert "BLOCK 0" in out and "BLOCK 1" not in out and "AFTER" not in out
    assert recorded.steps == [("test_stop", "terminated")]
    assert recorded.run_outcome == "terminated"
