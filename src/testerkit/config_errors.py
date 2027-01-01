"""One error type for configuration mistakes: file, field and the fix."""

from __future__ import annotations

import difflib
import sys
import warnings
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Self


class ConfigError(ValueError):
    """A configuration mistake, rendered as ``<file>:<line>: <field>: <problem>``."""

    #: The undeclared ``{param:}`` name the error is about, when it is about one.
    param_ref: str | None = None
    #: The condition names of the bands a planned vector fell between, for a band gap.
    gap_names: frozenset[str] = frozenset()
    #: Whether a profile's layer has said whose the error is.
    judged: bool = False
    #: Further problems that the same check found, for ``validate`` (:func:`raise_all`).
    also: tuple[ConfigError, ...] = ()
    #: Every problem of the load this one stopped, itself included, for ``validate``.
    listed: tuple[ConfigError, ...] = ()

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

    def relocated(self, *, file: Path | None) -> Self:
        """This error naming *file*, of the same class."""
        found = type(self)(
            file=file, line=self.line, field=self.field, problem=self.problem, fix=self.fix
        )
        found.also = tuple(with_file(e, file) if file else e for e in self.also)
        found.listed = tuple(with_file(e, file) if file else e for e in self.listed)
        return found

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


class ImpossibleValue(ConfigError):
    """A value that can never be right: a load refuses it, and so does an editor when it is
    typed. ``every`` is each one the same load found, this one included."""

    every: list[ImpossibleValue]
    #: Whether the load found nothing else wrong, so an editor can show the file.
    alone: bool = True

    def __init__(
        self,
        *,
        problem: str,
        file: Path | None = None,
        line: int | None = None,
        field: str | None = None,
        fix: str | None = None,
    ) -> None:
        super().__init__(problem=problem, file=file, line=line, field=field, fix=fix)
        self.every = [self]

    def relocated(self, *, file: Path | None) -> Self:
        found = super().relocated(file=file)
        found.every = [found, *self.every[1:]]
        found.alone = self.alone
        return found


class EmptyRoute(ImpossibleValue):
    """A switch route that closes no channel. An editor lets it stand while a switch has just
    been picked and no channel typed yet."""


class ConnectFailure(ConfigError):
    """A role reached by name could not connect (unreachable, bad address, driver error).

    Still a ``ConfigError``; a step and the run record its text as written (Y218 (72), (74)).
    """


def with_file(exc: ConfigError, file: Path) -> ConfigError:
    """*exc*, naming *file* when it names none."""
    if exc.file is not None:
        return exc
    return exc.relocated(file=file)


def raise_all(found: Sequence[ConfigError]) -> None:
    """Raise the first of *found*, carrying the others, when there is one."""
    if found:
        first, *rest = [one for error in found for one in error.listed or (error, *error.also)]
        first.also, first.listed = tuple(rest), ()
        raise first


class ConfigWarning(UserWarning):
    """A configuration warning the design names."""


# Set on each warning TesterKit raises, so that a run saves those and no others.
_TESTERKIT_WARNING = "_testerkit_warning"


def warn(message: str, category: type[Warning] = UserWarning, stacklevel: int = 1) -> None:
    """``warnings.warn`` for a warning of TesterKit: every one goes through here, so that a
    run saves it (Y324)."""
    warning = category(message)
    setattr(warning, _TESTERKIT_WARNING, True)
    warnings.warn(warning, stacklevel=stacklevel + 1)


# Set while ``testerkit validate`` reads a project, which reports these warnings as data.
_FILE_WARNINGS_REPORTED: ContextVar[bool] = ContextVar("file_warnings_reported", default=False)


@contextmanager
def file_warnings_reported() -> Iterator[None]:
    """Within, :func:`warn_of_file` raises nothing: the caller reports what the files write."""
    token = _FILE_WARNINGS_REPORTED.set(True)
    try:
        yield
    finally:
        _FILE_WARNINGS_REPORTED.reset(token)


def warn_of_file(text: str) -> None:
    """A :class:`ConfigWarning` about what a file writes, raised as the file is loaded."""
    if not _FILE_WARNINGS_REPORTED.get():
        warn(text, ConfigWarning, stacklevel=3)


def is_testerkit_warning(warning: object) -> bool:
    """Whether :func:`warn` raised *warning*."""
    return getattr(warning, _TESTERKIT_WARNING, False) is True


def show_warning(text: str, category: type[Warning] = UserWarning, stacklevel: int = 1) -> None:
    """:func:`warn` with a warning that never stops the run, not even with ``-W error``: for a
    point where an exception would end a session that is not at fault."""
    try:
        warn(text, category, stacklevel=stacklevel + 1)
    except Warning:
        with warnings.catch_warnings():
            warnings.simplefilter("always")
            warn(text, category, stacklevel=stacklevel + 1)


def show_config_warning(text: str) -> None:
    """:func:`show_warning` of a :class:`ConfigWarning`."""
    show_warning(text, ConfigWarning, stacklevel=2)


def frames_to_caller() -> int:
    """The ``stacklevel`` that names the first line outside TesterKit, seen from the caller."""
    frame, level = sys._getframe(1), 1
    while frame.f_back and frame.f_globals.get("__name__", "").startswith("testerkit."):
        frame, level = frame.f_back, level + 1
    return level


def warn_unknown_name(
    name: str,
    is_not: str,
    so: str,
    warned: set[tuple[str, str, int]] | None,
) -> None:
    """Warn that a test asked about a value it never set, naming the user's line.

    It never stops the test. *warned* holds what was said already, so that one line says it
    once for a name, however many vectors run it.
    """
    level = frames_to_caller()
    if warned is not None:
        frame = sys._getframe(level - 1)
        said = (name, frame.f_code.co_filename, frame.f_lineno)
        if said in warned:
            return
        warned.add(said)
    text = f'"{name}" is not {is_not} of this test, so {so}.'
    text += f'\nFor a helper that runs in several tests: if "{name}" in context.inputs:'
    show_warning(text, stacklevel=level)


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


def refuse_old_durations(data: Any, renamed: Mapping[str, tuple[str, float]]) -> None:
    """Refuse a duration under its old key, with the line to write (Y357).

    Args:
        data: The keys of the block, as they were written.
        renamed: The new name of each old key, and what its number is multiplied by to
            give seconds.

    Raises:
        ConfigError: naming the old key.
    """
    if not isinstance(data, dict):
        return
    found: list[ConfigError] = []
    for old, (new, factor) in renamed.items():
        if old not in data:
            continue
        value = data[old]
        if isinstance(value, int | float) and not isinstance(value, bool):
            # Never with an exponent: YAML reads 1e-05 as text.
            number = f"{value * factor:.12f}".rstrip("0").rstrip(".")
            fix = f"write `{new}: {number}`"
        else:
            fix = f"write `{new}:`, in seconds"
        found.append(ConfigError(field=old, problem=f"`{old}:` is now `{new}:`", fix=fix))
    raise_all(found)
