"""One error type for configuration mistakes: file, field and the fix."""

from __future__ import annotations

import difflib
from collections.abc import Iterable
from pathlib import Path
from typing import Any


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


class ConfigWarning(UserWarning):
    """A configuration warning the design names."""


def did_you_mean(word: str, choices: Iterable[str], *, cutoff: float = 0.6) -> str | None:
    """Return the closest choice to ``word``, or ``None`` when none is close."""
    matches = difflib.get_close_matches(word, list(choices), n=1, cutoff=cutoff)
    return matches[0] if matches else None


PROFILE_ADDOPTS_PROBLEM = "a profile cannot carry pytest options"
PROFILE_ADDOPTS_FIX = (
    "project-wide options go in pytest.ini or pyproject.toml "
    "[tool.pytest.ini_options] addopts; per-run options "
    "(-m, -k, -n, -x, --junitxml) go on the command line"
)

PROFILE_CYCLE_FIX = "change one `extends:` in the chain so it ends at a profile with no parent"
PROFILE_UNKNOWN_PARENT_FIX = "name an existing profile in `extends:`, or remove it"


def profile_cycle_problem(chain: list[str]) -> str:
    """The problem text for a profile ``extends`` chain that loops back on itself."""
    return f"Cyclic profile extends chain: {' -> '.join(chain)}"


def profile_unknown_parent_problem(child: str, parent: str) -> str:
    """The problem text for a profile that extends a profile that does not exist."""
    return f"Profile {child!r} extends unknown profile {parent!r}"


USEFIXTURES_PROBLEM = (
    "`usefixtures` can't be added from config \u2014 pytest picks a test's fixtures "
    "before config marks apply."
)
USEFIXTURES_FIX = (
    "put `@pytest.mark.usefixtures(...)` on the test, or use an autouse fixture in conftest.py."
)


def check_no_config_usefixtures(entry: Any, file: Path | None, path: str = "") -> None:
    """Raise :class:`ConfigError` when ``entry`` or a nested ``tests:`` entry marks ``usefixtures``.

    ``entry`` is a ``TestEntry`` (or a subclass): ``runner.markers`` holds the marks and
    ``tests`` the nested entries. ``path`` is the ``tests.<name>.`` prefix of the field.
    """
    for marker in entry.runner.get("markers") or []:
        if isinstance(marker, dict) and "usefixtures" in marker:
            raise ConfigError(
                file=file,
                field=f"{path}runner.markers",
                problem=USEFIXTURES_PROBLEM,
                fix=USEFIXTURES_FIX,
            )
    for name, child in entry.tests.items():
        check_no_config_usefixtures(child, file, f"{path}tests.{name}.")
