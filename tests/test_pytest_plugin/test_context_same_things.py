"""A fixture with the name of a part of ``context`` is that part (#426, Y395)."""

from __future__ import annotations

import textwrap

import pytest

from testerkit import pytest_plugin
from testerkit.execution.harness import Context

pytest_plugins = ["pytester"]

_INI = textwrap.dedent(
    """
    [pytest]
    addopts = -p no:testerkit -p testerkit.pytest_plugin
    asyncio_default_fixture_loop_scope = function
    """
)

_STATION = """
name: Bench
instruments:
  dmm: {type: dmm, driver: tests.test_pytest_plugin.test_context_same_things.Driver}
"""

_FIXTURE = """
name: Jig
connections:
  sense:
    instrument_role: dmm
    uut_pin: TP1
"""

# How each name is the same thing. A new name shared by ``context`` and a fixture goes here.
_SAME = {
    "inputs": "assert inputs is context.inputs",
    "outputs": "assert outputs is context.outputs",
    "run": "assert run is context.run",
    "configure": "configure('a', 1); context.configure('b', 2); assert len(context.inputs) == 2",
    "station": "assert station is context.station and station.name == 'Bench'",
    "fixture": "assert fixture is context.fixture and fixture.name == 'Jig'",
    "part": "assert part is context.part",
    "limits": "assert limits == context.limits",
    "connections": "assert connections is context.connections",
    "verify": "assert verify('a', 1, {'high': 2}) and context.verify('b', 1, {'high': 2})",
    "measure": "assert measure('a', 1.5) and context.measure('b', 1.5)",
    "observe": "observe('a', 1); context.observe('b', 2)",
    "stream": "assert stream('a', 1.0) and context.stream('b', 1.0)",
}


def _shared_names() -> set[str]:
    members = {name for name in dir(Context) if not name.startswith("_")}
    # ``connections`` is set on each context, and the fixture's function has another name.
    members |= {"connections"}
    return {name for name in members if hasattr(pytest_plugin, name)} | {"fixture"}


def test_every_shared_name_is_checked() -> None:
    assert _shared_names() == set(_SAME)


def test_a_fixture_and_the_part_of_context_are_the_same(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    (pytester.path / "stations").mkdir()
    (pytester.path / "stations" / "bench.yaml").write_text(_STATION)
    (pytester.path / "fixtures").mkdir()
    (pytester.path / "fixtures" / "jig.yaml").write_text(_FIXTURE)
    pytester.makepyfile(
        test_same="".join(
            f"def test_{name}(context, {name}):\n    {check}\n\n" for name, check in _SAME.items()
        )
    )

    result = pytester.runpytest(
        "--station-definition=bench",
        "--fixture-definition=jig",
        "--mock-instruments",
        "--uut-serial-number=SAME-" + pytester.path.name,
    )

    result.assert_outcomes(passed=len(_SAME))


def test_an_old_fixture_name_gives_the_new_one(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_old=textwrap.dedent(
            """
            import pytest

            def test_station(station_config):
                pass

            @pytest.fixture(scope="session")
            def bench(fixture_config):
                return fixture_config

            def test_fixture(bench):
                pass
            """
        )
    )

    result = pytester.runpytest("--uut-serial-number=OLD-" + pytester.path.name)

    result.assert_outcomes(errors=2)
    result.stdout.fnmatch_lines(["*`station_config` was renamed; take `station`*"])
    result.stdout.fnmatch_lines(["*`fixture_config` was renamed; take `fixture`*"])


def test_a_station_role_may_have_a_shared_name(pytester: pytest.Pytester) -> None:
    """The role wins as a test argument; ``context`` is not touched."""
    pytester.makeini(_INI)
    (pytester.path / "stations").mkdir()
    driver = f"{__name__}.Driver"
    roles = "".join(
        f"  {name}: {{type: dmm, driver: {driver}}}\n" for name in ("station", "fixture", "limits")
    )
    (pytester.path / "stations" / "bench.yaml").write_text(f"name: Bench\ninstruments:\n{roles}")
    pytester.makepyfile(
        test_roles=textwrap.dedent(
            """
            def test_roles(context, station, fixture, limits, instruments):
                assert station is instruments["station"]
                assert fixture is instruments["fixture"]
                assert limits is instruments["limits"]
                assert context.station.name == "Bench"
                assert context.fixture is None
                assert context.limits.get("x") is None
            """
        )
    )

    result = pytester.runpytest(
        "--station-definition=bench",
        "--mock-instruments",
        "--uut-serial-number=ROLE-" + pytester.path.name,
    )

    result.assert_outcomes(passed=1)


_SCOPES = """
import pytest

@pytest.fixture(scope="session")
def bench(context, inputs, outputs, configure, run):
    assert inputs is context.inputs and outputs is context.outputs and run is context.run
    configure("bench", 1)
    assert inputs["bench"] == 1  # as context.inputs does here
    return inputs

@pytest.fixture
def supply(bench, inputs, configure):
    # Read when asked, not at set-up.
    configure("supply", 2)
    assert bench["supply"] == 2
    return inputs

@pytest.mark.testerkit_sweeps([{"vin": [5.0, 5.5]}])
def test_loop(context, supply, inputs, outputs, configure, vectors):
    for vector in vectors:
        assert inputs["vin"] == vector["vin"] == context.inputs["vin"] == supply["vin"]
        configure("set", vector["vin"])
        assert context.inputs["set"] == vector["vin"]
        context.observe("read", vector["vin"])
        assert outputs["read"] == vector["vin"]
"""


def test_the_fixtures_follow_the_scope(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_scopes=_SCOPES)

    result = pytester.runpytest("--uut-serial-number=SCOPE-" + pytester.path.name)

    result.assert_outcomes(passed=1)


def test_a_projects_own_fixture_of_the_name_wins(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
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
    result = pytester.runpytest("--uut-serial-number=OWN-" + pytester.path.name)
    result.assert_outcomes(passed=1)


class Driver:
    """A stand-in for a user's driver."""
