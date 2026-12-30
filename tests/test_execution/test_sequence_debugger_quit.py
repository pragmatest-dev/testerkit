"""Quitting the debugger runs a sequence's cleanup steps, as Ctrl-C does (Y299)."""

from __future__ import annotations

import textwrap
import uuid

import pytest

from testerkit.analysis.runs_query import RunRow
from testerkit.analysis.steps_query import StepRow
from testerkit.data.models import Outcome
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_on_fail import outcomes, read_rows
from tests.test_execution.test_sequence_run import DEFAULTS, write_project

pytest_plugins = ["pytester"]

TESTS = textwrap.dedent(
    """
    import pytest

    def log(line):
        with open("calls.log", "a") as out:
            out.write(line + "\\n")

    def test_look():
        breakpoint()
        log("went on")

    def test_fails(verify):
        verify("v_rail", 9.9)

    @pytest.fixture
    def looked_at_after():
        yield
        breakpoint()

    def test_look_after(looked_at_after):
        log("body")

    def test_ok():
        log("later")

    def test_off():
        log("off")
    """
)


def write(pytester: pytest.Pytester, first: str, *, cleanup_first: str = "") -> None:
    cleanup = (
        f'  - {{name: look_again, test: "tests/test_rail.py::{cleanup_first}"}}\n'
        if cleanup_first
        else ""
    )
    write_project(
        pytester,
        f"""{DEFAULTS}
steps:
  - {{name: first, test: "tests/test_rail.py::{first}"}}
  - {{name: later, test: "tests/test_rail.py::test_ok"}}
cleanup:
{cleanup}  - {{name: supply_off, test: "tests/test_rail.py::test_off"}}
""",
        test_src=TESTS,
    )


def run(
    pytester: pytest.Pytester, *args: str, typed: str, want: int
) -> tuple[pytest.RunResult, RunRow, list[StepRow]]:
    """Run the sequence with *typed* as its whole keyboard input."""
    serial = uuid.uuid4().hex
    with pytest.MonkeyPatch.context() as monkeypatch:
        type_in(monkeypatch, typed)
        result = run_pytest(
            pytester, "-s", "-v", "--sequence", "buck", f"--uut-serial-number={serial}", *args
        )
    record, rows = read_rows(serial, want=want)
    return result, record, rows


def type_in(monkeypatch: pytest.MonkeyPatch, typed: str) -> None:
    """Give the debugger *typed* as its keyboard: it reads through ``input``."""
    lines = iter(typed.splitlines())

    def read(prompt: str = "") -> str:
        print(prompt, end="")
        line = next(lines, None)
        if line is None:
            raise EOFError
        return line

    monkeypatch.setattr("builtins.input", read)


def calls(pytester: pytest.Pytester) -> list[str]:
    log = pytester.path / "calls.log"
    return log.read_text().split("\n")[:-1] if log.exists() else []


@pytest.mark.parametrize(
    ("first", "args", "typed", "recorded", "ran"),
    [
        ("test_look", (), "q\n", "terminated", ["off"]),
        ("test_look_after", (), "q\n", "terminated", ["body", "off"]),
        ("test_fails", ("--pdb",), "q\n", "failed", ["off"]),
        ("test_fails", ("--pdb",), "", "failed", ["off"]),
    ],
    ids=["breakpoint", "breakpoint_in_teardown", "pdb", "pdb_without_a_keyboard"],
)
def test_quitting_the_debugger_runs_cleanup(
    pytester: pytest.Pytester,
    first: str,
    args: tuple[str, ...],
    typed: str,
    recorded: str,
    ran: list[str],
) -> None:
    write(pytester, first)
    result, record, rows = run(pytester, *args, typed=typed, want=3)
    assert calls(pytester) == ran
    assert outcomes(rows) == {"first": recorded, "later": None, "supply_off": "done"}
    assert record.outcome == Outcome.TERMINATED
    assert result.ret == pytest.ExitCode.INTERRUPTED


def test_quitting_in_a_cleanup_step_runs_the_rest_of_cleanup(pytester: pytest.Pytester) -> None:
    write(pytester, "test_ok", cleanup_first="test_look")
    _, record, rows = run(pytester, typed="q\n", want=4)
    assert calls(pytester) == ["later", "later", "off"]
    assert outcomes(rows)["look_again"] == "terminated"
    assert outcomes(rows)["supply_off"] == "done"
    assert record.outcome == Outcome.TERMINATED


def test_a_breakpoint_without_a_keyboard_errors_the_step_and_runs_cleanup(
    pytester: pytest.Pytester,
) -> None:
    write(pytester, "test_look")
    _, record, rows = run(pytester, typed="", want=3)
    assert calls(pytester) == ["off"]
    assert outcomes(rows) == {"first": "errored", "later": None, "supply_off": "done"}
    assert record.outcome == Outcome.ERRORED
