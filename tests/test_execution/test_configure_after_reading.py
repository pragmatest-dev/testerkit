"""``context.configure`` after a reading in the same place is an error (#125, Y417)."""

from __future__ import annotations

from uuid import uuid4

import pytest

from testerkit.execution._state import push_active_connection, reset_active_connection
from testerkit.execution.harness import ConfiguredAfterReading, TestHarness
from testerkit.models.test_config import FixtureConnection
from tests.test_execution.inner_run import INI, run_pytest

pytest_plugins = ["pytester"]

_TESTS = """
import pytest
from testerkit.execution.harness import ConfiguredAfterReading, TestHarness

def raises(context, value):
    with pytest.raises(ConfiguredAfterReading) as error:
        context.configure("vin", value)
    return str(error.value)

@pytest.mark.parametrize("verb", ["verify", "measure", "observe"])
def test_each_verb_is_a_reading(context, verb, request):
    context.configure("vin", 4.0)
    context.configure("vin", 5.0)
    request.getfixturevalue(verb)("v_rail", 3.3)
    how = "observed" if verb == "observe" else "measured"
    assert raises(context, 5.5) == (
        f"vin was 5.0 when v_rail was {how}, so it can't change to 5.5 in the same place.\\n"
        "Use a sweep to measure at several values."
    )
    assert "so it can't be set again in the same place" in raises(context, 5.0)
    with pytest.raises(ConfiguredAfterReading, match="load had no value when v_rail was"):
        context.configure("load", 1)
    assert context.inputs["vin"] == 5.0 and "load" not in context.inputs
    context.configure("site_note", "x", level="run")

@pytest.fixture
def board(observe):
    observe("firmware", "1.4.2")

def test_a_note_of_a_fixture_is_no_reading(board, context, observe):
    context.configure("vin", 5.0)
    observe("temperature", 23.5)
    assert "can't change to 5.5" in raises(context, 5.5)

@pytest.mark.parametrize("vin", [5.0])
def test_a_swept_name(context, measure, vin):
    measure("v_rail", 3.3)
    assert "can't change to 5.5" in raises(context, 5.5)

@pytest.mark.testerkit_sweeps([{"vin": [4.5, 5.5]}])
def test_each_pass_is_a_new_place(context, measure, vectors):
    for number, vector in enumerate(vectors):
        context.configure("load", 1)
        measure(f"v_{number}", 3.3)
        with pytest.raises(ConfiguredAfterReading, match="load was 1"):
            context.configure("load", 2)

@pytest.mark.testerkit_prompts(insert={"message": "Insert the board"})
@pytest.mark.testerkit_auto_answers(insert=True)
def test_a_prompt_is_no_reading(context, prompt):
    prompt("insert")
    context.configure("vin", 5.0)

VOLTS = {"message": "Read", "prompt_type": "number", "limit": {"low": 3.2, "high": 3.4}}

@pytest.mark.testerkit_prompts(volts=VOLTS)
@pytest.mark.testerkit_auto_answers(volts=3.3)
def test_a_prompt_that_saves_a_measurement_is_a_reading(context, prompt):
    prompt("volts")
    with pytest.raises(ConfiguredAfterReading, match="when volts was measured"):
        context.configure("vin", 5.0)

def test_harness_verify_without_run_vector_is_a_reading(context):
    TestHarness().verify("v", 1.0)
    assert "when v was measured" in raises(context, 5.0)

def test_a_driver_call_is_no_reading(context):
    context.configure("vin", 5.0)
    context.configure("vin", 5.5)
"""


def test_in_a_test(pytester: pytest.Pytester):
    pytester.makeini(INI)
    pytester.makepyfile(test_inner=_TESTS)
    with pytest.MonkeyPatch.context() as env:
        env.setenv("TESTERKIT_USE_AUTO_ANSWERS", "1")
        result = run_pytest(pytester, f"--uut-serial-number={uuid4().hex}")
    result.assert_outcomes(passed=10)


def test_in_the_harness_each_vector_is_a_place():
    harness = TestHarness(config={"vectors": [{"vin": 1}, {"vin": 2}]})
    for vector in harness.vectors:
        with harness.run_vector(vector):
            harness.context.configure("load", 1)
            harness.verify("v", 1.0)
            with pytest.raises(ConfiguredAfterReading, match="load was 1 when v was measured"):
                harness.context.configure("load", 2)


def test_in_a_loop_over_connections_the_message_says_it_is_no_new_place():
    harness = TestHarness()
    with harness.run_vector(harness.vectors[0]):
        harness.verify("v", 1.0)
        token = push_active_connection(FixtureConnection(name="a", instrument_role="dmm"))
        try:
            with pytest.raises(ConfiguredAfterReading, match="connections is not a new place"):
                harness.context.configure("load", 1)
        finally:
            reset_active_connection(token)
