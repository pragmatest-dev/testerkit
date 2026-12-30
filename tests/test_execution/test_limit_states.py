"""The three limit states of a ``verify()``: configured, explicit ``null``, nothing set.

Nothing set is decided by the stamped phase's ``verify_limit_configured`` requirement:
required, the step is ERRORED with a message that names the requirement; not required, it
is DONE and warns once per measurement name.
"""

from __future__ import annotations

import textwrap
import uuid

import pytest

from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import INI, read_back

pytest_plugins = ["pytester"]

_COUNT_WARNINGS = textwrap.dedent(
    """
    from testerkit.config_errors import ConfigWarning

    _seen = []

    def pytest_warning_recorded(warning_message):
        if issubclass(warning_message.category, ConfigWarning):
            _seen.append(str(warning_message.message))

    def pytest_terminal_summary(terminalreporter):
        terminalreporter.write_line(f"CONFIG_WARNINGS={len(_seen)}")
    """
)


def _project(pytester: pytest.Pytester, test_src: str, *, not_required: bool = False) -> None:
    """A project whose test body is *test_src*; The limit is required unless *not_required*."""
    pytester.makeini(INI)
    wanted = "false" if not_required else "true"
    yaml = f"name: demo\nphases:\n  development:\n    verify_limit_configured: {wanted}\n"
    (pytester.path / "testerkit.yaml").write_text(yaml)
    (pytester.path / "conftest.py").write_text(_COUNT_WARNINGS)
    (pytester.path / "test_rail.py").write_text(textwrap.dedent(test_src))


def _run(pytester: pytest.Pytester, *args: str, want: int = 1):
    serial = uuid.uuid4().hex
    result = run_pytest(
        pytester, "-v", f"--uut-serial-number={serial}", "--mock-instruments", *args
    )
    run, steps = read_back(serial, want=want)
    return result, run, steps


def _warning_count(result: pytest.RunResult) -> int:
    for line in result.outlines:
        if line.startswith("CONFIG_WARNINGS="):
            return int(line.split("=")[1])
    raise AssertionError("conftest did not print the warning count")


def test_configured_limit_is_judged(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        """
        import pytest
        from testerkit.models.test_config import Limit

        def test_rail(verify):
            verify("v_rail", 3.3, limit=Limit(low=3.0, high=3.6, unit="V"))
        """,
    )
    _, run, steps = _run(pytester)
    assert steps[0].outcome == "passed"
    assert run.outcome == "passed"


@pytest.mark.parametrize("not_required", [False, True], ids=["required", "not-required"])
def test_explicit_null_is_recorded_done_never_an_error(
    pytester: pytest.Pytester, not_required: bool
) -> None:
    _project(
        pytester,
        'def test_rail(verify):\n    verify("v_rail", 3.3)\n',
        not_required=not_required,
    )
    (pytester.path / "sequences").mkdir()
    (pytester.path / "sequences" / "buck.yaml").write_text(
        "limits:\n  v_rail: {low: 3.0, high: 3.6, unit: V}\n"
        "steps:\n  - name: rail\n    test: test_rail.py::test_rail\n"
        "    limits:\n      v_rail: null\n"
    )
    result, run, steps = _run(pytester, "--sequence", "buck")
    result.assert_outcomes(passed=1)
    assert steps[0].outcome == "done"
    assert run.outcome == "done"
    assert _warning_count(result) == 0


def test_nothing_set_with_the_requirement_errors_the_step(pytester: pytest.Pytester) -> None:
    _project(pytester, 'def test_rail(verify):\n    verify("v_rail", 3.3)\n')
    result, run, steps = _run(pytester)
    result.assert_outcomes(failed=1)
    assert steps[0].outcome == "errored"
    message = steps[0].message or ""
    assert "verify_limit_configured" in message
    assert "testerkit.yaml:4" in message
    assert "v_rail" in message
    assert "null" in message  # the fix names the explicit-null way out


def test_the_error_names_the_line_of_a_written_requirement(pytester: pytest.Pytester) -> None:
    _project(pytester, 'def test_rail(verify):\n    verify("v_rail", 3.3)\n')
    (pytester.path / "testerkit.yaml").write_text(
        "name: demo\nphases:\n  development:\n    verify_limit_configured: true\n"
    )
    _, _, steps = _run(pytester)
    assert steps[0].outcome == "errored"
    assert "testerkit.yaml:4" in (steps[0].message or "")


def test_nothing_set_without_the_requirement_is_done_and_warns_once_per_name(
    pytester: pytest.Pytester,
) -> None:
    _project(
        pytester,
        """
        def test_one(verify):
            verify("v_rail", 3.3)
            verify("v_aux", 1.5)

        def test_two(verify):
            verify("v_rail", 3.2)
        """,
        not_required=True,
    )
    result, run, steps = _run(pytester, want=2)
    result.assert_outcomes(passed=2)
    assert [s.outcome for s in steps] == ["done", "done"]
    assert run.outcome == "done"
    assert _warning_count(result) == 2  # v_rail and v_aux, once each


def test_measure_always_records(pytester: pytest.Pytester) -> None:
    _project(pytester, 'def test_rail(measure):\n    measure("v_rail", 3.3)\n')
    result, _, steps = _run(pytester)
    result.assert_outcomes(passed=1)
    assert steps[0].outcome == "done"
    assert _warning_count(result) == 0
