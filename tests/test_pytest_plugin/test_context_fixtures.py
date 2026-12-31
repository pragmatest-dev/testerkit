"""Each part of ``context`` that a test reads or calls is a fixture of the same name (Y395)."""

from __future__ import annotations

from uuid import uuid4

import pytest

from testerkit import pytest_plugin
from testerkit.execution.harness import Context
from testerkit.pytest_plugin import autouse
from tests.test_execution.inner_run import INI, run_pytest

pytest_plugins = ["pytester"]

# ``limits`` is a fixture and a member of context already, but they differ, and ``station`` has
# no fixture of its name (``station_config``): both follow, #426.
_FOLLOW = {"limits", "station"}


def test_the_parts_of_context_that_are_fixtures() -> None:
    # ``connections`` is set on each context, not on the class.
    members = {name for name in vars(Context) if not name.startswith("_")} | {"connections"}
    fixtures = {name for name in members if hasattr(pytest_plugin, name) or hasattr(autouse, name)}
    assert fixtures - _FOLLOW == {
        "configure",
        "connections",
        "inputs",
        "measure",
        "observe",
        "outputs",
        "part",
        "run",
        "stream",
        "verify",
    }


_PARTS = """
import pytest

@pytest.fixture(scope="session")
def bench(context, inputs, outputs, configure, run, part):
    assert inputs is context.inputs and outputs is context.outputs
    assert run is context.run and part is context.part
    configure("bench", 1)
    assert inputs["bench"] == 1  # as context.inputs does here
    return inputs

@pytest.fixture
def supply(bench, inputs, configure):
    # Read when asked, not at set-up.
    configure("supply", 2)
    assert bench["supply"] == 2
    return inputs

@pytest.mark.parametrize("vin", [5.0, 5.5])
def test_parts(context, supply, inputs, outputs, configure, run, part, observe, measure,
               verify, stream, request, vin):
    assert inputs is context.inputs is supply and outputs is context.outputs
    assert run is context.run and part is context.part
    # Asked for by name, it would make TesterKit look for a fixture file.
    assert request.getfixturevalue("connections") is context.connections
    configure("load", 3, unit="A")
    assert context.inputs == {"vin": vin, "supply": 2, "load": 3} == inputs
    observe("seen", 1)
    context.observe("again", 2)
    assert outputs == {"seen": 1, "again": 2}
    measure("a", 1)
    context.measure("b", 1)
    verify("c", 1, limit={"low": 0, "high": 2})
    context.verify("d", 1, limit={"low": 0, "high": 2})
    assert stream("s", 1).startswith("channel://")
    assert context.stream("s", 2).startswith("channel://")

@pytest.mark.testerkit_sweeps([{"vin": [5.0, 5.5]}])
def test_loop(context, supply, inputs, outputs, configure, vectors):
    for vector in vectors:
        assert inputs["vin"] == vector["vin"] == context.inputs["vin"]
        assert supply["vin"] == vector["vin"]
        configure("set", vector["vin"])
        assert context.inputs["set"] == vector["vin"]
        context.observe("read", vector["vin"])
        assert outputs["read"] == vector["vin"]
"""


def test_each_fixture_gives_what_context_gives(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI)
    pytester.makepyfile(test_inner=_PARTS)
    result = run_pytest(pytester, f"--uut-serial-number={uuid4().hex}")
    result.assert_outcomes(passed=3)


def test_a_projects_own_fixture_of_the_name_wins(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI)
    pytester.makepyfile(
        test_inner="""
import pytest

@pytest.fixture
def inputs():
    return "mine"

@pytest.fixture
def outputs():
    return "mine"

@pytest.fixture
def configure():
    return "mine"

@pytest.fixture
def run():
    return "mine"

def test_own(context, inputs, outputs, configure, run):
    assert [inputs, outputs, configure, run] == ["mine"] * 4
    context.configure("vin", 1)
    assert context.inputs["vin"] == 1
"""
    )
    result = run_pytest(pytester, f"--uut-serial-number={uuid4().hex}")
    result.assert_outcomes(passed=1)
