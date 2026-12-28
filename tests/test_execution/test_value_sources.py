"""Who or what gave a saved value (#250, Y280, Y282). No test here starts a process."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

from testerkit.execution._state import SessionInput, set_session_inputs
from testerkit.execution.metadata import build_run_metadata
from testerkit.execution.profiles import (
    install_session_inputs,
    record_required_inputs,
    resolve_required_inputs,
)
from testerkit.execution.site_runner import _resolved_flags, _value_sources_env
from testerkit.execution.value_sources import VALUE_SOURCES_ENV, read_value_sources
from testerkit.models.project import ProjectConfig
from testerkit.models.test_config import PromptConfig
from testerkit.prompts import set_prompt_handler
from testerkit.pytest_plugin.helpers import VALUE_SOURCES_KEY

_PROJECT = ProjectConfig(
    name="p", required_inputs={"cable": PromptConfig(message="Cable?", prompt_type="text")}
)


class _Config:
    """The parts of a pytest config the resolver and the site runner read."""

    def __init__(self, options: dict[str, str] | None = None, stash: Any = None) -> None:
        self._options = options or {}
        self.option = SimpleNamespace(operator=None, uut_lot_number=None)
        self.stash = stash or {}

    def getoption(self, name: str, default: object = None) -> object:
        return self._options.get(name, default)


@pytest.fixture(autouse=True)
def _clean(monkeypatch: pytest.MonkeyPatch):
    for name in ("CI", "TESTERKIT_CABLE", "TESTERKIT_USE_AUTO_ANSWERS", VALUE_SOURCES_ENV):
        monkeypatch.delenv(name, raising=False)
    yield
    set_prompt_handler(None)
    set_session_inputs({})


def _saved_source() -> str:
    """The word the run saves for the resolved cable."""
    run_scope = MagicMock()
    record_required_inputs(run_scope, _PROJECT)
    (call,) = run_scope.record_run_input.call_args_list
    return call.kwargs["source_method"]


def _install(options: dict[str, str] | None = None, **kwargs: Any) -> str:
    install_session_inputs(_PROJECT, _Config(options), **kwargs)
    return _saved_source()


@pytest.mark.parametrize(("ci", "word"), [(None, "operator"), ("0", "operator"), ("1", "config")])
def test_an_option_or_a_variable_is_the_operators_or_in_ci_the_config(
    monkeypatch: pytest.MonkeyPatch, ci: str | None, word: str
) -> None:
    set_prompt_handler(lambda config: "asked")  # never reached: the value is given
    if ci is not None:
        monkeypatch.setenv("CI", ci)
    assert _install({"--cable": "14"}) == word
    monkeypatch.setenv("TESTERKIT_CABLE", "14")
    assert _install() == word


def test_an_answered_prompt_is_the_operators_also_in_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CI", "1")
    set_prompt_handler(lambda config: "14")
    assert _install() == "operator"


def test_an_auto_answer_is_saved_as_auto_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TESTERKIT_USE_AUTO_ANSWERS", "1")
    project = ProjectConfig(name="p", required_inputs={"cable": PromptConfig(message="In?")})
    assert resolve_required_inputs(project, _Config())["cable"].source == "auto_answer"


@pytest.mark.parametrize("word", ["agent", "agent_relayed"])
def test_what_an_agents_launch_sent_keeps_its_word_also_in_ci(
    monkeypatch: pytest.MonkeyPatch, word: Any
) -> None:
    monkeypatch.setenv("CI", "1")
    assert _install({"--cable": "14"}, carried={"cable": word}) == word


def test_what_an_agents_launch_did_not_send_follows_the_other_rules(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TESTERKIT_CABLE", "14")
    assert _install(carried={"uut_serial_number": "agent"}) == "operator"
    monkeypatch.setenv("CI", "1")
    assert _install(carried={"uut_serial_number": "agent"}) == "config"


@pytest.mark.parametrize("word", ["operator", "agent_relayed", "agent", "auto_answer"])
def test_each_of_two_sites_saves_the_word_the_parent_has(
    monkeypatch: pytest.MonkeyPatch, word: Any
) -> None:
    monkeypatch.setenv("CI", "1")  # a site gets a flag: it must not turn into "config"
    set_session_inputs({"cable": SessionInput("14", word)})
    parent = _Config(stash={VALUE_SOURCES_KEY: {"uut_serial_numbers": "agent"}})
    env = _value_sources_env(parent)
    flags = dict(flag.split("=", 1) for flag in _resolved_flags(parent, []))
    for _site in (0, 1):
        monkeypatch.setenv(VALUE_SOURCES_ENV, env[VALUE_SOURCES_ENV])
        carried = read_value_sources()
        assert carried == {"cable": word, "uut_serial_numbers": "agent"}
        set_session_inputs({})
        assert _install(flags, carried=carried) == word


def _identity_source(tmp_path: Path, sent: dict[str, Any], **given: Any) -> str | None:
    meta = build_run_metadata(uut_serial="SN1", project_dir=tmp_path, value_sources=sent, **given)
    return meta["uut_identity_source"]


@pytest.mark.parametrize("word", ["agent", "agent_relayed"])
def test_a_serial_or_part_number_an_agent_sent_is_not_saved_as_entered(
    tmp_path: Path, word: str
) -> None:
    typed = {"uut_serial_entered": True}
    assert _identity_source(tmp_path, {"uut_serial_number": word}, **typed) == word
    assert _identity_source(tmp_path, {"uut_serial_numbers": word}, **typed) == word  # a site
    assert _identity_source(tmp_path, {"uut_part_number": word}, uut_part_number="PN") == word


def test_the_serial_decides_the_one_word_for_both_numbers(tmp_path: Path) -> None:
    both = {"uut_serial_number": "agent_relayed", "uut_part_number": "agent"}
    typed: dict[str, Any] = {"uut_serial_entered": True, "uut_part_number": "PN"}
    assert _identity_source(tmp_path, both, **typed) == "agent_relayed"
    # A person gave the serial number; the agent sent only the part number.
    assert _identity_source(tmp_path, {"uut_part_number": "agent"}, **typed) == "entered"


def test_entered_and_reported_stay_as_they_were(tmp_path: Path) -> None:
    assert _identity_source(tmp_path, {}, uut_serial_entered=True) == "entered"
    assert _identity_source(tmp_path, {}, uut_part_number="PN") == "entered"
    sent = {"uut_serial_number": "agent", "uut_part_number": "agent"}
    assert _identity_source(tmp_path, sent, uut_reported=True, uut_part_number="PN") == "reported"
