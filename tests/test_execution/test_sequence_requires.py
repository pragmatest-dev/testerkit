"""``requires:`` — load errors, pulling requirements into a narrowed run, skipping on a miss.

A step skipped without running is skipped before any fixture: an autouse fixture in the
project's ``conftest.py`` (a DUT power-on) logs to ``power.log``; a skipped step never
appears there, and still records a SKIPPED step row.
"""

from __future__ import annotations

import textwrap
from pathlib import Path
from typing import Any

import pytest

from testerkit.data.models import Outcome
from testerkit.execution.sequence import check_requires, required_steps, unmet_requirement
from testerkit.models.sequence import SequenceConfig
from tests.test_execution.test_sequence_run import DEFAULTS, run_sequence, write_project

pytest_plugins = ["pytester"]

CONFTEST = textwrap.dedent(
    """
    import pytest

    @pytest.fixture(autouse=True)
    def power_on(request):
        with open("power.log", "a") as log:
            log.write(request.node.name + "\\n")
    """
)

TESTS = textwrap.dedent(
    """
    import pytest

    def test_ok(context, verify):
        verify("v_rail", 3.3)

    def test_bad(context, verify):
        verify("v_rail", 9.9)

    @pytest.mark.slow
    def test_slow(context, verify):
        verify("v_rail", 3.3)
    """
)

CHAIN = f"""
{DEFAULTS}
steps:
  - {{name: setup_dut, test: "tests/test_rail.py::test_ok"}}
  - {{name: measure, test: "tests/test_rail.py::test_ok", requires: [setup_dut]}}
  - {{name: report, test: "tests/test_rail.py::test_ok", requires: [measure]}}
  - {{name: unrelated, test: "tests/test_rail.py::test_ok"}}
"""


def write_chain(pytester: pytest.Pytester, sequence: str = CHAIN) -> None:
    write_project(pytester, sequence, test_src=TESTS)
    (pytester.path / "conftest.py").write_text(CONFTEST)


def powered(pytester: pytest.Pytester) -> list[str]:
    log = pytester.path / "power.log"
    return log.read_text().split() if log.exists() else []


def sequence_of(*steps: dict[str, Any]) -> SequenceConfig:
    return SequenceConfig.model_validate({"id": "s", "steps": list(steps)})


def step(name: str, *requires: str) -> dict[str, Any]:
    return {"name": name, "test": "t.py::t", "requires": list(requires)}


class TestLoadErrors:
    def test_a_valid_chain_loads(self) -> None:
        check_requires(sequence_of(step("a"), step("b", "a"), step("c", "a", "b")), Path("s.yaml"))

    def test_unknown_name(self) -> None:
        with pytest.raises(ValueError) as exc:
            check_requires(sequence_of(step("a"), step("b", "nope")), Path("s.yaml"))
        assert "step 'b' requires 'nope', which is not a step" in str(exc.value)

    def test_a_later_step(self) -> None:
        with pytest.raises(ValueError) as exc:
            check_requires(sequence_of(step("a", "b"), step("b")), Path("s.yaml"))
        assert "step 'a' requires 'b', which comes later in the sequence" in str(exc.value)

    def test_a_cycle(self) -> None:
        with pytest.raises(ValueError) as exc:
            check_requires(sequence_of(step("a", "b"), step("b", "a")), Path("s.yaml"))
        assert "forms a cycle: a -> b -> a" in str(exc.value)

    def test_a_sequence_skipping_a_required_step_is_a_load_error(self) -> None:
        sequence = SequenceConfig.model_validate(
            {
                "id": "s",
                "steps": [
                    {"name": "a", "test": "t.py::t", "skip": True},
                    {"name": "b", "test": "t.py::t", "requires": ["a"]},
                ],
            }
        )
        with pytest.raises(ValueError) as exc:
            check_requires(sequence, Path("s.yaml"))
        assert "sequence 's' skips 'a', which step 'b' requires" in str(exc.value)

    def test_skipping_both_loads(self) -> None:
        sequence = SequenceConfig.model_validate(
            {
                "id": "s",
                "steps": [
                    {"name": "a", "test": "t.py::t", "skip": True},
                    {"name": "b", "test": "t.py::t", "requires": ["a"], "skip": "no a"},
                ],
            }
        )
        check_requires(sequence, Path("s.yaml"))

    def test_a_profile_un_skip_of_the_required_step_loads(self) -> None:
        sequence = SequenceConfig.model_validate(
            {
                "id": "s",
                "steps": [
                    {"name": "a", "test": "t.py::t", "skip": True},
                    {"name": "b", "test": "t.py::t", "requires": ["a"]},
                ],
            }
        )
        check_requires(sequence, Path("s.yaml"), unskipped={"a"})

    def test_a_step_requiring_itself_is_a_cycle(self) -> None:
        with pytest.raises(ValueError) as exc:
            check_requires(sequence_of(step("a", "a")), Path("s.yaml"))
        assert "forms a cycle: a -> a" in str(exc.value)

    def test_collection_refuses_a_later_requirement(self, pytester: pytest.Pytester) -> None:
        write_chain(
            pytester,
            f"""
{DEFAULTS}
steps:
  - {{name: first, test: "tests/test_rail.py::test_ok", requires: [second]}}
  - {{name: second, test: "tests/test_rail.py::test_ok"}}
""",
        )
        result = pytester.runpytest_subprocess("--sequence", "buck")
        assert result.ret != 0
        result.stdout.fnmatch_lines(["*requires 'second', which comes later in the sequence*"])
        assert powered(pytester) == []


