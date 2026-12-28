"""The results client and the harness refuse the limits that ``verify`` refuses (#85)."""

import pytest

from testerkit.client import RunBuilder
from testerkit.config_errors import ConfigError
from testerkit.data.models import Outcome
from testerkit.execution.harness import TestHarness
from testerkit.models.enums import Comparator
from testerkit.models.test_config import Limit

REFUSED = {
    "nominal alone": {"nominal": 3.3},
    "EQ without nominal": {"comparator": "EQ"},
    "NE without nominal": {"comparator": "NE"},
    "EQ with low": {"comparator": "EQ", "nominal": 5.0, "low": 1.0},
    "NE with high": {"comparator": "NE", "nominal": 5.0, "high": 9.0},
    "LE with low": {"comparator": "LE", "low": 1.0, "high": 9.0},
    "GE with high": {"comparator": "GE", "low": 1.0, "high": 9.0},
    "LE with nominal only": {"comparator": "LE", "nominal": 3.3},
    "GE with nothing": {"comparator": "GE"},
    "GELT with nothing": {"comparator": "GELT"},
    "NE with a NaN nominal": {"comparator": "NE", "nominal": float("nan")},
    "EQ with a NaN nominal": {"comparator": "EQ", "nominal": float("nan")},
}
ACCEPTED = {
    "both ends": ({"low": 4.0, "high": 6.0}, Outcome.PASSED),
    "low": ({"low": 6.0}, Outcome.FAILED),
    "high": ({"high": 6.0}, Outcome.PASSED),
    "LE": ({"comparator": "LE", "high": 6.0}, Outcome.PASSED),
    "GE": ({"comparator": "GE", "low": 4.0}, Outcome.PASSED),
    "EQ": ({"comparator": "EQ", "nominal": 5.0}, Outcome.PASSED),
    "NE": ({"comparator": "NE", "nominal": 5.0}, Outcome.FAILED),
    "no limit": ({}, Outcome.DONE),
}
PATHS = ["step", "vector", "harness"]


def _measure(path, limit, value=5.0):
    """Measure `v_3v3` on one path; the reading, its owner's outcomes and the error raised."""
    refused = None
    if path == "harness":
        harness = TestHarness(config={"vectors": [{"_limits": {"v_3v3": limit}} if limit else {}]})
        with harness.run_vector(harness.vectors[0]) as record:
            try:
                harness.measure("v_3v3", value)
            except ConfigError as exc:
                refused = exc
        (reading,) = record.measurements
        return reading, record.outcome, refused

    run = RunBuilder(None, "SN1", "bench")  # type: ignore[arg-type]  # never saved
    try:
        with run.step("rails") as step:
            if path == "vector":
                with step.vector(vin=5) as vector:
                    vector.measure("v_3v3", value, **limit)
            else:
                step.measure("v_3v3", value, **limit)
    except ConfigError as exc:
        refused = exc
    (saved,) = run._test_run.steps
    (reading,) = saved.vectors[0].measurements if path == "vector" else saved.measurements
    assert run._test_run.outcome == saved.outcome
    return reading, saved.outcome, refused


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("limit", REFUSED.values(), ids=REFUSED)
def test_a_limit_that_cannot_judge_errors_the_reading_and_raises(path, limit):
    reading, outcome, refused = _measure(path, limit)
    assert refused is not None and "v_3v3" in str(refused)
    assert (reading.value, reading.outcome, outcome) == (5.0, Outcome.ERRORED, Outcome.ERRORED)
    assert (reading.limit_low, reading.limit_high, reading.limit_nominal) == (None, None, None)


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("limit, expected", ACCEPTED.values(), ids=ACCEPTED)
def test_a_limit_that_can_judge_is_accepted(path, limit, expected):
    reading, _, refused = _measure(path, limit)
    assert refused is None
    assert reading.outcome == expected


@pytest.mark.parametrize("path", ["step", "vector"])
def test_the_default_comparator_alone_is_no_limit(path):
    reading, _, refused = _measure(path, {"comparator": "GELE"})
    assert (refused, reading.outcome) == (None, Outcome.DONE)


@pytest.mark.parametrize("how", ["limits", "call", "vector"])
@pytest.mark.parametrize(
    "limit",
    [
        Limit(nominal=3.3),
        Limit(comparator=Comparator.EQ),
        Limit(comparator=Comparator.EQ, nominal=5.0, low=1.0),
    ],
    ids=repr,
)
def test_the_harness_refuses_a_limit_object_however_it_is_given(how, limit):
    vector = {"_limits": {"v_3v3": limit}} if how == "vector" else {}
    harness = TestHarness(
        config={"vectors": [vector]},
        limits={"v_3v3": limit} if how == "limits" else None,
    )
    with harness.run_vector(harness.vectors[0]) as record:
        with pytest.raises(ConfigError, match=r"the limit of measure\('v_3v3', \.\.\.\)"):
            harness.measure("v_3v3", 5.0, limit=limit if how == "call" else None)
    assert [m.outcome for m in record.measurements] == [Outcome.ERRORED]


@pytest.mark.parametrize("limit, expected", [({"low": 6.0}, Outcome.FAILED), ({}, Outcome.DONE)])
def test_a_plain_dictionary_in_the_harness_limits_judges(limit, expected):
    harness = TestHarness(limits={"v_3v3": limit} if limit else {})
    with harness.run_vector(harness.vectors[0]):
        assert harness.measure("v_3v3", 5.0).outcome == expected


@pytest.mark.parametrize("how", ["limits", "call", "vector", "vector dictionary"])
def test_the_harness_keeps_the_unit_of_a_refused_limit(how):
    limit = Limit(nominal=3.3, unit="V")
    entry = {"nominal": 3.3, "unit": "V"} if how == "vector dictionary" else limit
    vector = {"_limits": {"v_3v3": entry}} if how.startswith("vector") else {}
    harness = TestHarness(
        config={"vectors": [vector]},
        limits={"v_3v3": limit} if how == "limits" else None,
    )
    with harness.run_vector(harness.vectors[0]) as record:
        with pytest.raises(ConfigError):
            harness.measure("v_3v3", 5.0, limit=limit if how == "call" else None)
    assert [m.unit for m in record.measurements] == ["V"]
