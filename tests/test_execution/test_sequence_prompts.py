"""``prompt:`` steps and judged prompts: asked through ``prompts.ask``, answers recorded.

A prompt step has no limit (DONE), meets it (PASSED), misses it (FAILED), or ends in an
operator Stop / cancel / timeout (the run is TERMINATED, later steps do not start). A judged
prompt asked from inside a test is judged by the same resolver as ``verify``.
"""

from __future__ import annotations

import json
import textwrap
from typing import Any
from uuid import uuid4

import pytest

from testerkit.analysis.steps_query import StepsQuery
from testerkit.api.dialogs import manager as dialog_manager
from testerkit.api.dialogs.models import DialogResponse
from testerkit.execution._state import set_current_site_name
from testerkit.models.test_config import PromptConfig
from testerkit.prompts import PromptCancelledError
from testerkit.prompts.core import parse_number, select_value
from tests.test_execution.test_sequence_run import DEFAULTS, run_sequence, write_project

pytest_plugins = ["pytester"]

CONFTEST = textwrap.dedent(
    """
    import json
    import pytest
    from testerkit.prompts import PromptCancelledError, set_prompt_handler

    def _handler(config):
        with open("asked.log", "a") as log:
            log.write(config.message + "\\n")
        asked = len(open("asked.log").read().splitlines())
        answer = json.load(open("answers.json"))[asked - 1]
        if answer == "CANCEL":
            raise PromptCancelledError("the operator cancelled")
        return float(answer) if config.prompt_type == "number" else answer

    @pytest.fixture(autouse=True, scope="session")
    def _operator():
        set_prompt_handler(_handler)
        yield
        set_prompt_handler(None)

    @pytest.fixture(autouse=True)
    def power_on(request):
        with open("power.log", "a") as log:
            log.write(request.node.name + "\\n")
    """
)

TESTS = textwrap.dedent(
    """
    def test_ok(context, verify):
        verify("v_rail", 3.3)

    def test_asks(context, prompt):
        prompt("lux")

    def test_asks_text(context, prompt):
        prompt("colour")
    """
)


@pytest.fixture(autouse=True)
def _the_operator_answers(monkeypatch: pytest.MonkeyPatch) -> None:
    """These runs have a handler answering for the operator; the auto-confirm switch is off."""
    monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM", raising=False)


def write(pytester: pytest.Pytester, steps: str, answers: list[Any], *, top: str = "") -> None:
    write_project(pytester, f"{DEFAULTS}{top}\nsteps:\n{steps}", test_src=TESTS)
    (pytester.path / "conftest.py").write_text(CONFTEST)
    (pytester.path / "answers.json").write_text(json.dumps(answers))


def asked(pytester: pytest.Pytester) -> list[str]:
    log = pytester.path / "asked.log"
    return log.read_text().splitlines() if log.exists() else []


def powered(pytester: pytest.Pytester) -> list[str]:
    log = pytester.path / "power.log"
    return log.read_text().split() if log.exists() else []


LUX = (
    "{name: lux, prompt: {message: Read lux, prompt_type: number, unit: V, "
    "limit: {low: 90, high: 110}}}"
)
COLOUR = (
    "{name: colour, prompt: {message: Pick the LED colour, prompt_type: choice, "
    "choices: [red, green], limit: {nominal: green, comparator: EQ}}}"
)


_ID = uuid4()


