"""A project may name a fixture of its own after any of TesterKit's (#280)."""

from __future__ import annotations

import textwrap
from uuid import uuid4

import pytest

from tests.test_execution.inner_run import INI, Recorded, run_pytest
from tests.test_instruments.test_routed_switch_without_type import resource, write_bench

pytest_plugins = ["pytester"]
__all__ = ["resource"]  # the fixture, taken from the routed switch tests

NAMES = (
    "part",
    "mock_instruments",
    "station_config",
    "fixture_config",
    "station",
    "fixture",
    "instrument_records",
    "instruments",
    "instrument",
    "uut",
    "routes",
    "pins",
    "fixture_manager",
    "context",
    "stream",
    "observe",
    "connections",
    "verify",
    "measure",
    "limits",
    "vectors",
    "prompt",
    "run_context",
)


def _own(scope: str, mark: str) -> str:
    """Source that defines a fixture of every name, returning ``<mark> <name>``."""
    return textwrap.dedent(
        f"""
        import pytest

        def _own(name):
            def fixture():
                return "{mark} " + name
            return pytest.fixture(fixture, name=name, scope="{scope}")

        for _name in {NAMES!r}:
            globals()["own_" + _name] = _own(_name)
        """
    )


def _asks(mark: str) -> str:
    """Tests that take every name, look each up, take none, and sweep with their own
    ``vectors``."""
    return textwrap.dedent(
        f"""
        def test_{mark}_takes({", ".join(NAMES)}):
            for name in {NAMES!r}:
                assert locals()[name] == "{mark} " + name

        def test_{mark}_looks_up(request):
            for name in {NAMES!r}:
                assert request.getfixturevalue(name) == "{mark} " + name

        def test_{mark}_takes_none():
            pass

        @pytest.mark.parametrize("x", [1, 2])
        def test_{mark}_swept(x, vectors):
            assert vectors == "{mark} vectors"
        """
    )


_IN_A_CLASS = f"""
import pytest

def _own(name):
    def fixture(self):
        return "class " + name
    return pytest.fixture(fixture, name=name, scope="class")

class TestOwn:
    for _name in {NAMES!r}:
        locals()["own_" + _name] = _own(_name)

    def test_class_takes(self, {", ".join(NAMES)}):
        for name in {NAMES!r}:
            assert locals()[name] == "class " + name

    def test_class_takes_none(self):
        pass
"""


def test_every_name_can_be_the_projects_own(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI)
    pytester.makeconftest('pytest_plugins = ["own_plugin"]\n')
    pytester.makepyfile(own_plugin=_own("session", "plugin"))
    for directory, scope in (("fn", "function"), ("mod", "module"), ("ses", "session")):
        folder = pytester.mkpydir(directory)
        (folder / "conftest.py").write_text(_own(scope, directory))
        (folder / f"test_{directory}.py").write_text("import pytest\n" + _asks(directory))
    (pytester.mkpydir("plug") / "test_plug.py").write_text("import pytest\n" + _asks("plugin"))
    (pytester.mkpydir("klass") / "test_klass.py").write_text(_IN_A_CLASS)

    recorded = Recorded()
    result = run_pytest(pytester, plugins=[recorded])

    result.assert_outcomes(passed=22)
    assert len(recorded.steps) >= 16
    assert {outcome.value for _, outcome in recorded.steps} <= {"passed", "done"}


def test_a_prompt_step_runs_beside_a_context_of_the_projects_own(
    pytester: pytest.Pytester,
) -> None:
    pytester.makeini(INI)
    pytester.makeconftest(_own("function", "own"))
    (pytester.mkdir("sequences") / "buck.yaml").write_text(
        "steps:\n  - name: ready\n    prompt:\n      message: Ready?\n      prompt_type: confirm\n"
    )

    recorded = Recorded()
    result = run_pytest(pytester, "--sequence=buck", "--use-auto-answers", "-v", plugins=[recorded])

    result.assert_outcomes(passed=1)
    assert [name for name, _ in recorded.steps] == ["ready"]


_WRAPS = {
    "same_name": "def pins(pins):\n    return pins\n",
    "by_request": (
        "def pins(request):\n"
        "    def get():\n"
        '        return request.getfixturevalue("pins")\n\n'
        "    return get()\n"
    ),
    "through_another": (
        "def pins(rail):\n    return rail\n\n@pytest.fixture\ndef rail(pins):\n    return pins\n"
    ),
}

_RESERVED = """
from testerkit.execution._state import get_instrument_pool

def test_reserved_{form}(pins):
    pool = get_instrument_pool()
    assert pool.holds_reservation("dmm") and pool.holds_channel("mux", "101")
"""


def test_a_wrapped_wiring_fixture_still_reserves(pytester: pytest.Pytester, resource: str) -> None:
    write_bench(pytester, resource, "")
    for form, source in _WRAPS.items():
        folder = pytester.mkpydir(form)
        (folder / "conftest.py").write_text(f"import pytest\n\n@pytest.fixture\n{source}")
        (folder / f"test_{form}.py").write_text(_RESERVED.format(form=form))

    # No ``--fixture-definition``: it is chosen only because the tests count as taking ``pins``.
    result = run_pytest(
        pytester, "--station-definition=bench", f"--uut-serial-number={uuid4().hex}"
    )

    result.assert_outcomes(passed=len(_WRAPS))


def test_a_lookup_that_cannot_be_seen_is_refused_before_it_reaches_anything(
    pytester: pytest.Pytester, resource: str
) -> None:
    write_bench(pytester, resource, "")
    (pytester.mkpydir("hidden") / "conftest.py").write_text(
        "import pytest\n\n@pytest.fixture\ndef pins(request):\n"
        '    return request.getfixturevalue("".join(["pi", "ns"]))\n'
    )
    (pytester.path / "hidden" / "test_hidden.py").write_text(
        'def test_hidden(pins):\n    pins["VOUT"]\n'
    )
    # A plain lookup by a test is as it was.
    (pytester.path / "test_plain.py").write_text(
        'def test_plain(request):\n    request.getfixturevalue("pins")\n'
    )

    result = run_pytest(
        pytester,
        "--station-definition=bench",
        "--fixture-definition=mx",
        f"--uut-serial-number={uuid4().hex}",
    )

    result.assert_outcomes(passed=1, errors=1)
    result.stdout.fnmatch_lines(["*take it as an argument: `def pins(pins):`*"])
    assert not (pytester.path / "mux.log").exists()
