"""Who or what gave a saved value (Y280), and the carrier that takes it between processes.

A value given to a run as an option looks the same whoever typed it. A launch by an agent, and a
run with several sites that starts its site processes, say who gave each value through
:data:`VALUE_SOURCES_ENV`, by the value's name.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Literal

from pydantic import TypeAdapter

#: The words a saved value's source is one of.
SourceWord = Literal[
    "operator", "agent_relayed", "agent", "auto_answer", "code", "config", "reported"
]

#: Internal carrier of the sources by value name; not user-facing, not a CLI flag.
VALUE_SOURCES_ENV = "_TESTERKIT_VALUE_SOURCES"

_SOURCES = TypeAdapter(dict[str, SourceWord])


def given_source(carried: Mapping[str, SourceWord], *names: str) -> SourceWord:
    """Who gave a value that arrived as an option or a variable: what *carried* says for the
    first of *names* it has, else ``config`` in a CI job, else ``operator``."""
    for name in names:
        if name in carried:
            return carried[name]
    from testerkit.prompts.core import in_ci  # cycle: prompts reads the run's state, which reads us

    return "config" if in_ci() else "operator"


def encode_value_sources(sources: dict[str, SourceWord]) -> str:
    return _SOURCES.dump_json(sources).decode()


def read_value_sources() -> dict[str, SourceWord]:
    """The sources this process was given. The run removes the variable once it has collected
    its tests, so a run that a test starts does not get them."""
    text = os.environ.get(VALUE_SOURCES_ENV)
    return _SOURCES.validate_json(text) if text else {}
