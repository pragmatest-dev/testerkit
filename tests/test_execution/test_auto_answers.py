"""CI stand-in answers (``--auto-confirm`` / ``TESTERKIT_AUTO_CONFIRM``).

With the switch on, a confirm is pressed Continue and any other prompt answers with its
stand-in: ``auto_answer`` on a prompt step, ``auto_answers`` on a test step (or the
``testerkit_auto_answers`` marker). The answer is recorded and judged like a real one; a
prompt with no stand-in is an error naming the step; with the switch off the operator is
asked and stand-ins are ignored.
"""

from __future__ import annotations

import textwrap
from types import SimpleNamespace
from typing import Any

import pytest

from testerkit.api.dialogs.manager import _dispatch_prompt
from testerkit.config_errors import ConfigError
from testerkit.execution import _git
from testerkit.execution.profiles import resolve_test_phase
from testerkit.models.test_config import PromptConfig
from testerkit.prompts import ask, set_prompt_handler
from testerkit.pytest_plugin.hooks import auto_answers_used
from tests.test_execution.test_sequence_run import DEFAULTS, run_sequence, write_project

pytest_plugins = ["pytester"]

TESTS = textwrap.dedent(
    """
    import pytest

    def test_asks(context, prompt):
        prompt("lux")

    @pytest.mark.testerkit_prompts(
        lux={"message": "Read lux", "prompt_type": "number", "limit": {"low": 90, "high": 110}}
    )
    @pytest.mark.testerkit_auto_answers(lux=100)
    def test_asks_with_marker(context, prompt):
        prompt("lux")
    """
)

LUX_PROMPT = (
    "{message: Read lux, prompt_type: number, limit: {low: 90, high: 110}}"  # a judged number
)


def write(pytester: pytest.Pytester, steps: str) -> None:
    write_project(pytester, f"{DEFAULTS}\nsteps:\n{steps}", test_src=TESTS)


class TestPromptStep:
    def test_a_stand_in_answers_and_is_judged(self, pytester: pytest.Pytester) -> None:
        write(pytester, f"  - {{name: lux, prompt: {LUX_PROMPT}, auto_answer: 100}}")
        result, _, rows = run_sequence(pytester, "--sequence", "buck", want=1)
        result.assert_outcomes(passed=1)
        assert rows[0].outcome == "passed"

    def test_a_stand_in_that_misses_the_limit_fails(self, pytester: pytest.Pytester) -> None:
        write(pytester, f"  - {{name: lux, prompt: {LUX_PROMPT}, auto_answer: 120}}")
        result, _, rows = run_sequence(pytester, "--sequence", "buck", want=1)
        result.assert_outcomes(failed=1)
        assert rows[0].outcome == "failed"

    def test_no_stand_in_is_a_load_error_naming_the_step(self, pytester: pytest.Pytester) -> None:
        write(pytester, f"  - {{name: lux, prompt: {LUX_PROMPT}}}")
        result = pytester.runpytest_subprocess("--sequence", "buck")
        assert result.ret != 0
        output = "\n".join([*result.stdout.lines, *result.stderr.lines])
        assert "step 'lux'" in output and "has no stand-in answer" in output

    def test_a_confirm_is_pressed_continue_without_a_stand_in(
        self, pytester: pytest.Pytester
    ) -> None:
        write(pytester, '  - {name: lid, prompt: "Close the lid"}')
        result, _, rows = run_sequence(pytester, "--sequence", "buck", want=1)
        result.assert_outcomes(passed=1)
        assert rows[0].outcome == "done"

    def test_a_stand_in_can_be_a_param_of_the_step(self, pytester: pytest.Pytester) -> None:
        write(
            pytester,
            f"  - name: lux\n    prompt: {LUX_PROMPT}\n    params: {{reading: 100}}\n"
            "    auto_answer: {param: reading}",
        )
        result, _, _ = run_sequence(pytester, "--sequence", "buck", want=1)
        result.assert_outcomes(passed=1)

    def test_one_stand_in_answers_every_vector_of_a_swept_prompt(
        self, pytester: pytest.Pytester
    ) -> None:
        write(
            pytester,
            f"  - name: lux\n    prompt: {LUX_PROMPT}\n    sweeps:\n      - vin: [3, 5]\n"
            "    auto_answer: 100",
        )
        result, _, _ = run_sequence(pytester, "--sequence", "buck", want=1)
        result.assert_outcomes(passed=2)


