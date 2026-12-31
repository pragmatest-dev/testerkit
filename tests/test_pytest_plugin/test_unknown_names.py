"""``context.inputs`` and ``context.outputs`` (Y395); ``changed`` and ``last`` warn about a name
the test never set (Y410)."""

from __future__ import annotations

import warnings
from uuid import UUID, uuid4

import pytest

from testerkit.data.event_store import EventStore
from testerkit.data.models import TestVector
from testerkit.execution.harness import Context, TestHarness
from testerkit.execution.vectors import expand_vectors
from tests.test_execution.inner_run import INI, run_pytest

pytest_plugins = ["pytester"]


class _Raised:
    """Every TesterKit warning the inner run raised, with its line."""

    def __init__(self) -> None:
        self.lines: list[tuple[str, int]] = []

    def pytest_warning_recorded(self, warning_message) -> None:
        if " of this test, so " in str(warning_message.message):
            self.lines.append((str(warning_message.message), warning_message.lineno))


def _run(
    pytester: pytest.Pytester, source: str, *args: str
) -> tuple[list[str], list[tuple[str, int]]]:
    """Run *source*, all of it passing; what the run saved of its warnings, and each
    one raised with its line."""
    pytester.makeini(INI)
    pytester.makepyfile(test_inner=source)
    session_id = str(uuid4())
    raised = _Raised()
    with pytest.MonkeyPatch.context() as env:
        env.setenv("_TESTERKIT_SESSION_ID", session_id)
        result = run_pytest(pytester, f"--uut-serial-number={uuid4().hex}", *args, plugins=[raised])
    assert result.ret == pytest.ExitCode.OK, result.stdout.str()
    print(result.stdout.str())
    events = EventStore.get_shared().events(
        session_id=UUID(session_id), event_type="warning.raised"
    )
    return sorted(e["message"] for e in events), raised.lines


def _said(name: str, so: str, is_not: str = "an input", close: str = "") -> str:
    text = f'"{name}" is not {is_not} of this test, so {so}.'
    if close:
        text += f' Did you mean "{close}"?'
    return f'{text}\nFor a helper that runs in several tests: if "{name}" in context.inputs:'


def _unchanged(name: str, close: str = "") -> str:
    return _said(name, f'changed("{name}") can\'t notice a change', close=close)


_SWEPT = """
import pytest

answers = {"vim": [], "vin": [], "none": [], "once": []}

@pytest.mark.parametrize("vin", [5.0, 5.5])
def test_rail(context, vin):
    answers["vim"].append(context.changed("vim"))
    answers["vim"].append(context.changed("vim"))
    answers["vin"].append(context.changed("vin"))
    if vin == 5.0:
        context.configure("once", 1)
    answers["once"].append(context.changed("once"))
    context.configure("nothing", None)
    answers["none"].append(context.changed("nothing"))
    assert context.inputs["vin"] == vin

def test_what_was_said():
    assert answers["vim"] == [False] * 4
    assert answers["vin"] == [True, True]
    # Set in the first vector only: it has no value in the second, which is a change.
    assert answers["once"] == [True, True]
    assert answers["none"] == [True, False]
"""


@pytest.mark.parametrize("args", [(), ("-W", "error")])
def test_a_name_never_set_is_no_change_and_warns_once_a_line(
    pytester: pytest.Pytester, args: tuple[str, ...]
) -> None:
    saved, raised = _run(pytester, _SWEPT, *args)
    # A run saves one text once a step.
    assert saved == [_unchanged("vim", "vin")]
    # Two lines ask about vim, two vectors run them: once a line.
    assert [text for text, _ in raised] == [_unchanged("vim", "vin")] * 2
    assert len({line for _, line in raised}) == 2


def test_the_warning_names_the_users_line(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI)
    pytester.makepyfile(
        test_inner="""
def test_rail(context):
    context.changed("loud")
"""
    )
    result = run_pytest(pytester, f"--uut-serial-number={uuid4().hex}")
    result.stdout.fnmatch_lines(["*test_inner.py:2: UserWarning*"])


_LAST = """
import pytest

answers = []

@pytest.mark.parametrize("vin", [5.0, 5.5, 6.0])
def test_rail(context, observe, vin):
    answers.append((context.last("ripple"), context.last("vin")))
    context.last("vim")
    assert context.last("vim", None) is None
    observe("ripple", vin)

@pytest.mark.parametrize("vin", [5.0, 5.5])
def test_the_first_vector_broke(context, observe, vin):
    context.last("later")
    if vin == 5.0:
        pytest.skip("not here")
    observe("later", 1)

def test_what_was_found():
    assert answers == [(None, None), (5.0, 5.0), (5.5, 5.5)]
"""


def test_last_knows_outputs_and_waits_for_a_whole_vector(pytester: pytest.Pytester) -> None:
    saved, raised = _run(pytester, _LAST)
    vim = _said("vim", 'last("vim") gives None', "an input or an output", "vin")
    assert saved == [vim]
    assert [text for text, _ in raised] == [vim]


