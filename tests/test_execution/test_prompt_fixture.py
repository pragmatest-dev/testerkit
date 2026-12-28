"""Coverage for the ``prompt`` fixture and the ``testerkit.prompts`` core.

The fixture is purely marker-driven: ``testerkit_prompts`` markers in scope
populate a name-keyed dict; ``prompt(name)`` resolves an entry, and
``prompt()`` works as a shortcut when exactly one entry is in scope.
Routing of the prompt itself goes through :mod:`testerkit.prompts` —
explicit handler → ``TESTERKIT_USE_AUTO_ANSWERS=1`` → tty fallback →
``PromptUnavailableError``.
"""

from __future__ import annotations

import textwrap

import pytest

from testerkit.config_errors import ConfigError
from testerkit.models.test_config import PromptConfig
from testerkit.prompts import (
    PromptUnavailableError,
    ask,
    get_prompt_handler,
    set_prompt_handler,
)
from tests.test_execution.test_sequence_run import write_default_profile

pytest_plugins = ["pytester"]


_INI = textwrap.dedent(
    """
    [pytest]
    addopts = -p no:testerkit -p testerkit.pytest_plugin
    asyncio_default_fixture_loop_scope = function
    """
)


# ---------------------------------------------------------------------------
# testerkit.prompts.ask — routing precedence
# ---------------------------------------------------------------------------


def test_ask_uses_explicit_handler() -> None:
    captured: list[PromptConfig] = []

    def handler(config: PromptConfig) -> str:
        captured.append(config)
        return "from-handler"

    assert get_prompt_handler() is None
    set_prompt_handler(handler)
    try:
        result = ask(PromptConfig(message="go", prompt_type="confirm"))
    finally:
        set_prompt_handler(None)

    assert result == "from-handler"
    assert captured[0].message == "go"


def test_ask_use_auto_answers_via_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TESTERKIT_USE_AUTO_ANSWERS", "1")
    set_prompt_handler(None)

    assert ask(PromptConfig(message="m", prompt_type="confirm")) is True
    choice = PromptConfig(message="m", prompt_type="choice", choices=["a", "b"])
    assert ask(choice, auto_answer="b") == "b"
    assert ask(PromptConfig(message="m", prompt_type="text"), auto_answer="x") == "x"
    assert ask(PromptConfig(message="m", prompt_type="number"), auto_answer=3) == 3.0


def test_ask_use_auto_answers_without_a_stand_in_is_a_config_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The first choice and the empty string are never supplied."""
    monkeypatch.setenv("TESTERKIT_USE_AUTO_ANSWERS", "1")
    set_prompt_handler(None)
    with pytest.raises(ConfigError, match="no auto answer"):
        ask(PromptConfig(message="m", prompt_type="choice", choices=["a", "b"]))
    with pytest.raises(ConfigError, match="no auto answer"):
        ask(PromptConfig(message="m", prompt_type="text"))
    with pytest.raises(ConfigError, match="not one of the prompt's choices"):
        ask(PromptConfig(message="m", prompt_type="choice", choices=["a"]), auto_answer="z")


def test_ask_raises_when_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TESTERKIT_USE_AUTO_ANSWERS", raising=False)
    set_prompt_handler(None)
    # Subprocess pytester ensures stdin is not a tty in this run; in this
    # in-process test we force the same condition by stubbing isatty.
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    monkeypatch.setattr("testerkit.prompts.core.relay_target", lambda _scope: None)  # no session

    with pytest.raises(PromptUnavailableError):
        ask(PromptConfig(message="m", prompt_type="confirm"))


# ---------------------------------------------------------------------------
# prompt fixture — marker resolution
# ---------------------------------------------------------------------------


def test_prompt_fixture_single_entry_implicit_key(pytester: pytest.Pytester) -> None:
    """One marker entry in scope → ``prompt()`` resolves it without a key."""
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import os
            import pytest

            @pytest.fixture(autouse=True)
            def _use_auto_answers(monkeypatch):
                monkeypatch.setenv("TESTERKIT_USE_AUTO_ANSWERS", "1")

            @pytest.mark.testerkit_prompts(only={"message": "go", "prompt_type": "confirm"})
            def test_one(prompt):
                assert prompt() is True
            """
        )
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(passed=1)