class TestTestStep:
    def test_auto_answers_on_the_step_answer_the_tests_prompt(
        self, pytester: pytest.Pytester
    ) -> None:
        write(
            pytester,
            f"  - name: asks\n    test: tests/test_rail.py::test_asks\n"
            f"    prompts: {{lux: {LUX_PROMPT}}}\n    auto_answers: {{lux: 100}}",
        )
        result, _, _ = run_sequence(pytester, "--sequence", "buck", want=1)
        result.assert_outcomes(passed=1)

    def test_a_test_prompt_with_no_stand_in_is_an_error_naming_the_step(
        self, pytester: pytest.Pytester
    ) -> None:
        write(
            pytester,
            f"  - name: asks\n    test: tests/test_rail.py::test_asks\n"
            f"    prompts: {{lux: {LUX_PROMPT}}}",
        )
        result, _, _ = run_sequence(pytester, "--sequence", "buck", want=1)
        result.stdout.fnmatch_lines(["*step 'asks'*has no stand-in answer*"])

    def test_the_marker_is_the_code_form(self, pytester: pytest.Pytester) -> None:
        write(pytester, "  - {name: marked, test: tests/test_rail.py::test_asks_with_marker}")
        result, _, _ = run_sequence(pytester, "--sequence", "buck", want=1)
        result.assert_outcomes(passed=1)

    def test_the_configs_stand_in_wins_over_the_marker(self, pytester: pytest.Pytester) -> None:
        write(
            pytester,
            "  - name: marked\n    test: tests/test_rail.py::test_asks_with_marker\n"
            "    auto_answers: {lux: 120}",
        )
        result, _, _ = run_sequence(pytester, "--sequence", "buck", want=1)
        result.assert_outcomes(failed=1)

    def test_a_sequence_default_stand_in_reaches_every_step(
        self, pytester: pytest.Pytester
    ) -> None:
        write_project(
            pytester,
            f"{DEFAULTS}\nauto_answers: {{lux: 100}}\nsteps:\n"
            f"  - name: asks\n    test: tests/test_rail.py::test_asks\n"
            f"    prompts: {{lux: {LUX_PROMPT}}}",
            test_src=TESTS,
        )
        result, _, _ = run_sequence(pytester, "--sequence", "buck", want=1)
        result.assert_outcomes(passed=1)


class TestTheSwitch:
    def test_off_the_operator_is_asked_and_stand_ins_are_ignored(
        self, pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM", raising=False)
        write(pytester, f"  - {{name: lux, prompt: {LUX_PROMPT}, auto_answer: 100}}")
        result, _, _ = run_sequence(pytester, "--sequence", "buck", want=1)
        result.assert_outcomes(errors=0, passed=0, failed=1)
        result.stdout.fnmatch_lines(["*stdin is not a tty*"])

    def test_the_flag_turns_it_on(
        self, pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM", raising=False)
        write(pytester, f"  - {{name: lux, prompt: {LUX_PROMPT}, auto_answer: 100}}")
        result, _, _ = run_sequence(pytester, "--sequence", "buck", "--auto-confirm", want=1)
        result.assert_outcomes(passed=1)


class TestTheBridge:
    """The dialog bridge answers a stand-in the way ``ask`` does; no dialog is shown."""

    @pytest.fixture(autouse=True)
    def _bridge(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setenv("TESTERKIT_AUTO_CONFIRM", "confirm")
        set_prompt_handler(lambda config: _dispatch_prompt(config, None))
        yield
        set_prompt_handler(None)

    def test_a_stand_in_comes_back_through_the_handler(self) -> None:
        choice = PromptConfig(message="m", prompt_type="choice", choices=["a", "b"])
        assert ask(choice, stand_in="b") == "b"
        assert ask(PromptConfig(message="m", prompt_type="confirm")) is True

    def test_no_stand_in_is_an_error(self) -> None:
        with pytest.raises(ConfigError, match="no stand-in answer"):
            ask(PromptConfig(message="m", prompt_type="text"))


CLEAN_GIT = textwrap.dedent(
    """
    from testerkit.execution import _git

    _git.is_git_clean = lambda cwd=None: True
    """
)


class TestDevelopmentStampOfARun:
    """A real run: the stamp on the run row follows the switch (git is patched clean)."""

    PROMPT = '  - {name: lid, prompt: "Close the lid"}'

    def phase(self, pytester: pytest.Pytester, *flags: str) -> str | None:
        write(pytester, self.PROMPT)
        (pytester.path / "conftest.py").write_text(CLEAN_GIT)
        _, run, _ = run_sequence(
            pytester, "--sequence", "buck", "--test-phase=production", *flags, want=1
        )
        return run.test_phase

    def test_the_switch_stamps_development(
        self, pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM", raising=False)
        assert self.phase(pytester, "--auto-confirm") == "development"

    def test_without_it_the_requested_phase_stands(
        self, pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM", raising=False)
        write(pytester, self.PROMPT)
        (pytester.path / "conftest.py").write_text(
            CLEAN_GIT
            + "from testerkit.prompts import set_prompt_handler\n"
            + "set_prompt_handler(lambda config: True)\n"
        )
        _, run, _ = run_sequence(pytester, "--sequence", "buck", "--test-phase=production", want=1)
        assert run.test_phase == "production"


class TestDevelopmentStamp:
    def test_a_run_with_automatic_answers_is_development(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(_git, "is_git_clean", lambda: True)
        assert resolve_test_phase("production") == "production"
        assert resolve_test_phase("production", auto_answered=True) == "development"

    @staticmethod
    def _item(prompts: bool) -> Any:
        return SimpleNamespace(
            stash={}, iter_markers=lambda name: iter([object()] if prompts else [])
        )

    def test_it_needs_the_switch_and_a_prompt_in_the_run(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("TESTERKIT_AUTO_CONFIRM", "confirm")
        assert auto_answers_used([self._item(True)])
        assert not auto_answers_used([self._item(False)])
        monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM")
        assert not auto_answers_used([self._item(True)])
