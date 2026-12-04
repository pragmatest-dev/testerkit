"""Phase-L3b review fixes: each test is the repro of one finding in the L3b reviews."""

from __future__ import annotations

import os
from typing import Any
from uuid import uuid4

import pytest
from click.testing import CliRunner

from testerkit.analysis.steps_query import StepsQuery
from testerkit.api.dialogs import manager as dialog_manager
from testerkit.api.dialogs.manager import DialogManager
from testerkit.api.dialogs.models import DialogResponse
from testerkit.cli.validate import validate
from testerkit.models.sequence import SequenceConfig
from testerkit.models.test_config import PromptConfig
from testerkit.prompts import ask, set_prompt_handler
from tests.test_execution.test_sequence_calls import BUCK, LIMIT, STOPPING, outcomes, run_all
from tests.test_execution.test_sequence_calls import write as write_calls
from tests.test_execution.test_sequence_prompts import LUX, asked, powered, write
from tests.test_execution.test_sequence_run import run_sequence, write_project

pytest_plugins = ["pytester"]


@pytest.fixture
def operator_answers(monkeypatch: pytest.MonkeyPatch) -> None:
    """A handler answers for the operator: the auto-confirm switch is off."""
    monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM", raising=False)


def error_text(pytester: pytest.Pytester, *args: str) -> str:
    result = pytester.runpytest_subprocess(*args)
    return "\n".join([*result.stdout.lines, *result.stderr.lines])


class TestOutputFromAPromptThatDidNotAnswer:
    """D5 / M2: ``{output:}`` from a prompt that did not answer skips the step."""

    def test_the_taking_step_is_skipped_not_failed(self, pytester: pytest.Pytester) -> None:
        write_calls(
            pytester,
            "steps:\n"
            "  - {name: bad, test: tests/test_rail.py::test_bad}\n"
            "  - name: ask\n    prompt: {message: Read, prompt_type: number}\n"
            "    auto_answer: 1\n    requires: [bad]\n"
            "  - name: take\n    test: tests/test_rail.py::test_at_temp\n"
            "    params: {temp: {output: ask}}\n"
            f"{LIMIT}",
        )
        result, run, rows, _ = run_all(pytester, "--sequence", "buck", want=3)
        assert outcomes(rows) == {"bad": "failed", "ask": "skipped", "take": "skipped"}
        result.assert_outcomes(failed=1, skipped=2)
        assert run.outcome == "failed"


class TestOutputOnlyWhereItWorks:
    """D6 / m2: ``{output:}`` is a whole value of a test step's ``params:``, else a load error."""

    ASK = "  - name: ask\n    prompt: {message: Read, prompt_type: number}\n    auto_answer: 1\n"

    @pytest.mark.parametrize(
        "step",
        [
            "  - name: c\n    sequence: temp_points\n    params: {temp: {output: ask}}\n",
            "  - name: p\n    prompt: 'Set {t}'\n    params: {t: {output: ask}}\n"
            "    auto_answer: 1\n",
            "  - name: t\n    test: tests/test_rail.py::test_at_temp\n"
            "    sweeps:\n      - temp: [{output: ask}]\n",
            "  - name: t\n    test: tests/test_rail.py::test_at_temp\n"
            "    params: {temp: {a: {output: ask}}}\n",
        ],
    )
    def test_output_anywhere_else_is_a_load_error(
        self, pytester: pytest.Pytester, step: str
    ) -> None:
        write_calls(pytester, f"steps:\n{self.ASK}{step}")
        assert "is a whole value of a test step's `params:`" in error_text(
            pytester, "--sequence", "buck"
        )


