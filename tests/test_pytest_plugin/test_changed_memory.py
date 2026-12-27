"""``context.changed`` does not count a value whose setup broke or was skipped (Y228, Y303)."""

from __future__ import annotations

import pytest

from tests.test_execution.inner_run import run_pytest

pytest_plugins = ["pytester"]


def test_a_broken_vector_forgets_the_value_it_changed(pytester: pytest.Pytester) -> None:
    pytester.makeini(
        "[pytest]\naddopts = -p no:testerkit -p testerkit.pytest_plugin\n"
        "asyncio_default_fixture_loop_scope = function\n"
    )
    pytester.makepyfile(
        """
        import pytest

        chamber = {}
        sets = {"plain": [], "retried": [], "loop": [], "empty": [], "loop_empty": []}
        LIMIT = {"low": 0, "high": 2, "unit": "V"}

        def reach(context, temp, name):
            if context.changed("temp"):
                sets[name].append(temp)
                if temp == 85 and sets[name].count(85) == 1:
                    raise OSError("the chamber does not answer")
                chamber[name] = temp
            assert chamber[name] == temp

        def unread(context, temp, name, verify):
            if context.changed("temp"):
                sets[name].append(temp)
                if temp == 85 and sets[name].count(85) == 1:
                    verify("ready", None, limit=LIMIT)  # an empty reading: the chamber is not set
                    return
                chamber[name] = temp
            assert chamber[name] == temp

        @pytest.mark.testerkit_retry(max_retries=1)
        @pytest.mark.testerkit_sweeps([{"temp": [25, 85]}])
        def test_empty(context, temp, verify):
            unread(context, temp, "empty", verify)

        # The empty reading ends the loop; the rerun sets the chamber again.
        @pytest.mark.testerkit_retry(max_retries=1)
        @pytest.mark.testerkit_sweeps([{"temp": [85]}, {"load": [1, 2]}])
        def test_loop_empty(context, vectors, verify):
            for vector in vectors:
                unread(context, vector["temp"], "loop_empty", verify)

        @pytest.mark.testerkit_sweeps([{"temp": [25, 85]}, {"load": [1, 2, 3]}])
        def test_plain(context, temp, load, verify):
            reach(context, temp, "plain")
            # A missed limit forgets nothing: 25 is set once.
            verify("v", 9 if load == 1 else 1, limit={"low": 0, "high": 2, "unit": "V"})

        @pytest.mark.testerkit_retry(max_retries=1)
        @pytest.mark.testerkit_sweeps([{"temp": [25, 85]}, {"load": [1, 2]}])
        def test_retried(context, temp, load):
            reach(context, temp, "retried")

        @pytest.mark.testerkit_retry(max_retries=1)
        @pytest.mark.testerkit_sweeps([{"temp": [25, 85]}, {"load": [1, 2]}])
        def test_loop(context, vectors):
            for vector in vectors:
                reach(context, vector["temp"], "loop")

        def test_what_was_set():
            assert sets["plain"] == [25, 85, 85]
            assert sets["retried"] == [25, 85, 85]
            # The loop's rerun starts again at 25.
            assert sets["loop"] == [25, 85, 25, 85]
            assert sets["empty"] == [25, 85, 85]
            assert sets["loop_empty"] == [85, 85]
        """
    )
    result = run_pytest(pytester, "-v")
    # Failed: 25/load=1 and 85/load=1 (missed limit, broken setup) of the plain test.
    result.assert_outcomes(passed=4 + 4 + 1 + 1 + 3, failed=2)


def test_a_skipped_vector_forgets_the_value_it_changed(pytester: pytest.Pytester) -> None:
    pytester.makeini(
        "[pytest]\naddopts = -p no:testerkit -p testerkit.pytest_plugin\n"
        "asyncio_default_fixture_loop_scope = function\n"
    )
    pytester.makepyfile(
        """
        import pytest

        sets = {"changed": [], "unchanged": [], "unasked": [], "harness": []}

        def reach(context, name, temp, load, skip_at):
            changed = context.changed("temp")
            if (temp, load) == skip_at:
                pytest.skip("chamber not ready")
            if changed:
                sets[name].append((temp, load))

        @pytest.mark.testerkit_sweeps([{"temp": [25, 85]}, {"load": [1, 2, 3]}])
        def test_skip_at_a_change(context, temp, load):
            reach(context, "changed", temp, load, (85, 1))

        @pytest.mark.testerkit_sweeps([{"temp": [25, 85]}, {"load": [1, 2, 3]}])
        def test_skip_without_a_change(context, temp, load):
            reach(context, "unchanged", temp, load, (85, 2))

        @pytest.mark.testerkit_sweeps([{"temp": [25, 85]}, {"load": [1, 2]}])
        def test_skip_before_asking(context, temp, load):
            if (temp, load) == (85, 1):
                pytest.skip("no chamber yet")
            if context.changed("temp"):
                sets["unasked"].append((temp, load))

        def test_harness_vector():
            from testerkit.execution.harness import TestHarness
            from testerkit.execution.vectors import Vector

            harness = TestHarness(step_name="s")
            for index, (temp, skips) in enumerate([(25, False), (85, True), (85, False)]):
                try:
                    with harness.run_vector(Vector(_index=index, temp=temp)):
                        changed = harness.context.changed("temp")
                        if skips:
                            pytest.skip("chamber not ready")
                        if changed:
                            sets["harness"].append((temp, index))
                except pytest.skip.Exception:
                    pass

        def test_what_was_set():
            assert sets["changed"] == [(25, 1), (85, 2)]
            assert sets["unchanged"] == [(25, 1), (85, 1)]
            assert sets["unasked"] == [(25, 1), (85, 2)]
            assert sets["harness"] == [(25, 0), (85, 2)]
        """
    )
    result = run_pytest(pytester, "-v")
    result.assert_outcomes(passed=5 + 5 + 3 + 1 + 1, skipped=3)
