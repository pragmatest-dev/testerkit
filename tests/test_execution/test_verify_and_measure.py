"""``verify`` judges and ``measure`` only records, in the results client and ``TestHarness``
(#446), and what a function of ``TestHarness`` returns is named, never placed by order (#434)."""

from __future__ import annotations

import warnings
from collections import namedtuple
from typing import Any
from uuid import uuid4

import numpy as np
import pytest

from testerkit.client import RunBuilder
from testerkit.data.backends.parquet import load_ref
from testerkit.data.channels.store import ChannelStore
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.models import Outcome
from testerkit.execution.harness import TestHarness
from testerkit.models.test_config import Limit

V: Any = {"low": 3.2, "high": 3.4, "unit": "V"}
IIN: Any = {"low": 0.1, "high": 0.2, "unit": "A"}


@pytest.fixture
def store():
    store = ChannelStore(resolve_data_dir(), uuid4(), serve=True)
    store.open()
    yield store
    store.close()


def _returns(value: Any, limits: dict, **kwargs: Any):
    harness = TestHarness(limits=limits, step_name="rail", **kwargs)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        step = harness.run_all(lambda vector: value, step_name="rail")
    (vector,) = step.vectors
    said = [str(w.message) for w in caught if "nothing was checked" in str(w.message)]
    saved = {m.name: (m.value, m.outcome) for m in vector.measurements}
    return saved, vector.outputs, said


@pytest.mark.parametrize("limits", [{"v_rail": V, "i_in": IIN}, {"i_in": IIN, "v_rail": V}])
@pytest.mark.parametrize(
    "returned",
    [
        {"i_in": 0.15, "v_rail": 3.31},
        namedtuple("Reading", "i_in v_rail")(0.15, 3.31),
    ],
)
def test_names_decide_whatever_the_order_of_the_limits(limits, returned):
    saved, outputs, said = _returns(returned, limits)
    assert saved == {"v_rail": (3.31, Outcome.PASSED), "i_in": (0.15, Outcome.PASSED)}
    assert (outputs, said) == ({}, [])


def test_a_pair_and_one_number_are_judged_measurements():
    assert _returns(("i_in", 0.5), {"i_in": IIN})[0] == {"i_in": (0.5, Outcome.FAILED)}
    assert _returns(3.31, {"v_rail": V})[0] == {"v_rail": (3.31, Outcome.PASSED)}


@pytest.mark.parametrize("returned", [[0.15, 3.31], (0.15, 3.31), np.array([0.15, 3.31])])
def test_values_without_names_are_one_output_and_the_limits_are_listed(store, returned):
    saved, outputs, said = _returns(returned, {"v_rail": V, "i_in": IIN}, channel_store=store)
    assert saved == {}
    assert list(outputs) == ["rail"] and outputs["rail"].startswith("channel://rail")
    (warning,) = said
    assert 'return them by name: {"v_rail": ..., "i_in": ...}' in warning


def test_an_array_of_many_values_is_one_output_and_without_limits_nothing_is_said(store):
    saved, outputs, said = _returns(np.arange(10_000.0), {}, channel_store=store)
    assert (saved, said) == ({}, [])
    assert list(outputs) == ["rail"]


def test_another_number_of_values_is_not_given_the_limits_names(store):
    (warning,) = _returns([1.0, 2.0, 3.0], {"v_rail": V}, channel_store=store)[2]
    assert 'return a name with each value: {"name": value}' in warning
    assert "v_rail" not in warning


def test_harness_measure_saves_the_limit_of_the_config_without_judging():
    harness = TestHarness(limits={"v_rail": V})
    with harness.run_vector(harness.vectors[0]) as vector:
        recorded = harness.measure("v_rail", 9.0)
    assert (recorded.outcome, recorded.limit_low, recorded.limit_high) == (Outcome.DONE, 3.2, 3.4)
    assert vector.outcome == Outcome.DONE
    assert harness.verify("v_rail", 9.0).outcome == Outcome.FAILED


def test_harness_measure_with_a_limit_names_verify():
    with pytest.raises(TypeError, match=r"harness\.verify\('v', \.\.\.\)"):
        TestHarness().measure("v", 1.0, limit=Limit(high=2))


