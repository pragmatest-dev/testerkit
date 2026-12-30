"""``context.get_limit(name)`` in a pytest test returns the limit ``verify`` resolves (L1-11)."""

from __future__ import annotations

import textwrap

import pytest

pytest_plugins = ["pytester"]

_INI = textwrap.dedent(
    """
    [pytest]
    addopts = -p no:testerkit -p testerkit.pytest_plugin
    asyncio_default_fixture_loop_scope = function
    """
)

_TEST = textwrap.dedent(
    """
    import pytest

    @pytest.mark.testerkit_limits(vout={"low": 1.0, "high": 2.0, "unit": "V"})
    def test_marker_limit(context, verify):
        limit = context.get_limit("vout")
        assert limit is not None
        assert (limit.low, limit.high) == (EXPECTED_LOW, EXPECTED_HIGH)
        verify("vout", 1.5)

    def test_unknown_name(context):
        assert context.get_limit("nothing_here") is None
    """
)


def _run(pytester: pytest.Pytester, low: float, high: float, *args: str) -> pytest.RunResult:
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_get_limit=_TEST.replace("EXPECTED_LOW", str(low)).replace("EXPECTED_HIGH", str(high))
    )
    return pytester.runpytest(*args, "--uut-serial-number=GL-" + pytester.path.name)


def test_marker_limit_is_returned(pytester: pytest.Pytester) -> None:
    result = _run(pytester, 1.0, 2.0)
    result.assert_outcomes(passed=2)


def test_profile_limit_is_returned(pytester: pytest.Pytester) -> None:
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "profiles").mkdir()
    (pytester.path / "profiles" / "p.yaml").write_text(
        "steps:\n  test_marker_limit:\n    limits:\n      vout: {low: 1.2, high: 1.8, unit: V}\n"
    )
    result = _run(pytester, 1.2, 1.8, "--test-profile=p")
    result.assert_outcomes(passed=2)
