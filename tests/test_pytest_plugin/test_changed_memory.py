"""``context.changed`` does not count a value whose setup broke (docs issue 35)."""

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
        sets = {"plain": [], "retried": [], "loop": []}

        def reach(context, temp, name):
            if context.changed("temp"):
                sets[name].append(temp)
                if temp == 85 and sets[name].count(85) == 1:
                    raise OSError("the chamber does not answer")
                chamber[name] = temp
            assert chamber[name] == temp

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
        """
    )
    result = run_pytest(pytester, "-v")
    # Failed: 25/load=1 and 85/load=1 (missed limit, broken setup) of the plain test.
    result.assert_outcomes(passed=4 + 4 + 1 + 1, failed=2)
