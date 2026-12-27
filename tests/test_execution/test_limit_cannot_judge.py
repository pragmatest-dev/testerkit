"""A limit that cannot judge anything is an error before it is used (Y230)."""

from __future__ import annotations

from typing import Any

import pytest

from testerkit.execution.sidecar import resolve_limit_config
from testerkit.models.sequence import SequenceConfig
from testerkit.models.test_config import MeasurementLimitConfig
from testerkit.pytest_plugin.step_code import marker_limit
from tests.test_execution.test_limit_states import _project, _run

pytest_plugins = ["pytester"]

_UNJUDGEABLE: list[tuple[dict[str, Any], str]] = [
    ({"nominal": 3.3}, "comparator: EQ"),
    ({}, "nothing to judge by"),
    ({"unit": "V"}, "nothing to judge by"),
    ({"high": 5, "comparator": "EQ"}, "needs a `nominal`"),
    ({"high": 5, "comparator": "NE"}, "needs a `nominal`"),
    ({"characteristic": "rail", "nominal": 3.3}, "comparator: EQ"),
    ({"comparator": "EQ", "bands": [{"when": {"t": 85}, "high": 3}]}, "needs a `nominal`"),
]


@pytest.mark.parametrize(("entry", "says"), _UNJUDGEABLE)
def test_a_marker_refuses_it_and_names_the_measurement(entry: dict, says: str) -> None:
    with pytest.raises(ValueError, match=says) as error:
        marker_limit(entry, "test_a", "rail")
    assert "test_a: limits.rail" in str(error.value)


@pytest.mark.parametrize(("entry", "says"), _UNJUDGEABLE)
def test_a_file_refuses_it(entry: dict, says: str) -> None:
    step = {"name": "a", "test": "tests/test_a.py::test_a", "limits": {"rail": entry}}
    for sequence in (
        {"steps": [step]},
        {"steps": [{**step, "limits": {}}], "limits": {"rail": entry}},
    ):
        with pytest.raises(ValueError, match=says) as error:
            SequenceConfig.model_validate({"id": "s", **sequence})
        assert "rail" in str(error.value)


@pytest.mark.parametrize(
    "entry",
    [
        {"nominal": "ok"},
        {"nominal": 3, "comparator": "EQ"},
        {"nominal": 3.3, "tolerance_pct": 1},
        {"high": 5},
        {"low": 1},
        {"characteristic": "rail"},
        {"characteristic": "rail", "comparator": "EQ"},
        {"comparator": "EQ", "bands": [{"when": {"t": 85}, "nominal": 3}]},
        {"nominal": 3.3, "tolerance_pct": 1, "bands": [{"when": {"t": 85}, "nominal": 5}]},
    ],
)
def test_what_can_judge_loads(entry: dict) -> None:
    cfg = MeasurementLimitConfig.model_validate(entry)
    resolve_limit_config(cfg, spec_ctx=None, params={"t": 85})


@pytest.mark.parametrize(
    "limit",
    [
        '{"nominal": 3.3}',
        "{}",
        '{"high": 5, "comparator": "EQ"}',
        '{"characteristic": "rail", "unit": "V"}',
        "Limit(nominal=3.3)",
    ],
)
def test_verify_refuses_it(pytester: pytest.Pytester, limit: str) -> None:
    test = (
        f"from testerkit import Limit\ndef test_a(verify):\n    verify('rail', 5, limit={limit})\n"
    )
    _project(pytester, test)
    result, _, _ = _run(pytester)
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(["*verify('rail', ...)*"])


def test_a_function_that_returns_it_is_refused(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        limit_functions="from testerkit import Limit\ndef f(context):\n    return Limit()\n"
    )
    pytester.syspathinsert()
    test = (
        "import pytest\n"
        "@pytest.mark.testerkit_limits(rail={'callable': 'limit_functions.f'})\n"
        "def test_a(verify):\n"
        "    verify('rail', 5)\n"
    )
    _project(pytester, test)
    result, _, _ = _run(pytester)
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(["*limit_functions.f*nothing to compare*"])
