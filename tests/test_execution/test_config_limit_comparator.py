"""A comparator written in a config limit (marker, sequence, profile) is applied.

Config limits used to be judged as ``GELE`` whatever ``comparator:`` said.
Each case runs a one-test project and checks pass/fail at the bound.
"""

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

# (limit as a YAML flow mapping, measured value, expected to pass)
_CASES = [
    ("{high: 50, comparator: LT}", 50, False),
    ("{high: 50, comparator: LT}", 49, True),
    ("{high: 50, comparator: LE}", 50, True),
    ("{high: 50, comparator: LE}", 51, False),
    ("{low: 5, comparator: GT}", 5, False),
    ("{low: 5, comparator: GT}", 6, True),
    ("{low: 5, comparator: GE}", 5, True),
    ("{low: 5, comparator: GE}", 4, False),
    ("{nominal: 5, comparator: EQ}", 5, True),
    ("{nominal: 5, comparator: EQ}", 6, False),
    ("{nominal: 5, comparator: NE}", 5, False),
    ("{nominal: 5, comparator: NE}", 6, True),
    ("{low: 3, high: 4}", 3, True),
    ("{low: 3, high: 4}", 4, True),
    ("{low: 3, high: 4}", 5, False),
]
_IDS = [f"{limit}-{value}" for limit, value, _ in _CASES]


def _outcomes(passed: bool) -> dict[str, int]:
    return {"passed": 1} if passed else {"failed": 1}


@pytest.mark.parametrize(("limit", "value", "passed"), _CASES, ids=_IDS)
def test_marker_limit_keeps_comparator(
    pytester: pytest.Pytester, limit: str, value: float, passed: bool
) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            f"""
            import pytest, yaml

            @pytest.mark.testerkit_limits(m=yaml.safe_load({limit!r}))
            def test_m(verify):
                verify("m", {value})
            """
        )
    )
    result = pytester.runpytest("-p", "no:cacheprovider")
    result.assert_outcomes(**_outcomes(passed))


@pytest.mark.parametrize(("limit", "value", "passed"), _CASES, ids=_IDS)
def test_profile_limit_keeps_comparator(
    pytester: pytest.Pytester, limit: str, value: float, passed: bool
) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_seq=f"def test_m(verify):\n    verify('m', {value})\n")
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "profiles").mkdir()
    (pytester.path / "profiles" / "p.yaml").write_text(
        f"steps:\n  test_m:\n    limits:\n      m: {limit}\n"
    )
    result = pytester.runpytest("--test-profile=p")
    result.assert_outcomes(**_outcomes(passed))