class TestPureRules:
    GRAPH = {"a": [], "b": ["a"], "c": ["b"], "d": []}

    def test_requirements_are_transitive(self) -> None:
        assert required_steps(self.GRAPH, {"c"}) == {"a", "b"}
        assert required_steps(self.GRAPH, {"d"}) == set()
        assert required_steps(self.GRAPH, {"b", "c"}) == {"a", "b"}

    def test_met_and_unmet(self) -> None:
        outcomes: dict[str, Outcome | None] = {
            "ok": Outcome.PASSED,
            "unjudged": Outcome.DONE,
            "bad": Outcome.FAILED,
            "err": Outcome.ERRORED,
            "skip": Outcome.SKIPPED,
            "none": None,
        }
        assert unmet_requirement(["ok", "unjudged"], outcomes.get) is None
        assert unmet_requirement(["ok", "bad"], outcomes.get) == "requires 'bad', which failed"
        assert unmet_requirement(["err"], outcomes.get) == "requires 'err', which errored"
        assert unmet_requirement(["skip"], outcomes.get) == "requires 'skip', which was skipped"
        assert unmet_requirement(["none"], outcomes.get) == "requires 'none', which did not run"


class TestPullingRequirementsIn:
    def test_k_runs_what_the_step_requires_transitively(self, pytester: pytest.Pytester) -> None:
        write_chain(pytester)
        result, _, rows = run_sequence(pytester, "--sequence", "buck", "-k", "report", want=4)
        result.assert_outcomes(passed=3)
        assert [(r.step_name, r.outcome) for r in rows] == [
            ("setup_dut", "passed"),
            ("measure", "passed"),
            ("report", "passed"),
            ("unrelated", "skipped"),
        ]
        # In sequence order, in this run; the unrelated step never powered anything on.
        assert powered(pytester) == ["setup_dut", "measure", "report"]

    def test_a_node_path_runs_what_the_step_requires(self, pytester: pytest.Pytester) -> None:
        write_chain(
            pytester,
            f"""
{DEFAULTS}
steps:
  - {{name: rail_a, test: "tests/test_rail.py::test_ok"}}
  - {{name: rail_b, test: "tests/test_rail.py::test_ok"}}
  - {{name: slow, test: "tests/test_rail.py::test_slow", requires: [rail_a]}}
""",
        )
        result, _, rows = run_sequence(
            pytester, "--sequence", "buck", "tests/test_rail.py::test_slow", want=3
        )
        result.assert_outcomes(passed=2)
        assert {r.step_name: r.outcome for r in rows} == {
            "rail_a": "passed",
            "rail_b": "skipped",
            "slow": "passed",
        }
        assert powered(pytester) == ["rail_a", "slow"]

    def test_m_runs_what_the_matching_step_requires(self, pytester: pytest.Pytester) -> None:
        write_chain(
            pytester,
            f"""
{DEFAULTS}
steps:
  - {{name: rail_a, test: "tests/test_rail.py::test_ok"}}
  - {{name: rail_b, test: "tests/test_rail.py::test_ok"}}
  - {{name: slow, test: "tests/test_rail.py::test_slow", requires: [rail_a]}}
""",
        )
        result, _, rows = run_sequence(pytester, "--sequence", "buck", "-m", "slow", want=3)
        result.assert_outcomes(passed=2)
        assert {r.step_name: r.outcome for r in rows} == {
            "rail_a": "passed",
            "rail_b": "skipped",
            "slow": "passed",
        }
        assert powered(pytester) == ["rail_a", "slow"]

    def test_k_with_a_path_pulls_requirements_of_the_steps_that_match_both(
        self, pytester: pytest.Pytester
    ) -> None:
        write_chain(pytester)
        result, _, rows = run_sequence(
            pytester, "--sequence", "buck", "tests/test_rail.py", "-k", "measure", want=4
        )
        result.assert_outcomes(passed=2)
        assert {r.step_name: r.outcome for r in rows} == {
            "setup_dut": "passed",
            "measure": "passed",
            "report": "skipped",
            "unrelated": "skipped",
        }