def test_prompt_fixture_named_lookup(pytester: pytest.Pytester) -> None:
    """Multi-entry marker: explicit key resolves the right entry per kind."""
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest
            from testerkit.prompts import set_prompt_handler

            @pytest.fixture
            def captured():
                seen = []
                def handler(config):
                    seen.append(config)
                    if config.prompt_type == "choice":
                        return config.choices[0]
                    if config.prompt_type == "text":
                        return "UUT-0042"
                    return True
                set_prompt_handler(handler)
                try:
                    yield seen
                finally:
                    set_prompt_handler(None)

            @pytest.mark.testerkit_prompts(
                op_setup={"message": "Insert UUT", "prompt_type": "confirm"},
                pick={"message": "Pick fixture", "prompt_type": "choice",
                      "choices": ["bench_01", "bench_02"]},
                serial={"message": "Enter serial", "prompt_type": "text"},
            )
            def test_kinds(prompt, captured):
                assert prompt("op_setup") is True
                assert prompt("pick") == "bench_01"
                assert prompt("serial") == "UUT-0042"
                assert [c.message for c in captured] == [
                    "Insert UUT", "Pick fixture", "Enter serial",
                ]
            """
        )
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(passed=1)


def test_prompt_fixture_unknown_key_errors(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest

            @pytest.mark.testerkit_prompts(only={"message": "m", "prompt_type": "confirm"})
            def test_typo(prompt):
                prompt("oonly")
            """
        )
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(["*no such key in testerkit_prompts markers*"])


def test_prompt_fixture_implicit_with_zero_entries_errors(
    pytester: pytest.Pytester,
) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            def test_no_marker(prompt):
                prompt()
            """
        )
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(["*no testerkit_prompts markers are in scope*"])


def test_prompt_fixture_implicit_with_multiple_entries_errors(
    pytester: pytest.Pytester,
) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest

            @pytest.mark.testerkit_prompts(
                a={"message": "a", "prompt_type": "confirm"},
                b={"message": "b", "prompt_type": "confirm"},
            )
            def test_ambiguous(prompt):
                prompt()
            """
        )
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(["*Pass an explicit key*"])


