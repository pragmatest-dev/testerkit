"""One error type for configuration mistakes: file, field and the fix."""

from __future__ import annotations

import difflib
import warnings
from collections.abc import Iterable
from pathlib import Path


class ConfigError(ValueError):
    """A configuration mistake, rendered as ``<file>:<line>: <field>: <problem>``."""

    def __init__(
        self,
        *,
        problem: str,
        file: Path | None = None,
        line: int | None = None,
        field: str | None = None,
        fix: str | None = None,
    ) -> None:
        self.file = file
        self.line = line
        self.field = field
        self.problem = problem
        self.fix = fix
        super().__init__(self._render())

    def _render(self) -> str:
        location = ""
        if self.file is not None:
            location = str(self.file)
            if self.line is not None:
                location += f":{self.line}"
        elif self.line is not None:
            location = f"line {self.line}"
        parts = [part for part in (location, self.field) if part]
        parts.append(self.problem)
        text = ": ".join(parts)
        if self.fix:
            text += f"\n  Fix: {self.fix}"
        return text


class ConnectFailure(ConfigError):
    """A role reached by name could not connect (unreachable, bad address, driver error).

    Still a ``ConfigError``; a step and the run record its text as written (Y218 (72), (74)).
    """


def with_file(exc: ConfigError, file: Path) -> ConfigError:
    """*exc*, naming *file* when it names none."""
    if exc.file is not None:
        return exc
    return ConfigError(file=file, line=exc.line, field=exc.field, problem=exc.problem, fix=exc.fix)


class ConfigWarning(UserWarning):
    """A configuration warning the design names."""


def show_config_warning(text: str) -> None:
    """Show *text* as a :class:`ConfigWarning` that never stops the run, not even with
    ``-W error``: for a point where an exception would end a session that is not at fault."""
    try:
        warnings.warn(text, ConfigWarning, stacklevel=2)
    except ConfigWarning:
        with warnings.catch_warnings():
            warnings.simplefilter("always")
            warnings.warn(text, ConfigWarning, stacklevel=2)


def did_you_mean(word: str, choices: Iterable[str], *, cutoff: float = 0.6) -> str | None:
    """Return the closest choice to ``word``, or ``None`` when none is close."""
    matches = difflib.get_close_matches(word, list(choices), n=1, cutoff=cutoff)
    return matches[0] if matches else None


USEFIXTURES_PROBLEM = (
    "`usefixtures` can't be added from config \u2014 pytest picks a test's fixtures "
    "before config marks apply."
)
USEFIXTURES_FIX = (
    "put `@pytest.mark.usefixtures(...)` on the test, or use an autouse fixture in conftest.py."
)