class TestSkippedBeforeAnyFixture:
    def test_a_narrowed_away_step_runs_no_fixture_and_still_records_skipped(
        self, pytester: pytest.Pytester
    ) -> None:
        write_chain(pytester)
        result, _, rows = run_sequence(pytester, "--sequence", "buck", "-k", "unrelated", want=4)
        result.assert_outcomes(passed=1)
        assert powered(pytester) == ["unrelated"]
        assert {r.step_name: r.outcome for r in rows} == {
            "setup_dut": "skipped",
            "measure": "skipped",
            "report": "skipped",
            "unrelated": "passed",
        }

    def test_a_path_narrowed_away_step_runs_no_fixture_and_still_records_skipped(
        self, pytester: pytest.Pytester
    ) -> None:
        write_chain(
            pytester,
            f"""
{DEFAULTS}
steps:
  - {{name: rail_a, test: "tests/test_rail.py::test_ok"}}
  - {{name: slow, test: "tests/test_rail.py::test_slow"}}
""",
        )
        result, _, rows = run_sequence(
            pytester, "--sequence", "buck", "tests/test_rail.py::test_slow", want=2
        )
        result.assert_outcomes(passed=1)
        assert powered(pytester) == ["slow"]
        assert {r.step_name: r.outcome for r in rows} == {"rail_a": "skipped", "slow": "passed"}

    def test_the_first_step_skipped_still_opens_the_run(self, pytester: pytest.Pytester) -> None:
        write_chain(pytester)
        result, run, rows = run_sequence(pytester, "--sequence", "buck", "-k", "report", want=4)
        assert rows[3].step_name == "unrelated"
        assert rows[3].outcome == "skipped"
        assert run.sequence_id == "buck"


