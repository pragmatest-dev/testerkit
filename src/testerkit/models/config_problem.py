"""Browsing-view models: a definition file that did not load, and the scan result."""

from __future__ import annotations

from dataclasses import dataclass
from dataclasses import field as dataclass_field
from pathlib import Path
from typing import Generic, TypeVar

from pydantic import BaseModel, ValidationError

from testerkit.config_errors import ConfigError

_T = TypeVar("_T")


class ConfigProblem(BaseModel):
    """One definition file that did not load.

    Carries ``ConfigError``'s fields plus ``id``, taken from the file name.
    """

    id: str
    file: str
    line: int | None = None
    field: str | None = None
    problem: str
    fix: str | None = None

    @classmethod
    def from_error(cls, exc: Exception, path: Path) -> ConfigProblem:
        """Describe why the definition file *path* did not load."""
        if isinstance(exc, ConfigError):
            return cls(
                id=path.stem,
                file=str(exc.file or path),
                line=exc.line,
                field=exc.field,
                problem=exc.problem,
                fix=exc.fix,
            )
        if isinstance(exc, ValidationError) and exc.errors():
            first = exc.errors()[0]
            more = len(exc.errors()) - 1
            problem = first["msg"] + (f" (and {more} more)" if more else "")
            field = ".".join(str(part) for part in first["loc"]) or None
            return cls(id=path.stem, file=str(path), field=field, problem=problem)
        return cls(id=path.stem, file=str(path), problem=str(exc))


@dataclass
class DefinitionScan(Generic[_T]):
    """Every definition file of one kind: the entries that loaded and the problems."""

    items: list[_T] = dataclass_field(default_factory=list)
    problems: list[ConfigProblem] = dataclass_field(default_factory=list)


class DefinitionProblemResponse(BaseModel):
    """RFC 9457 body for a definition file that did not load (HTTP 422)."""

    type: str = "definition-not-loaded"
    title: str = "A definition file did not load"
    status: int = 422
    detail: str
    problems: list[ConfigProblem]

    @classmethod
    def from_error(cls, exc: ConfigError) -> DefinitionProblemResponse:
        """The body for the definition file *exc* names."""
        problem = ConfigProblem.from_error(exc, exc.file or Path(""))
        return cls(detail=f"{problem.file} did not load", problems=[problem])