class TestFourOutcomes:
    def test_no_limit_is_done_and_records_the_answer(self, pytester: pytest.Pytester) -> None:
        write(pytester, '  - {name: lid, prompt: "Close the lid"}', [True])
        result, run, rows = run_sequence(pytester, "--sequence", "buck", want=1)
        result.assert_outcomes(passed=1)
        (row,) = rows
        assert (row.step_name, row.outcome, row.step_type) == ("lid", "done", "prompt")
        assert row.step_target == "Close the lid"
        assert run.outcome == "done"
        assert asked(pytester) == ["Close the lid"]

    def test_a_number_that_meets_its_limit_passes(self, pytester: pytest.Pytester) -> None:
        write(pytester, f"  - {LUX}", [100])
        result, run, rows = run_sequence(pytester, "--sequence", "buck", want=1)
        result.assert_outcomes(passed=1)
        assert rows[0].outcome == "passed"
        assert rows[0].measurement_count == 1
        assert run.outcome == "passed"

    def test_a_number_that_misses_its_limit_fails(self, pytester: pytest.Pytester) -> None:
        write(pytester, f"  - {LUX}", [50])
        result, run, rows = run_sequence(pytester, "--sequence", "buck", want=1)
        result.assert_outcomes(failed=1)
        assert rows[0].outcome == "failed"
        assert rows[0].measurement_count == 1
        assert run.outcome == "failed"

    def test_a_text_answer_is_judged_but_is_not_a_measurement(
        self, pytester: pytest.Pytester
    ) -> None:
        write(pytester, f"  - {COLOUR}", ["green"])
        _, _, rows = run_sequence(pytester, "--sequence", "buck", want=1)
        assert rows[0].outcome == "passed"
        assert not rows[0].measurement_count

    def test_a_wrong_text_answer_fails(self, pytester: pytest.Pytester) -> None:
        write(pytester, f"  - {COLOUR}", ["red"])
        result, _, rows = run_sequence(pytester, "--sequence", "buck", want=1)
        result.assert_outcomes(failed=1)
        assert rows[0].outcome == "failed"

    def test_a_cancelled_prompt_terminates_the_run_and_starts_nothing_else(
        self, pytester: pytest.Pytester
    ) -> None:
        write(
            pytester,
            f"  - {LUX}\n  - {{name: rail, test: tests/test_rail.py::test_ok}}",
            ["CANCEL"],
        )
        _, run, rows = run_sequence(pytester, "--sequence", "buck", want=1)
        assert rows[0].step_name == "lux"
        assert rows[0].outcome == "terminated"
        assert run.outcome == "terminated"
        assert "rail" not in powered(pytester)


class TestRecordedStep:
    def test_the_answer_is_a_typed_output_on_the_step(self, pytester: pytest.Pytester) -> None:
        write(pytester, f"  - {LUX}", [100])
        _, _, rows = run_sequence(pytester, "--sequence", "buck", want=1)
        assert rows[0].outputs == {"lux": 100.0}

    def test_a_text_answer_is_an_output_too(self, pytester: pytest.Pytester) -> None:
        write(pytester, f"  - {COLOUR}", ["green"])
        _, _, rows = run_sequence(pytester, "--sequence", "buck", want=1)
        assert rows[0].outputs == {"colour": "green"}

    def test_placeholders_fill_from_the_steps_params(self, pytester: pytest.Pytester) -> None:
        write(
            pytester,
            "  - {name: probe, prompt: 'Probe the {rail} rail', params: {rail: 3V3}}",
            [True],
        )
        _, _, rows = run_sequence(pytester, "--sequence", "buck", want=1)
        assert asked(pytester) == ["Probe the 3V3 rail"]
        # The step is recorded under the message as written.
        assert rows[0].step_target == "Probe the {rail} rail"


class TestSweeps:
    def test_each_vector_asks_and_is_a_vector_row(self, pytester: pytest.Pytester) -> None:
        write(
            pytester,
            "  - name: probe\n    prompt: 'Probe at {load} A'\n    sweeps:\n      - load: [1, 2]\n",
            [True, True],
        )
        _, run, rows = run_sequence(pytester, "--sequence", "buck", want=1)
        assert asked(pytester) == ["Probe at 1 A", "Probe at 2 A"]
        assert run.outcome == "done"
        assert {r.step_type for r in rows} == {"prompt"}
        assert run.run_id is not None
        with StepsQuery() as steps:
            vectors = steps.list_vectors_for_run(run.run_id)
        assert [v.inputs.get("load") for v in vectors if v.step_name == "probe"] == [1, 2]