@pytest.mark.parametrize("keyword", ["low", "high", "nominal", "comparator", "limit"])
def test_the_client_measure_takes_no_limit(keyword):
    run = RunBuilder(None, "SN1", "bench")  # type: ignore[arg-type]  # never saved
    limit: dict[str, Any] = {keyword: 1}
    with run.step("rails") as step:
        with pytest.raises(TypeError, match=r"step\.verify\('v', \.\.\.\)"):
            step.measure("v", 1.0, **limit)
        with step.vector(vin=5) as vector:
            with pytest.raises(TypeError, match=r"vector\.verify\('v', \.\.\.\)"):
                vector.measure("v", 1.0, **limit)
            assert vector.measure("w", 9.0, unit="V").outcome == Outcome.DONE
        assert step.measure("x", 9.0, low=None).outcome == Outcome.DONE
        with pytest.raises(TypeError, match="unexpected keyword argument 'lo'"):
            step.measure("y", 1.0, lo=1)
    (saved,) = run._test_run.steps
    assert [m.name for m in saved.measurements] == ["x"]
    assert saved.outcome == Outcome.DONE


@pytest.mark.parametrize(
    "limits", [{"v_rail": V, "i_in": IIN}, {}], ids=["two_limits", "vector_limit"]
)
def test_one_number_that_no_limit_is_named_for_lists_the_limits(limits):
    config = {} if limits else {"vectors": [{"_limits": {"v_rail": V}}]}
    saved, outputs, said = _returns(9.0, limits, config=config)
    assert (saved, outputs) == ({"rail": (9.0, Outcome.DONE)}, {})
    (warning,) = said
    assert "returned a number without a name, so nothing was checked" in warning
    assert "saved as the measurement 'rail'" in warning
    assert ('"v_rail": ...' if len(limits) != 2 else "return a name with each value") in warning


@pytest.mark.parametrize("returned", [[[1, 2], [3, 4]], [[1, 2], [3]], np.ones((2, 2))])
def test_a_list_of_lists_is_one_output_and_the_step_ends_done(store, returned):
    harness = TestHarness(step_name="rail", channel_store=store, session_id=store.session_id)
    step = harness.run_all(lambda vector: returned, step_name="rail")
    (vector,) = step.vectors
    assert (vector.outcome, step.outcome, vector.message) == (Outcome.DONE, Outcome.DONE, None)
    saved = load_ref(vector.outputs["rail"], channel_store=store)["value"].to_pylist()
    assert saved == [np.asarray(row).tolist() for row in returned] or [list(saved[0])] == [
        [list(row) for row in returned]
    ]


def test_values_that_cannot_be_saved_say_so(store):
    harness = TestHarness(step_name="rail", channel_store=store, session_id=store.session_id)
    step = harness.run_all(lambda vector: [("v", 3.3), ("i", 0.15)], step_name="rail")
    (vector,) = step.vectors
    assert vector.outcome == Outcome.ERRORED
    assert "cannot store" in (vector.message or "") and "float()" not in (vector.message or "")
    assert 'return a dict: {"v": ..., "i": ...}' in (vector.message or "")


def test_an_empty_list_needs_no_session():
    (vector,) = TestHarness().run_all(lambda vector: [], step_name="rail").vectors
    assert (vector.outcome, vector.outputs) == (Outcome.DONE, {"rail": []})


@pytest.mark.parametrize("bad", ["text", [1, 2]])
def test_a_value_that_is_no_number_does_not_lose_the_ones_after_it(bad):
    harness = TestHarness()
    step = harness.run_all(lambda vector: {"a": bad, "b": 1.0}, step_name="rail")
    (vector,) = step.vectors
    assert [m.name for m in vector.measurements] == ["b"]
    assert vector.outcome == Outcome.ERRORED
    assert f"verify('a', ...) needs a number, not {bad!r}" in (vector.message or "")


def test_one_number_is_saved_under_the_current_steps_name():
    harness = TestHarness(limits={"v_rail": V, "i_in": IIN})
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        (vector,) = harness.run_all(lambda vector: 9.0, step_name="other").vectors
    assert [m.name for m in vector.measurements] == ["other"]


def test_the_only_limit_of_another_name_is_said_when_it_judges_nothing():
    limits = {"v": {**V, "characteristic": "c_out"}}
    saved, _, said = _returns(9.0, limits)
    assert saved == {"c_out": (9.0, Outcome.DONE)}
    (warning,) = said
    assert "saved as the measurement 'c_out'" in warning and '{"v": ...}' in warning
