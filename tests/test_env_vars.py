"""Every yes/no environment variable takes the same words, and any other word is an error."""

from __future__ import annotations

import os
from collections.abc import Callable

import click
import pytest

from testerkit.cli._time import utc_from_variable
from testerkit.config_errors import ConfigError
from testerkit.env_vars import check_yes_no_variables, read_yes_or_no
from testerkit.execution.profiles import mock_instruments_default
from testerkit.models.project import ProjectConfig
from testerkit.prompts.core import auto_answers_mode_of

# Each variable through what reads it.
_READERS: dict[str, Callable[[], bool]] = {
    "TESTERKIT_MOCK_INSTRUMENTS": lambda: mock_instruments_default(None, ProjectConfig(name="p")),
    "TESTERKIT_CHANNELS_SYNC_PUSH": lambda: bool(read_yes_or_no("TESTERKIT_CHANNELS_SYNC_PUSH")),
    "TESTERKIT_UTC": lambda: utc_from_variable(),
    "TESTERKIT_USE_AUTO_ANSWERS": lambda: (
        auto_answers_mode_of(os.environ["TESTERKIT_USE_AUTO_ANSWERS"]) == "on"
    ),
}


@pytest.mark.parametrize("name", _READERS)
def test_every_word_means_the_same_for_each_variable(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    said = {}
    for word in ("1", "true", "YES", " On ", "0", "False", "no", "off", ""):
        monkeypatch.setenv(name, word)
        said[word] = _READERS[name]()

    assert [word for word, yes in said.items() if yes] == ["1", "true", "YES", " On "]


@pytest.mark.parametrize(
    "name", ["TESTERKIT_MOCK_INSTRUMENTS", "TESTERKIT_CHANNELS_SYNC_PUSH", "TESTERKIT_UTC"]
)
def test_another_word_is_an_error_that_names_the_variable(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(name, "y")

    with pytest.raises((ConfigError, click.UsageError), match=name):
        _READERS[name]()


def test_a_run_checks_its_variables_before_it_starts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TESTERKIT_CHANNELS_SYNC_PUSH", "ture")

    with pytest.raises(ConfigError, match="TESTERKIT_CHANNELS_SYNC_PUSH: 'ture'"):
        check_yes_no_variables()
