"""A sequence step that runs a test method of a class is retried like any other step.

pytest asks an item for its function again at each rerun, and looks for the class on the
item's parent, which for a sequence step is the step's own node.
"""

from __future__ import annotations

import textwrap

import pytest

from tests.test_execution.test_sequence_on_fail import outcomes, run_all_steps
from tests.test_execution.test_sequence_run import DEFAULTS, write_default_profile, write_project

pytest_plugins = ["pytester"]

TESTS = textwrap.dedent(
    """
    import pytest

    def log(line):
        with open("calls.log", "a") as out:
            out.write(line + "\\n")

    class TestRail:
        def setup_method(self):
            self.ready = getattr(self, "ready", 0) + 1

        def test_bad(self, context, verify, vin=9.9):
            log(f"attempt {self.ready} {vin}")
            verify("v_rail", vin)

    @pytest.mark.testerkit_retry(max_retries=1)
    class TestMarked:
        def test_bad(self, verify):
            log("attempt marked")
            verify("v_rail", 9.9)

    def test_after(context, verify):
        verify("v_rail", 3.3)
        log("after")
    """
)

AFTER = """
  - {name: after, test: "tests/test_rail.py::test_after"}
cleanup:
  - {name: supply_off, test: "tests/test_rail.py::test_after"}
"""


@pytest.mark.parametrize(
    ("step", "profile", "attempts"),
    [
        ("test: 'tests/test_rail.py::TestRail::test_bad', retry: {max_retries: 1}", "",
         ["attempt 1 9.9"] * 2),
        ("test: 'tests/test_rail.py::TestRail::test_bad'", "retry: {max_retries: 1}",
         ["attempt 1 9.9"] * 2),
        ("test: 'tests/test_rail.py::TestMarked::test_bad'", "", ["attempt marked"] * 2),
        ("test: 'tests/test_rail.py::TestRail::test_bad', params: {vin: 9.8}, "
         "retry: {max_retries: 1}", "", ["attempt 1 9.8"] * 2),
    ],
    ids=["sequence", "profile", "marker", "with_params"],
)  # fmt: skip
def test_a_class_step_is_retried_and_the_run_goes_on(
    pytester: pytest.Pytester, step: str, profile: str, attempts: list[str]
) -> None:
    write_project(
        pytester, f"{DEFAULTS}\nsteps:\n  - {{name: rail, {step}}}{AFTER}", test_src=TESTS
    )
    if profile:
        write_default_profile(pytester, f"sequence: buck\nsteps:\n  rail: {{{profile}}}\n")
    result, _, rows = run_all_steps(pytester, "--sequence", "buck", want=3)
    assert result.parseoutcomes() == {"passed": 2, "failed": 1, "rerun": 1}
    assert outcomes(rows) == {"rail": "failed", "after": "passed", "supply_off": "passed"}
    # A new instance for each attempt: setup_method has run once on it.
    log = (pytester.path / "calls.log").read_text().splitlines()
    assert log == [*attempts, "after", "after"]