def test_prompt_fixture_profile_yaml(pytester: pytest.Pytester) -> None:
    """``testerkit_prompts`` declared via profile YAML resolves identically."""
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest

            @pytest.fixture(autouse=True)
            def _use_auto_answers(monkeypatch):
                monkeypatch.setenv("TESTERKIT_USE_AUTO_ANSWERS", "1")

            def test_sidecar(prompt):
                assert prompt("setup") is True
            """
        )
    )
    write_default_profile(
        pytester,
        textwrap.dedent(
            """
            steps:
              test_sidecar:
                prompts:
                  setup: {message: "Insert UUT", prompt_type: confirm}
            """
        ),
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(passed=1)


def test_prompt_fixture_uses_the_profile_steps_prompt(
    pytester: pytest.Pytester,
) -> None:
    """A profile ``steps:`` entry's ``prompts:`` supplies the ``prompt`` fixture's prompt."""
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest
            from testerkit.prompts import set_prompt_handler

            @pytest.fixture
            def captured():
                seen = []
                def handler(config):
                    seen.append(config.message)
                    return True
                set_prompt_handler(handler)
                try:
                    yield seen
                finally:
                    set_prompt_handler(None)

            def test_one(prompt, captured):
                prompt("setup")
                assert captured == ["per-test message"]
            """
        )
    )
    write_default_profile(
        pytester,
        textwrap.dedent(
            """
            steps:
              test_one:
                prompts:
                  setup: {message: "per-test message", prompt_type: confirm}
            """
        ),
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(passed=1)


def test_missing_auto_answer_reports_config_error_without_traceback(
    pytester: pytest.Pytester,
) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(
        """
        import pytest

        @pytest.mark.testerkit_prompts(
            which={"message": "Which?", "prompt_type": "choice", "choices": ["a", "b"]}
        )
        def test_q(prompt):
            prompt("which")
        """
    )
    result = pytester.runpytest("-q", "--use-auto-answers")
    result.assert_outcomes(failed=1)
    output = result.stdout.str()
    assert "prompt 'Which?' has no auto answer" in output
    assert "auto_answers:" in output
    assert "prompts/core.py" not in output
    assert "Traceback" not in output
    assert "During handling" not in output


@pytest.mark.parametrize(
    ("asked", "message"),
    [
        ('"lid"', "nothing would answer it"),  # CI is set, and the prompt has no timeout
        ('"door"', "no such key in testerkit_prompts"),
        ("", "Pass an explicit key"),
    ],
)
def test_a_prompt_that_cannot_be_asked_shows_no_testerkit_code(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, asked: str, message: str
) -> None:
    monkeypatch.setenv("CI", "true")
    monkeypatch.delenv("TESTERKIT_USE_AUTO_ANSWERS", raising=False)
    pytester.makeini(_INI)
    pytester.makepyfile(
        f"""
        import pytest

        @pytest.mark.testerkit_prompts(lid={{"message": "Closed?"}}, led={{"message": "Green?"}})
        def test_c(prompt):
            prompt({asked})
        """
    )
    output = pytester.runpytest("-q").stdout.str()
    assert message in output
    assert f"prompt({asked})" in output  # the line of the test
    assert "testerkit/prompts/" not in output and "pytest_plugin/" not in output, output


def test_a_prompt_that_cannot_be_asked_keeps_the_error_before_it(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CI", "true")
    monkeypatch.delenv("TESTERKIT_USE_AUTO_ANSWERS", raising=False)
    pytester.makeini(_INI)
    pytester.makepyfile(
        """
        import pytest

        @pytest.mark.testerkit_prompts(lid={"message": "Closed?"})
        def test_c(prompt):
            try:
                raise OSError("DMM lost")
            except OSError:
                prompt("lid")
        """
    )
    output = pytester.runpytest("-q").stdout.str()
    assert "DMM lost" in output and "nothing would answer it" in output
    assert "testerkit/prompts/" not in output and "pytest_plugin/" not in output, output


def test_a_prompt_handler_that_cannot_ask_shows_its_own_code_and_cause(
    pytester: pytest.Pytester,
) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(
        """
        import pytest
        from testerkit.prompts import PromptUnavailableError, set_prompt_handler

        def ask_tablet(config):
            try:
                raise OSError("no wifi")
            except OSError as exc:
                raise PromptUnavailableError("tablet offline") from exc

        @pytest.mark.testerkit_prompts(lid={"message": "Closed?"})
        def test_c(prompt):
            set_prompt_handler(ask_tablet)
            try:
                prompt("lid")
            finally:
                set_prompt_handler(None)
        """
    )
    output = pytester.runpytest("-q").stdout.str()
    assert "no wifi" in output and "tablet offline" in output
    assert "def ask_tablet" in output
    assert "testerkit/prompts/" not in output and "pytest_plugin/" not in output, output


@pytest.mark.parametrize(
    ("answer", "message"),
    [('{"param": "nope"}', "which is not a param here"), ('"abc"', "'abc' is not a number")],
)
def test_a_wrong_auto_answer_shows_no_testerkit_code(
    pytester: pytest.Pytester, answer: str, message: str
) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(
        f"""
        import pytest

        @pytest.mark.testerkit_prompts(temp={{"message": "Temp?", "prompt_type": "number"}})
        @pytest.mark.testerkit_auto_answers(temp={answer})
        def test_c(prompt):
            prompt("temp")
        """
    )
    output = pytester.runpytest("-q", "--use-auto-answers").stdout.str()
    assert message in output
    assert "testerkit/prompts/" not in output and "pytest_plugin/" not in output, output