class TestStandInPrecedence:
    """M4: the function's stand-in beats the module's on the sequence route, as on the bare one."""

    TEST_SRC = (
        "import pytest\n\n"
        "pytestmark = pytest.mark.testerkit_auto_answers(q='from-module')\n\n"
        "@pytest.mark.testerkit_prompts(q={'message': 'Q', 'prompt_type': 'text'})\n"
        "@pytest.mark.testerkit_auto_answers(q='from-function')\n"
        "def test_asks(context, prompt):\n"
        "    open('answer.txt', 'w').write(prompt('q'))\n"
    )
    STEP = (
        "steps:\n  - name: asks\n    test: tests/test_rail.py::test_asks\n"
        "    prompts: {q: {message: Q, prompt_type: text}}\n"
    )

    def test_the_sequence_route(self, pytester: pytest.Pytester) -> None:
        write_project(pytester, self.STEP, test_src=self.TEST_SRC)
        run_sequence(pytester, "--sequence", "buck", "--auto-confirm", want=1)
        assert (pytester.path / "answer.txt").read_text() == "from-function"

    def test_the_bare_route(self, pytester: pytest.Pytester) -> None:
        write_project(pytester, self.STEP, test_src=self.TEST_SRC)
        pytester.runpytest_subprocess("tests/test_rail.py", "--auto-confirm")
        assert (pytester.path / "answer.txt").read_text() == "from-function"