class TestAMissedRequirementSkips:
    SEQUENCE = f"""
{DEFAULTS}
steps:
  - {{name: power, test: "tests/test_rail.py::test_bad"}}
  - {{name: measure, test: "tests/test_rail.py::test_ok", requires: [power]}}
  - {{name: report, test: "tests/test_rail.py::test_ok", requires: [measure]}}
  - {{name: other, test: "tests/test_rail.py::test_ok"}}
"""

    def test_a_failed_requirement_skips_the_step_and_what_requires_it(
        self, pytester: pytest.Pytester
    ) -> None:
        write_chain(pytester, self.SEQUENCE)
        result, _, rows = run_sequence(pytester, "--sequence", "buck", "-rs", want=4)
        result.assert_outcomes(passed=1, failed=1, skipped=2)
        result.stdout.fnmatch_lines(
            [
                "*step 'measure' requires 'power', which failed*",
                "*step 'report' requires 'measure', which was skipped*",
            ]
        )
        assert [(r.step_name, r.outcome) for r in rows] == [
            ("power", "failed"),
            ("measure", "skipped"),
            ("report", "skipped"),
            ("other", "passed"),
        ]
        # The skipped steps set nothing up, yet each recorded a row.
        assert powered(pytester) == ["power", "other"]

    def test_an_errored_requirement_skips_the_step(self, pytester: pytest.Pytester) -> None:
        write_chain(
            pytester,
            f"""
{DEFAULTS}
steps:
  - {{name: boom, test: "tests/test_rail.py::test_boom"}}
  - {{name: after, test: "tests/test_rail.py::test_ok", requires: [boom]}}
""",
        )
        tests = pytester.path / "tests" / "test_rail.py"
        tests.write_text(
            TESTS + "\ndef test_boom(context):\n    raise RuntimeError('no instrument')\n"
        )
        result, _, rows = run_sequence(pytester, "--sequence", "buck", "-rs", want=2)
        result.stdout.fnmatch_lines(["*step 'after' requires 'boom', which errored*"])
        assert [(r.step_name, r.outcome) for r in rows] == [
            ("boom", "errored"),
            ("after", "skipped"),
        ]
        assert powered(pytester) == ["boom"]

    def test_a_met_requirement_runs_the_step(self, pytester: pytest.Pytester) -> None:
        write_chain(pytester)
        result, _, rows = run_sequence(pytester, "--sequence", "buck", want=4)
        result.assert_outcomes(passed=4)
        assert [r.outcome for r in rows] == ["passed"] * 4


class TestOnlyPassedOrDoneMeetsARequirement:
    """Y162: PASSED and DONE meet a requirement; SKIPPED, FAILED and ERRORED do not."""

    EXTRA_TESTS = textwrap.dedent(
        """

        def test_skips(context):
            pytest.skip("not today")

        def test_boom(context):
            raise RuntimeError("no instrument")
        """
    )

    def run_pair(self, pytester: pytest.Pytester, first: str) -> list[Any]:
        """Run a first step (*first* is its YAML) and a second that requires it."""
        write_chain(
            pytester,
            f"""
{DEFAULTS}
steps:
  - {first}
  - {{name: after, test: "tests/test_rail.py::test_ok", requires: [first]}}
""",
        )
        tests = pytester.path / "tests" / "test_rail.py"
        tests.write_text(TESTS + self.EXTRA_TESTS)
        _, _, rows = run_sequence(pytester, "--sequence", "buck", want=2)
        return rows

    def test_a_passed_requirement_meets_it(self, pytester: pytest.Pytester) -> None:
        rows = self.run_pair(pytester, '{name: first, test: "tests/test_rail.py::test_ok"}')
        assert [(r.step_name, r.outcome) for r in rows] == [
            ("first", "passed"),
            ("after", "passed"),
        ]

    def test_a_done_requirement_meets_it(self, pytester: pytest.Pytester) -> None:
        rows = self.run_pair(pytester, '{name: first, prompt: "Close the lid"}')
        assert [(r.step_name, r.outcome) for r in rows] == [("first", "done"), ("after", "passed")]

    def test_a_skipped_requirement_skips_the_dependent(self, pytester: pytest.Pytester) -> None:
        rows = self.run_pair(pytester, '{name: first, test: "tests/test_rail.py::test_skips"}')
        assert [(r.step_name, r.outcome) for r in rows] == [
            ("first", "skipped"),
            ("after", "skipped"),
        ]
        assert rows[1].message == "step 'after' requires 'first', which was skipped"

    def test_a_failed_requirement_skips_the_dependent(self, pytester: pytest.Pytester) -> None:
        rows = self.run_pair(pytester, '{name: first, test: "tests/test_rail.py::test_bad"}')
        assert [(r.step_name, r.outcome) for r in rows] == [
            ("first", "failed"),
            ("after", "skipped"),
        ]
        assert rows[1].message == "step 'after' requires 'first', which failed"

    def test_an_errored_requirement_skips_the_dependent(self, pytester: pytest.Pytester) -> None:
        rows = self.run_pair(pytester, '{name: first, test: "tests/test_rail.py::test_boom"}')
        assert [(r.step_name, r.outcome) for r in rows] == [
            ("first", "errored"),
            ("after", "skipped"),
        ]
        assert rows[1].message == "step 'after' requires 'first', which errored"
