"""``--pdb`` with retries, and errors raised between two steps: cleanup always runs."""

from __future__ import annotations

import textwrap
import uuid

import pytest

from testerkit.analysis.runs_query import RunRow
from testerkit.analysis.steps_query import StepRow
from testerkit.data.models import Outcome
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_debugger_quit import type_in
from tests.test_execution.test_sequence_on_fail import outcomes, read_rows
from tests.test_execution.test_sequence_run import DEFAULTS, write_default_profile, write_project

pytest_plugins = ["pytester"]

TESTS = textwrap.dedent(
    """
    import pytest

    def log(line):
        with open("calls.log", "a") as out:
            out.write(line + "\\n")

    def test_on():
        log("on")

    def test_rail(verify):
        log("rail")
        verify("v_rail", 9.9)

    @pytest.mark.testerkit_retry(max_retries=1)
    def test_marked(verify):
        log("rail")
        verify("v_rail", 9.9)

    @pytest.mark.flaky(reruns=1)
    def test_flaky_mark(verify):
        log("rail")
        verify("v_rail", 9.9)

    def test_off():
        log("off")
    """
)


def write(pytester: pytest.Pytester, rail: str) -> None:
    write_project(
        pytester,
        f"""{DEFAULTS}
steps:
  - {{name: power_on, test: "tests/test_rail.py::test_on"}}
  - {{name: rail, {rail}}}
cleanup:
  - {{name: power_off, test: "tests/test_rail.py::test_off"}}
""",
        test_src=TESTS,
    )


def run(
    pytester: pytest.Pytester, typed: str, *args: str
) -> tuple[pytest.RunResult, RunRow, list[StepRow]]:
    """Run with ``--pdb`` and *typed* as its whole keyboard input."""
    serial = uuid.uuid4().hex
    with pytest.MonkeyPatch.context() as monkeypatch:
        type_in(monkeypatch, typed)
        result = run_pytest(
            pytester, "-v", "--pdb", "--sequence", "buck", f"--uut-serial-number={serial}", *args
        )
    return result, *read_rows(serial, want=3)


def calls(pytester: pytest.Pytester) -> list[str]:
    return (pytester.path / "calls.log").read_text().split()


@pytest.mark.parametrize(
    ("rail", "profile"),
    [
        ("test: 'tests/test_rail.py::test_rail', retry: {max_retries: 1}", ""),
        ("test: 'tests/test_rail.py::test_rail'", "retry: {max_retries: 1}"),
        ("test: 'tests/test_rail.py::test_marked'", ""),
        ("test: 'tests/test_rail.py::test_flaky_mark'", ""),
    ],
    ids=["sequence", "profile", "marker", "flaky_mark"],
)
def test_pdb_turns_retries_off_and_cleanup_runs(
    pytester: pytest.Pytester, rail: str, profile: str
) -> None:
    write(pytester, rail)
    if profile:
        write_default_profile(pytester, f"sequence: buck\nsteps:\n  rail: {{{profile}}}\n")
    result, record, rows = run(pytester, "c\n")
    result.stdout.fnmatch_lines(["--pdb: retries are off in this run", "*entering PDB*"])
    assert calls(pytester) == ["on", "rail", "off"]
    assert outcomes(rows) == {"power_on": "done", "rail": "failed", "power_off": "done"}
    assert record.outcome == Outcome.FAILED


def test_pdb_without_a_retry_says_nothing(pytester: pytest.Pytester) -> None:
    write(pytester, "test: 'tests/test_rail.py::test_rail'")
    result, _, _ = run(pytester, "c\n")
    assert "retries are off" not in result.stdout.str()


def test_a_verify_typed_at_the_prompt_belongs_to_the_step(pytester: pytest.Pytester) -> None:
    write(pytester, "test: 'tests/test_rail.py::test_rail'")
    name = f"typed_{uuid.uuid4().hex}"
    _, _, rows = run(pytester, f"verify('{name}', 3.3, limit={{'low': 3}})\nc\n")
    assert [row.step_name for row in rows] == ["power_on", "rail", "power_off"]
    assert [row.measurement_count for row in rows] == [0, 2, 0]