class TestStandInsCheckedAtLoad:
    """M5 / D10 / D16 / G4 / G8: stand-ins are read where they are written."""

    NUMBER = "prompt: {message: Read, prompt_type: number}"

    def test_a_sequence_param_is_a_stand_in(self, pytester: pytest.Pytester) -> None:
        write_calls(
            pytester,
            f"params: {{expected: 100}}\nsteps:\n  - name: ask\n    {self.NUMBER}\n"
            "    auto_answer: {param: expected}\n",
        )
        result, _, rows, _ = run_all(pytester, "--sequence", "buck", want=1)
        result.assert_outcomes(passed=1)
        assert rows[0].outputs == {"ask": 100.0}

    def test_a_sequence_param_stand_in_needs_no_switch(self, pytester: pytest.Pytester) -> None:
        write_calls(
            pytester,
            f"params: {{expected: 100}}\nsteps:\n  - name: ask\n    {self.NUMBER}\n"
            "    auto_answer: {param: expected}\n",
        )
        result = pytester.runpytest_subprocess("--sequence", "buck", "--collect-only", "-q")
        assert result.ret == 0

    def test_a_test_steps_stand_in_takes_only_its_own_params(
        self, pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        write_project(
            pytester,
            "params: {expected: 'from-seq'}\n"
            + TestStandInPrecedence.STEP.replace(
                "    prompts:", "    auto_answers: {q: {param: expected}}\n    prompts:"
            ),
            test_src=TestStandInPrecedence.TEST_SRC.replace("q='from-function'", "q='x'"),
        )
        monkeypatch.chdir(pytester.path)
        out = CliRunner().invoke(validate, ["sequences/buck.yaml"]).output
        assert "expected" in out and "OK" not in out
        text = error_text(pytester, "--sequence", "buck", "--collect-only", "-q")
        assert "expected" in text and "steps.asks" in text

    def test_an_unknown_param_is_a_load_error(self, pytester: pytest.Pytester) -> None:
        write_calls(
            pytester,
            f"steps:\n  - name: ask\n    {self.NUMBER}\n    auto_answer: {{param: nope}}\n",
        )
        assert "`{param: nope}` is not a declared param" in error_text(
            pytester, "--sequence", "buck"
        )

    def test_a_non_number_for_a_number_prompt_is_a_load_error(
        self, pytester: pytest.Pytester
    ) -> None:
        write_calls(pytester, f"steps:\n  - name: ask\n    {self.NUMBER}\n    auto_answer: abc\n")
        assert "is not a number" in error_text(pytester, "--sequence", "buck")

    def test_a_choice_prompt_needs_choices(self, pytester: pytest.Pytester) -> None:
        write_calls(
            pytester,
            "steps:\n  - name: ask\n    prompt: {message: Pick, prompt_type: choice}\n"
            "    auto_answer: a\n",
        )
        assert "nothing to choose from" in error_text(pytester, "--sequence", "buck")

    def test_a_sequence_level_stand_in_naming_no_prompt_is_a_load_error(
        self, pytester: pytest.Pytester
    ) -> None:
        write_calls(
            pytester,
            f"auto_answers: {{typo_name: 1}}\nsteps:\n  - name: ask\n    {self.NUMBER}\n"
            "    auto_answer: 1\n",
        )
        assert "`auto_answers` names `typo_name`" in error_text(pytester, "--sequence", "buck")

    def test_a_sequence_level_stand_in_answers_a_prompt_step(
        self, pytester: pytest.Pytester
    ) -> None:
        write_calls(
            pytester,
            f"auto_answers: {{ask: 7}}\nsteps:\n  - name: ask\n    {self.NUMBER}\n",
        )
        result, _, rows, _ = run_all(pytester, "--sequence", "buck", want=1)
        result.assert_outcomes(passed=1)
        assert rows[0].outputs == {"ask": 7.0}

    def test_a_prompt_step_with_no_stand_in_is_a_load_error_when_the_switch_is_on(
        self, pytester: pytest.Pytester
    ) -> None:
        write_calls(pytester, f"steps:\n  - name: ask\n    {self.NUMBER}\n")
        text = error_text(pytester, "--sequence", "buck", "--auto-confirm")
        assert "step 'ask'" in text and "no stand-in answer" in text


class TestValidateCoversPromptAndCallSteps:
    """m4 / D16: ``testerkit validate`` checks prompt and call steps."""

    def test_a_bad_stand_in_param_is_reported(
        self, pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        write_calls(
            pytester,
            "steps:\n  - name: ask\n    prompt: {message: Read, prompt_type: number}\n"
            "    auto_answer: {param: nope}\n",
        )
        monkeypatch.chdir(pytester.path)
        out = CliRunner().invoke(validate, ["sequences/buck.yaml"]).output
        assert "nope" in out and "OK" not in out

    def test_a_call_with_an_unresolved_param_is_reported(
        self, pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        write_calls(
            pytester,
            "steps:\n  - name: temp_points\n    sequence: temp_points\n"
            "    params: {temp: {param: nope}}\n",
        )
        monkeypatch.chdir(pytester.path)
        out = CliRunner().invoke(validate, ["sequences/buck.yaml"]).output
        assert "nope" in out and "OK" not in out


class TestTheCallsGroupRowSitsAtItsLevel:
    """D4: a call's group row has its own position at its level; the tree nests its steps."""

    def test_the_tree_shows_the_called_steps_under_the_group(
        self, pytester: pytest.Pytester
    ) -> None:
        write_calls(pytester, BUCK)
        _, run, rows, _ = run_all(pytester, "--sequence", "buck", want=5)
        assert run.run_id is not None
        by_path = {r.step_path: r for r in rows if r.step_path in {"lid", "rail", "temp_points"}}
        # Each step at the top level has its own index, in file order.
        top = [by_path[name].step_index or 0 for name in ("lid", "rail", "temp_points")]
        assert top == sorted(set(top))
        with StepsQuery() as steps:
            roots = steps.tree_for_run(run.run_id)
        assert [node.step.step_path for node in roots] == [
            "lid",
            "chamber_actual",
            "rail",
            "temp_points",
        ]
        group = roots[-1]
        assert [child.step.step_path for child in group.children] == ["temp_points/rail"] * 3


class TestSchemaAcceptsTheOneLinePrompt:
    """M6: the JSON Schema of a prompt allows the bare message string."""

    def test_a_prompt_is_a_string_or_an_object(self) -> None:
        prompt = SequenceConfig.model_json_schema()["$defs"]["PromptConfig"]
        assert {"type": "string"} in prompt["anyOf"]
        assert any(option.get("type") == "object" for option in prompt["anyOf"])


class TestSwitchRestored:
    """m1: ``--auto-confirm`` leaves ``os.environ`` as it found it."""

    def test_an_in_process_run_restores_the_variable(
        self, pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM", raising=False)
        write_project(pytester, "steps: []\n")
        pytester.runpytest_inprocess("--auto-confirm", "tests/test_rail.py")
        assert "TESTERKIT_AUTO_CONFIRM" not in os.environ


class TestMistypedNumberInTheDialog:
    """G9: a mistyped number in the operator dialog asks again, as the terminal does."""

    def test_the_dialog_is_asked_again(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM", raising=False)
        typed = iter(["abc", "12.5"])
        asked_times: list[str] = []

        class Fake:
            async def input(self, message: str, title: str, **kwargs: Any) -> DialogResponse:
                asked_times.append(message)
                return DialogResponse(dialog_id=uuid4(), value=next(typed))

        monkeypatch.setattr(dialog_manager, "get_dialog_manager", lambda _url=None: Fake())
        config = PromptConfig(message="Read lux", prompt_type="number")
        assert dialog_manager._dispatch_prompt(config, None) == 12.5
        assert len(asked_times) == 2


class TestAutoAnswerEmitsDialogEvents:
    """m5: the auto path goes through the manager, so the dialog events are recorded."""

    def test_opened_and_responded_are_emitted(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("TESTERKIT_AUTO_CONFIRM", "confirm")
        manager = DialogManager()
        opened: list[Any] = []
        responded: list[Any] = []
        monkeypatch.setattr(dialog_manager, "get_dialog_manager", lambda _url=None: manager)
        monkeypatch.setattr(manager, "_emit_dialog_opened", opened.append)
        monkeypatch.setattr(
            manager, "_emit_dialog_responded", lambda d, r, t, **_: responded.append(r)
        )
        set_prompt_handler(lambda config: dialog_manager._dispatch_prompt(config, None))
        try:
            answer = ask(PromptConfig(message="Read", prompt_type="number"), 5)
        finally:
            set_prompt_handler(None)
        assert answer == 5.0
        assert len(opened) == 1 and len(responded) == 1


class TestNarrowedPromptStep:
    """D11 / m3: a prompt step that does not run is still a prompt row."""

    def test_k_narrows_a_prompt_step_away(self, pytester: pytest.Pytester) -> None:
        write_calls(
            pytester,
            f"{LIMIT}steps:\n  - {{name: lid, prompt: Close the lid}}\n"
            "  - {name: ok, test: tests/test_rail.py::test_ok}\n",
        )
        _, _, rows, _ = run_all(pytester, "--sequence", "buck", "-k", "ok", want=2)
        lid = next(r for r in rows if r.step_name == "lid")
        assert (lid.step_type, lid.outcome) == ("prompt", "skipped")


class TestNarrowingPullsInARequiredCall:
    """D3: ``-k`` on a step that requires a call runs the call whole."""

    def test_k_runs_the_required_call(self, pytester: pytest.Pytester) -> None:
        write_calls(
            pytester,
            f"{LIMIT}steps:\n  - {{name: temp_points, sequence: temp_points}}\n"
            "  - {name: last, test: tests/test_rail.py::test_ok, requires: [temp_points]}\n",
        )
        result, _, rows, _ = run_all(pytester, "--sequence", "buck", "-k", "last", want=3)
        assert outcomes(rows) == {
            "temp_points": "passed",
            "temp_points/rail": "passed",
            "last": "passed",
        }
        result.assert_outcomes(passed=2)


class TestOnFailOfACall:
    """D2 / G1(3): the caller's sequence default reaches a call; the call beats the callee's."""

    def test_a_sequence_level_stop_ends_the_run_when_a_call_fails(
        self, pytester: pytest.Pytester
    ) -> None:
        write_calls(
            pytester,
            "on_fail: stop\n"
            "steps:\n  - {name: temp_points, sequence: temp_points}\n"
            "  - {name: after, test: tests/test_rail.py::test_ok}\n"
            "limits: {v_rail: {low: 3.2, high: 3.4, unit: V}}\n",
            STOPPING.replace(", on_fail: stop", ""),
        )
        _, run, rows, _ = run_all(pytester, "--sequence", "buck", want=4)
        assert outcomes(rows)["after"] is None
        assert run.outcome == "failed"

    def test_the_callees_own_default_beats_the_calling_step(
        self, pytester: pytest.Pytester
    ) -> None:
        callee = "on_fail: stop\n" + STOPPING.replace(", on_fail: stop", "")
        write_calls(
            pytester,
            "limits: {v_rail: {low: 3.2, high: 3.4, unit: V}}\n"
            "steps:\n  - {name: temp_points, sequence: temp_points, on_fail: continue}\n"
            "  - {name: after, test: tests/test_rail.py::test_ok}\n",
            callee,
        )
        _, _, rows, _ = run_all(pytester, "--sequence", "buck", want=4)
        # Inside the callee only its own default decides (Y187): `stop` ends the callee, and
        # the call's `continue` carries the caller on.
        assert outcomes(rows)["temp_points/b"] is None
        assert outcomes(rows)["after"] == "passed"


@pytest.mark.usefixtures("operator_answers")
class TestCancelIsNeverRetried:
    """D1 / M3: an operator Stop at a prompt is not re-asked by ``retry:``."""

    def test_a_cancel_inside_a_retried_step_asks_once(self, pytester: pytest.Pytester) -> None:
        write(
            pytester,
            "  - {name: asks, test: tests/test_rail.py::test_asks, retry: {max_retries: 2}, "
            "prompts: {lux: {message: Read lux, prompt_type: number}}}",
            ["CANCEL"],
        )
        _, run, rows = run_sequence(pytester, "--sequence", "buck", want=1)
        assert asked(pytester) == ["Read lux"]
        assert powered(pytester) == ["asks"]
        assert run.outcome == "terminated"
        assert [row.step_retry for row in rows] == [0]


class TestJudgedOnce:
    """D9: a prompt's ``limit:`` and a ``limits:`` entry of the same name, across layers."""

    def test_sequence_prompts_and_a_steps_limits_are_rejected(
        self, pytester: pytest.Pytester
    ) -> None:
        write(
            pytester,
            "  - {name: asks, test: tests/test_rail.py::test_asks, "
            "limits: {lux: {low: 5, high: 6}}}",
            [100],
            top="prompts: {lux: {message: Read lux, prompt_type: number, "
            "limit: {low: 1, high: 2}}}\n",
        )
        result = pytester.runpytest_subprocess("--sequence", "buck")
        assert result.ret != 0
        result.stdout.fnmatch_lines(["*judge `lux` in one place*"])

    def test_markers_on_one_test_are_rejected(self, pytester: pytest.Pytester) -> None:
        write(pytester, "  - {name: ok, test: tests/test_rail.py::test_ok}", [])
        (pytester.path / "tests" / "test_marked.py").write_text(
            "import pytest\n\n"
            "@pytest.mark.testerkit_prompts(lux={'message': 'Read lux', 'prompt_type': 'number',"
            " 'limit': {'low': 1, 'high': 2}})\n"
            "@pytest.mark.testerkit_limits(lux={'low': 5, 'high': 6})\n"
            "def test_marked(context, prompt):\n"
            "    prompt('lux')\n"
        )
        result = pytester.runpytest_subprocess("tests/test_marked.py")
        assert result.ret != 0
        result.stderr.fnmatch_lines(["*judge `lux` in one place*"])

    def test_a_marker_prompt_limit_and_a_sequence_limit_are_a_config_error(
        self, pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        write_project(
            pytester,
            "limits: {lux: {low: 5, high: 6}}\n"
            "steps:\n  - {name: asks, test: tests/test_rail.py::test_asks}\n",
            test_src=(
                "import pytest\n\n"
                "@pytest.mark.testerkit_prompts(lux={'message': 'Read lux',"
                " 'prompt_type': 'number', 'limit': {'low': 1, 'high': 2}})\n"
                "def test_asks(context, prompt):\n"
                "    prompt('lux')\n"
            ),
        )
        text = error_text(pytester, "--sequence", "buck", "--collect-only", "-q")
        assert "judge `lux` in one place" in text and "steps.asks" in text
        assert "ValidationError" not in text
        monkeypatch.chdir(pytester.path)
        out = CliRunner().invoke(validate, ["sequences/buck.yaml"]).output
        assert "judge `lux` in one place" in out and "OK" not in out


@pytest.mark.usefixtures("operator_answers")
class TestTestAskedAnswersAreRecorded:
    """D7: an answer to a prompt a test asks is a typed output of its step."""

    def test_an_unjudged_answer_is_an_output(self, pytester: pytest.Pytester) -> None:
        write(
            pytester,
            "  - name: look\n    test: tests/test_rail.py::test_asks\n"
            "    prompts:\n      lux: {message: Read lux, prompt_type: number}\n",
            [100],
        )
        _, _, rows = run_sequence(pytester, "--sequence", "buck", want=1)
        assert rows[0].outputs == {"lux": 100.0}


@pytest.mark.usefixtures("operator_answers")
class TestPromptJudging:
    """D8 / M1: a limit that cannot judge the answer is a load error; an int answer is judged."""

    @pytest.mark.parametrize(
        "prompt",
        [
            {"message": "m", "prompt_type": "text", "limit": {"low": 1, "high": 5}},
            {"message": "m", "prompt_type": "choice", "choices": ["a"], "limit": {"low": 1}},
            {"message": "m", "prompt_type": "confirm", "limit": {"low": 1, "high": 5}},
            {"message": "m", "limit": {"nominal": "ok"}},
        ],
    )
    def test_a_limit_that_cannot_judge_the_answer_is_rejected(self, prompt: dict) -> None:
        with pytest.raises(ValueError, match="limit"):
            PromptConfig.model_validate(prompt)

    def test_a_text_nominal_still_judges_a_text_prompt(self) -> None:
        PromptConfig.model_validate(
            {"message": "m", "prompt_type": "text", "limit": {"nominal": "ok"}}
        )

    def test_an_int_answer_to_a_number_prompt_is_judged(self, pytester: pytest.Pytester) -> None:
        write(pytester, f"  - {LUX}", [100])
        (pytester.path / "conftest.py").write_text(
            (pytester.path / "conftest.py")
            .read_text()
            .replace("float(answer)", "int(float(answer))")
        )
        result, _, rows = run_sequence(pytester, "--sequence", "buck", want=1)
        assert rows[0].outcome == "passed"
        assert rows[0].measurement_count == 1
        result.assert_outcomes(passed=1)

    def test_an_int_answer_outside_the_limit_fails(self, pytester: pytest.Pytester) -> None:
        write(pytester, f"  - {LUX}", [50])
        (pytester.path / "conftest.py").write_text(
            (pytester.path / "conftest.py")
            .read_text()
            .replace("float(answer)", "int(float(answer))")
        )
        result, _, rows = run_sequence(pytester, "--sequence", "buck", want=1)
        assert rows[0].outcome == "failed"
        result.assert_outcomes(failed=1)


class TestBridgeDialogCarriesTheRunId:
    """A prompt raised through the bridge is findable by its run: /live and the sidebar count."""

    def test_pending_dialog_and_sidebar_count_see_the_run(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import threading
        import time
        from types import SimpleNamespace

        from testerkit.ui.shared import layout

        monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM", raising=False)
        run_id = str(uuid4())
        scope = SimpleNamespace(test_run=SimpleNamespace(id=run_id), event_log=None)
        manager = DialogManager()
        monkeypatch.setattr(dialog_manager, "get_dialog_manager", lambda _url=None: manager)
        monkeypatch.setattr(layout, "get_dialog_manager", lambda: manager)
        monkeypatch.setattr(dialog_manager, "get_current_run_scope", lambda: scope)
        result: list[Any] = []
        config = PromptConfig(message="Ready?", prompt_type="confirm")
        worker = threading.Thread(
            target=lambda: result.append(dialog_manager._dispatch_prompt(config, None)),
            daemon=True,
        )
        worker.start()
        try:
            deadline = time.monotonic() + 5
            dialog = None
            while dialog is None and time.monotonic() < deadline:
                dialog = manager.get_pending_dialog(run_id)
                time.sleep(0.01)
            assert dialog is not None
            assert layout.get_dialog_counts_by_run() == {run_id: 1}
        finally:
            for pending in manager.get_pending_dialogs():
                manager.respond(pending.id, DialogResponse(dialog_id=pending.id, confirmed=True))
            worker.join(5)

    def test_session_start_prompt_carries_the_launched_run_id(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A launched run's session-start prompt (before the run exists) shows on its /live page."""
        import threading
        import time

        monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM", raising=False)
        run_id = str(uuid4())
        monkeypatch.setenv("_TESTERKIT_RUN_ID", run_id)
        manager = DialogManager()
        monkeypatch.setattr(dialog_manager, "get_dialog_manager", lambda _url=None: manager)
        monkeypatch.setattr(dialog_manager, "get_current_run_scope", lambda: None)
        config = PromptConfig(message="Scan the lot", prompt_type="text")
        worker = threading.Thread(
            target=lambda: dialog_manager._dispatch_prompt(config, None), daemon=True
        )
        worker.start()
        try:
            deadline = time.monotonic() + 5
            dialog = None
            while dialog is None and time.monotonic() < deadline:
                dialog = manager.get_pending_dialog(run_id)
                time.sleep(0.01)
            assert dialog is not None
        finally:
            for pending in manager.get_pending_dialogs():
                manager.respond(pending.id, DialogResponse(dialog_id=pending.id, value="L1"))
            worker.join(5)
