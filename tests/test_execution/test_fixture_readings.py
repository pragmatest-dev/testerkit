"""A reading taken while a fixture is set up or torn down is refused: a fixture isn't a test.

Pytester runs write to the project data dir.
"""

from __future__ import annotations

import textwrap

import pytest

from tests.test_execution.inner_run import Recorded, run_inner

pytest_plugins = ["pytester"]

REFUSED = (
    "'x' can't be measured in a fixture: a fixture isn't a test. Take the reading in the test."
)

# How a test file takes the reading; the fixture form exists at function level only.
FORMS = {
    "imported-verify": 'verify("x", 1.0, limit={"high": 2.0})',
    "imported-measure": 'measure("x", 1.0)',
    "context-verify": 'context.verify("x", 1.0, limit={"high": 2.0})',
    "context-measure": 'context.measure("x", 1.0)',
}


def _source(scope: str, when: str, call: str) -> str:
    args = "context" if call.startswith("context.") else ""
    body = f"{call}\n    yield" if when == "setup" else f"yield\n    {call}"
    return (
        "import pytest\nfrom testerkit import measure, verify\n\n"
        f'@pytest.fixture(scope="{scope}")\ndef reading({args}):\n    {body}\n\n'
        "class TestIt:\n    def test_one(self, reading):\n        pass\n"
    )


def _names(recorded: Recorded) -> list[str]:
    return [name for name, _ in recorded.steps]


def _measurements(recorded: Recorded) -> list[str]:
    return [
        m.name
        for step in recorded._run.steps
        for m in [*step.measurements, *(m for v in step.vectors for m in v.measurements)]
    ]


def _assert_refused(result: pytest.RunResult, recorded: Recorded, *, errors: int = 1) -> None:
    assert result.parseoutcomes().get("errors", 0) == errors, result.stdout.str()
    result.stdout.fnmatch_lines([f"*FixtureReadingError: {REFUSED}"])
    assert _measurements(recorded) == []
    assert "x" not in _names(recorded)
    assert recorded.run_outcome == "errored"


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("when", ["setup", "teardown"])
@pytest.mark.parametrize("scope", ["function", "class", "module", "package", "session"])
def test_a_reading_in_a_fixture_is_refused_at_every_level(
    pytester: pytest.Pytester, scope: str, when: str, form: str
) -> None:
    result, recorded = run_inner(pytester, _source(scope, when, FORMS[form]))
    _assert_refused(result, recorded)


@pytest.mark.parametrize("call", ['verify("x", 1.0, limit={"high": 2.0})', 'measure("x", 1.0)'])
@pytest.mark.parametrize("when", ["setup", "teardown"])
def test_the_verb_fixtures_are_refused_in_a_fixture(
    pytester: pytest.Pytester, when: str, call: str
) -> None:
    verb = call.partition("(")[0]
    body = f"{call}\n    yield" if when == "setup" else f"yield\n    {call}"
    source = (
        f"import pytest\n\n@pytest.fixture\ndef reading({verb}):\n    {body}\n\n"
        "def test_one(reading):\n    pass\n"
    )
    result, recorded = run_inner(pytester, source)
    _assert_refused(result, recorded)
    assert _names(recorded) == ["test_one"]


@pytest.mark.parametrize(
    "fixtures, test",
    [
        (
            """
            @pytest.fixture
            def reading(request):
                request.addfinalizer(lambda: measure("x", 1.0))
            """,
            "def test_one(reading): pass",
        ),
        (
            """
            @pytest.fixture(scope="module")
            def reading():
                measure("x", 1.0)
            """,
            "def test_one(request): request.getfixturevalue('reading')",
        ),
        (
            # A finalizer the test body registers runs in the teardown.
            """
            @pytest.fixture
            def reading(request):
                return lambda: request.addfinalizer(lambda: measure("x", 1.0))
            """,
            "def test_one(reading): reading()",
        ),
    ],
    ids=["addfinalizer", "getfixturevalue", "added-by-the-test"],
)
def test_the_other_ways_into_a_fixture_are_refused(
    pytester: pytest.Pytester, fixtures: str, test: str
) -> None:
    source = f"import pytest\nfrom testerkit import measure\n{textwrap.dedent(fixtures)}\n{test}\n"
    result = run_inner(pytester, source)
    # getfixturevalue fails the test's own body, not its setup.
    if "getfixturevalue" in test:
        outcome, recorded = result
        outcome.assert_outcomes(failed=1)
        outcome.stdout.fnmatch_lines([f"*FixtureReadingError: {REFUSED}"])
        assert _measurements(recorded) == []
        assert _names(recorded) == ["test_one"]
    else:
        _assert_refused(*result)


def test_a_function_a_fixture_gives_to_the_test_measures_in_the_test(
    pytester: pytest.Pytester,
) -> None:
    source = textwrap.dedent(
        """
        import pytest
        from testerkit import measure

        @pytest.fixture(scope="module")
        def read_rail():
            return lambda: measure("x", 1.0)

        def test_one(read_rail):
            read_rail()
        """
    )
    result, recorded = run_inner(pytester, source)
    result.assert_outcomes(passed=1)
    assert _names(recorded) == ["test_one"]
    assert _measurements(recorded) == ["x"]


def test_a_prompt_whose_answer_is_a_reading_is_refused_before_it_is_asked(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []
    monkeypatch.setattr(
        "testerkit.pytest_plugin.ask_prompt", lambda config, *_: asked.append(config.message) or 1.0
    )
    source = textwrap.dedent(
        """
        import pytest

        @pytest.fixture
        def reading(prompt):
            prompt("x")

        @pytest.mark.testerkit_prompts(
            x={"message": "Read the meter", "prompt_type": "number", "limit": {"high": 2.0}}
        )
        def test_one(reading):
            pass
        """
    )
    _assert_refused(*run_inner(pytester, source))
    assert asked == []
