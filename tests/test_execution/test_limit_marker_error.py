"""A mistake in a limits marker is a short configuration error that names the test."""

from __future__ import annotations

import pytest

from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_limit_states import _project

pytest_plugins = ["pytester"]


def test_it_names_the_test_and_the_measurement(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        """
        import pytest

        def test_good(verify):
            verify("x", 1.0, limit={"high": 2})

        @pytest.mark.testerkit_limits(out={"comparator": "LE", "bands": [{"high": 5}]})
        def test_band(verify):
            verify("out", 1.0)
        """,
    )
    result = run_pytest(pytester, "--mock-instruments")
    output = result.stdout.str() + result.stderr.str()
    assert "INTERNALERROR" not in output
    assert "Traceback" not in output
    assert "test_band" in output and "limits.out" in output
    assert "put `comparator: LE` into each band" in output