_LOOP = """
import pytest

answers = []

@pytest.fixture
def supply(context):
    # Set up before the loop: the sweep's values are inputs of the test already.
    context.changed("vin")

@pytest.mark.testerkit_sweeps([{"vin": [5.0, 5.5]}])
def test_rail(supply, context, vectors):
    for vector in vectors:
        answers.append(context.changed("vim"))
        answers.append(vector.changed("vim"))
        answers.append(vector.changed("vin"))
        assert context.inputs["vin"] == vector["vin"]
        context.configure("held", 1)
        vector.changed("held")
        context.last("held")

def test_what_was_said():
    assert answers == [False, False, True] * 2
"""


def test_a_loop_over_vectors(pytester: pytest.Pytester) -> None:
    saved, raised = _run(pytester, _LOOP)
    assert saved == [_unchanged("vim", "vin")]
    # context.changed and vector.changed, each on its line.
    assert [text for text, _ in raised] == [_unchanged("vim", "vin")] * 2


_OWN = """
import pytest

from testerkit.models.test_config import Limit

def rail(context):
    context.changed("gain")
    return Limit(high=context.inputs.get("gain", 10), unit="V")

@pytest.fixture(scope="session")
def bench(context):
    context.changed("outside a test")

@pytest.mark.testerkit_limits(v_rail={"callable": "test_inner.rail"})
def test_rail(bench, verify):
    verify("v_rail", 3.3)
"""


def test_a_users_limit_function_warns_and_a_session_fixture_does_not(
    pytester: pytest.Pytester,
) -> None:
    saved, _ = _run(pytester, _OWN)
    assert saved == [_unchanged("gain")]


def test_the_harness_and_its_vectors() -> None:
    harness = TestHarness(config={"vectors": [{"vin": 5.0}, {"vin": 5.5}]})
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        for vector in harness.vectors:
            assert vector.changed("vim") is False
            with harness.run_vector(vector):
                assert harness.context.changed("vim") is False
                assert harness.context.inputs.get("vim", 1) == 1
    assert [str(w.message) for w in caught] == [_unchanged("vim", "vin")] * 2
    assert {w.filename for w in caught} == {__file__}


def test_without_a_test_nothing_is_known_so_nothing_is_said() -> None:
    context = Context()
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert context.inputs.get("vim") is None
        assert context.last("vim") is None
        assert context.changed("vim") is True


def test_a_vector_knows_the_names_of_the_vectors_before_it() -> None:
    first, second = expand_vectors([{"vin": 5.0, "load": 1}, {"vin": 5.5}])
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert first.changed("vin")
        assert second.changed("load")


def test_inputs_and_outputs_are_read_only_mappings() -> None:
    context = Context()
    context.configure("vin", 5.0)
    context.configure("off", None)
    child = context.child()
    child.observe("ripple", 0.1)
    assert child.inputs["vin"] == 5.0 and child.inputs.get("temp", 25) == 25
    assert child.inputs.get("off", 1) is None and "off" in child.inputs
    assert dict(child.inputs) == {"vin": 5.0, "off": None} == child.inputs
    assert child.outputs == {"ripple": 0.1} and repr(child.outputs) == "{'ripple': 0.1}"
    with pytest.raises(TypeError):
        child.inputs["vin"] = 1  # type: ignore[index]
    with pytest.raises(KeyError) as unknown:
        child.inputs["vim"]
    assert str(unknown.value) == '"vim" is not an input of this test. Did you mean "vin"?'
    with pytest.raises(KeyError) as unknown:
        child.outputs["noise"]
    assert str(unknown.value) == '"noise" is not an output of this test.'


_ON_THE_RUN = """
import pytest

def test_rail(context):
    context.configure("ambient", 23, level="run")
    context.observe("room", 40, level="run")
    for values, name in ((context.inputs, "ambient"), (context.outputs, "room")):
        with pytest.raises(KeyError, match='saved on the run \\(level="run"\\)'):
            values[name]
"""


def test_a_name_saved_on_the_run_says_so(pytester: pytest.Pytester) -> None:
    _run(pytester, _ON_THE_RUN)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("params", "'inputs': context.inputs"),
        ("get_param", "'inputs': context.inputs.get(name, default)"),
        ("observations", "'outputs': context.outputs"),
        ("get_observation", "'outputs': context.outputs.get(name, default)"),
    ],
)
def test_an_old_name_of_context_gives_the_new_one(
    pytester: pytest.Pytester, old: str, new: str
) -> None:
    said = f"Context has no '{old}'; it is now {new}"
    with pytest.raises(AttributeError) as error:
        getattr(Context(), old)
    assert str(error.value) == said
    # The `context` a test holds.
    pytester.makeini(INI)
    pytester.makepyfile(test_inner=f"def test_old(context):\n    context.{old}\n")
    result = run_pytest(pytester, f"--uut-serial-number={uuid4().hex}")
    result.assert_outcomes(failed=1)
    assert said in result.stdout.str()


def test_an_old_name_of_a_test_vector_gives_the_new_one() -> None:
    vector = TestVector(inputs={"vin": 5.0}, outputs={"v": 1})
    for old, new in (("params", "inputs"), ("observations", "outputs")):
        with pytest.raises(AttributeError, match=f"it is now '{new}'"):
            getattr(vector, old)
        with pytest.raises(ValueError, match=f"it is now '{new}'"):
            TestVector.model_validate({old: {}})
