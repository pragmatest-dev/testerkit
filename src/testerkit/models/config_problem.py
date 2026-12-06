"""Browsing-view models: a definition file that did not load, and the scan result."""

from __future__ import annotations

from dataclasses import dataclass
from dataclasses import field as dataclass_field
from http import HTTPStatus
from pathlib import Path
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ValidationError

from testerkit.config_errors import ConfigError

_T = TypeVar("_T")


def config_error_from_validation(exc: ValidationError, path: Path) -> ConfigError:
    """The ``ConfigError`` for a schema error in *path*: file, field and message.

    A ``ConfigError`` raised inside a model validator reaches here wrapped in
    the ``ValidationError``; it is unwrapped and given the file and field.
    """
    errors = exc.errors()
    for error in errors:
        inner = error.get("ctx", {}).get("error")
        if isinstance(inner, ConfigError):
            if inner.file is not None:
                return inner  # already located in another file: its own field is the field
            loc = ".".join(str(part) for part in error["loc"]) or None
            return ConfigError(
                problem=inner.problem,
                file=path,
                line=inner.line,
                field=f"{loc}.{inner.field}" if loc and inner.field else inner.field or loc,
                fix=inner.fix,
            )
    first = errors[0]
    more = len(errors) - 1
    problem = first["msg"] + (f" (and {more} more)" if more else "")
    field = ".".join(str(part) for part in first["loc"]) or None
    return ConfigError(problem=problem, file=path, field=field)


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
            return cls.from_error(config_error_from_validation(exc, path), path)
        return cls(id=path.stem, file=str(path), problem=str(exc))


@dataclass
class DefinitionScan(Generic[_T]):
    """Every definition file of one kind: the entries that loaded and the problems."""

    items: list[_T] = dataclass_field(default_factory=list)
    problems: list[ConfigProblem] = dataclass_field(default_factory=list)


class DefinitionProblemResponse(BaseModel):
    """RFC 9457 body for a ``ConfigError`` (HTTP 422).

    When a config file is the cause, the body names it and carries the ``problems``
    extension (Y144); otherwise (e.g. a serial on more than one asset) it is a plain
    ``about:blank`` problem whose ``detail`` is the error's own text.
    """

    type: str = "definition-not-loaded"
    title: str = "A definition file did not load"
    status: int = 422
    detail: str
    problems: list[ConfigProblem] | None = None

    @classmethod
    def from_error(cls, exc: ConfigError) -> DefinitionProblemResponse:
        """The body for *exc*: the definition file it names, or the error itself."""
        if exc.file is None:
            return cls(type="about:blank", title="Unprocessable Content", detail=str(exc))
        problem = ConfigProblem.from_error(exc, exc.file)
        return cls(detail=f"{problem.file} did not load", problems=[problem])

    def body(self) -> dict[str, Any]:
        """The JSON body: ``problems`` appears only when a config file is the cause."""
        return self.model_dump(mode="json", exclude_none=True)


class RequestErrorDetail(BaseModel):
    """One field a request got wrong: a JSON Pointer to it and what is wrong."""

    pointer: str
    detail: str


class RequestNotValidResponse(BaseModel):
    """RFC 9457 body for a malformed request (HTTP 422): the ``errors`` extension (Y218 (27))."""

    type: str = "request-not-valid"
    title: str = "Request not valid"
    status: int = 422
    detail: str
    errors: list[RequestErrorDetail]

    @classmethod
    def from_errors(cls, errors: list[tuple[str, str]]) -> RequestNotValidResponse:
        """The body for ``(field path, message)`` pairs; the path uses ``/`` between parts."""
        return cls(
            detail="; ".join(f"{field}: {message}" for field, message in errors),
            errors=[RequestErrorDetail(pointer=f"#/{field}", detail=msg) for field, msg in errors],
        )


def problem(status: int, detail: str) -> dict[str, Any]:
    """A plain RFC 9457 problem body: ``about:blank`` and the status phrase as the title."""
    return DefinitionProblemResponse(
        type="about:blank", title=HTTPStatus(status).phrase, status=status, detail=detail
    ).body()