class TestAskedFromATest:
    def test_a_judged_number_prompt_in_a_test_is_a_measurement_that_passes(
        self, pytester: pytest.Pytester
    ) -> None:
        write(
            pytester,
            "  - name: look\n    test: tests/test_rail.py::test_asks\n"
            "    prompts:\n      lux: {message: Read lux, prompt_type: number, unit: V,"
            " limit: {low: 90, high: 110}}\n",
            [100],
        )
        result, _, rows = run_sequence(pytester, "--sequence", "buck", want=1)
        result.assert_outcomes(passed=1)
        assert (rows[0].outcome, rows[0].measurement_count) == ("passed", 1)

    def test_a_miss_fails_the_test(self, pytester: pytest.Pytester) -> None:
        write(
            pytester,
            "  - name: look\n    test: tests/test_rail.py::test_asks\n"
            "    prompts:\n      lux: {message: Read lux, prompt_type: number, unit: V,"
            " limit: {low: 90, high: 110}}\n",
            [50],
        )
        result, _, rows = run_sequence(pytester, "--sequence", "buck", want=1)
        result.assert_outcomes(failed=1)
        assert rows[0].outcome == "failed"

    def test_a_wrong_text_answer_fails_the_test(self, pytester: pytest.Pytester) -> None:
        write(
            pytester,
            "  - name: look\n    test: tests/test_rail.py::test_asks_text\n"
            "    prompts:\n      colour: {message: Colour, prompt_type: choice,"
            " choices: [red, green], limit: {nominal: green}}\n",
            ["red"],
        )
        result, _, _ = run_sequence(pytester, "--sequence", "buck", want=1)
        result.assert_outcomes(failed=1)

    def test_a_cancel_in_a_test_terminates_the_run(self, pytester: pytest.Pytester) -> None:
        write(
            pytester,
            "  - name: look\n    test: tests/test_rail.py::test_asks\n"
            "    prompts:\n      lux: {message: Read lux, prompt_type: number}\n"
            "  - {name: rail, test: tests/test_rail.py::test_ok}\n",
            ["CANCEL"],
        )
        _, run, rows = run_sequence(pytester, "--sequence", "buck", want=1)
        assert rows[0].outcome == "terminated"
        assert run.outcome == "terminated"
        assert "rail" not in powered(pytester)


class TestNumberPrompt:
    def test_a_number_answer_is_a_float(self) -> None:
        config = PromptConfig(message="m", prompt_type="number")
        assert select_value(config, value=" 12.5 ") == 12.5

    def test_not_a_number_says_so(self) -> None:
        with pytest.raises(ValueError, match="needs a number; got 'abc'"):
            parse_number("abc")


class TestDialogBridge:
    @staticmethod
    def _fake_manager(monkeypatch: pytest.MonkeyPatch, response: DialogResponse) -> list[Any]:
        seen: list[Any] = []
        # With auto-confirm on no dialog is shown; these tests are about the dialog.
        monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM", raising=False)

        class Fake:
            async def input(self, message: str, title: str, **kwargs: Any) -> DialogResponse:
                seen.append(("input", message, {"title": title, **kwargs}))
                return response

            async def confirm(self, message: str, title: str, **kwargs: Any) -> DialogResponse:
                seen.append(("confirm", message, {"title": title, **kwargs}))
                return response

        monkeypatch.setattr(dialog_manager, "get_dialog_manager", lambda _url=None: Fake())
        return seen

    def test_a_number_prompt_is_an_input_dialog_and_answers_a_float(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        seen = self._fake_manager(monkeypatch, DialogResponse(dialog_id=_ID, value="12.5"))
        config = PromptConfig(message="Read lux", prompt_type="number")
        assert dialog_manager._dispatch_prompt(config, None) == 12.5
        assert seen[0][0] == "input"

    def test_each_sites_dialog_is_titled_with_the_site(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        seen = self._fake_manager(monkeypatch, DialogResponse(dialog_id=_ID, confirmed=True))
        set_current_site_name("B")
        try:
            dialog_manager._dispatch_prompt(PromptConfig(message="Close the lid"), None)
        finally:
            set_current_site_name(None)
        assert seen[0][2]["title"] == "Site B"

    @pytest.mark.parametrize("cancelled", [True, False])
    def test_a_cancel_or_timeout_is_a_cancelled_prompt(
        self, monkeypatch: pytest.MonkeyPatch, cancelled: bool
    ) -> None:
        response = DialogResponse(dialog_id=_ID, cancelled=cancelled, timed_out=not cancelled)
        self._fake_manager(monkeypatch, response)
        with pytest.raises(PromptCancelledError):
            dialog_manager._dispatch_prompt(PromptConfig(message="m"), None)