@pytest.mark.parametrize(
    "hook", ["pytest_runtest_logstart", "pytest_runtest_logreport", "pytest_runtest_logfinish"]
)
def test_an_error_between_two_steps_runs_cleanup(pytester: pytest.Pytester, hook: str) -> None:
    write(pytester, "test: 'tests/test_rail.py::test_rail'")
    argument = "report" if hook.endswith("report") else "nodeid"
    node = "report.nodeid" if hook.endswith("report") else "nodeid"
    (pytester.path / "conftest.py").write_text(
        f"def {hook}({argument}):\n"
        f"    if {node}.endswith('::power_on'):\n"
        "        raise RuntimeError('broken hook')\n"
    )
    serial = uuid.uuid4().hex
    result = run_pytest(
        pytester, "--sequence", "buck", f"--uut-serial-number={serial}", crashes=True
    )
    record, rows = read_rows(serial, want=3)
    assert calls(pytester)[-1] == "off"
    assert "rail" not in calls(pytester)
    assert outcomes(rows)["power_off"] == "done"
    assert record.outcome == Outcome.ERRORED
    result.stdout.fnmatch_lines(["*RuntimeError: broken hook*"])


def test_a_typed_verify_with_the_name_of_a_reading_is_refused(pytester: pytest.Pytester) -> None:
    write(pytester, "test: 'tests/test_rail.py::test_rail'")
    result, _, rows = run(pytester, "verify('v_rail', 3.3, limit={'low': 3})\nc\n")
    assert [row.measurement_count for row in rows] == [0, 1, 0]
    result.stdout.fnmatch_lines(["*v_rail*already*"])


def test_a_hook_that_breaks_on_a_failure_under_pdb_leaves_no_step_open(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        f"""{DEFAULTS}
steps:
  - {{name: power_on, test: "tests/test_rail.py::test_on"}}
cleanup:
  - {{name: rail, test: "tests/test_rail.py::test_rail"}}
""",
        test_src=TESTS,
    )
    (pytester.path / "conftest.py").write_text(
        "from testerkit.execution._state import get_current_step\n"
        "def pytest_runtest_logreport(report):\n"
        "    if report.when == 'call' and report.failed:\n"
        "        raise RuntimeError('broken hook')\n"
        "def pytest_sessionfinish():\n"
        "    open('open_step', 'w').write(str(get_current_step() and get_current_step().name))\n"
    )
    serial = uuid.uuid4().hex
    run_pytest(
        pytester, "--pdb", "--sequence", "buck", f"--uut-serial-number={serial}", crashes=True
    )
    assert (pytester.path / "open_step").read_text() == "None"
    record, rows = read_rows(serial, want=2)
    assert outcomes(rows) == {"power_on": "done", "rail": "failed"}
    assert record.outcome == Outcome.ERRORED


@pytest.mark.parametrize(
    "broken",
    [
        "def pytest_runtest_logfinish(nodeid):\n"
        "    if nodeid.endswith('::power_on'):\n"
        "        pytest.fail('broken hook')\n",
        "def pytest_runtest_logfinish(nodeid):\n"
        "    if nodeid.endswith('::power_on'):\n"
        "        raise SystemExit(3)\n",
        "def pytest_runtest_logreport(report):\n"
        "    if report.nodeid.endswith('::power_on') and report.when == 'call':\n"
        "        raise RuntimeError('broken hook')\n"
        "@pytest.fixture(autouse=True)\n"
        "def complains(request):\n"
        "    yield\n"
        "    if request.node.name == 'power_on':\n"
        "        pytest.fail('teardown too')\n",
    ],
    ids=["fail", "system_exit", "fail_in_teardown"],
)
def test_no_error_between_two_steps_skips_cleanup(pytester: pytest.Pytester, broken: str) -> None:
    write(pytester, "test: 'tests/test_rail.py::test_rail'")
    (pytester.path / "conftest.py").write_text("import pytest\n" + broken)
    serial = uuid.uuid4().hex
    run_pytest(pytester, "--sequence", "buck", f"--uut-serial-number={serial}", crashes=True)
    record, rows = read_rows(serial, want=3)
    assert calls(pytester) == ["on", "off"]
    assert outcomes(rows)["power_off"] == "done"
    assert record.outcome == Outcome.ERRORED
