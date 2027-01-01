"""Browsing-view models: a definition file that did not load, and the scan result."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from http import HTTPStatus
from pathlib import Path
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field, ValidationError
from pydantic_core import ErrorDetails

from testerkit.config_errors import ConfigError, ImpossibleValue, raise_all
from testerkit.data.index_wait import IndexNotReadyError

_T = TypeVar("_T")

_UNION_BRANCHES = frozenset({"FixtureConnection", "FixtureConnectionOverride"})


def config_error_from_validation(
    exc: ValidationError, path: Path | None, data: object = None
) -> ConfigError:
    """The ``ConfigError`` for a schema error in *path* (``None``: not from a file): file,
    field and message.

    A ``ConfigError`` raised inside a model validator reaches here wrapped in
    the ``ValidationError``; it is unwrapped and given the file and field. Its ``listed``
    holds every problem; *data* is what was checked.
    """
    listed = tuple(config_errors_from_validation(exc, path, data))
    found = _first_error(exc, path)
    found.listed = listed
    return found


def _first_error(exc: ValidationError, path: Path | None) -> ConfigError:
    errors = exc.errors()
    impossible: dict[tuple[str | None, str], ImpossibleValue] = {}
    for error in errors:
        inner = error.get("ctx", {}).get("error")
        if isinstance(inner, ImpossibleValue):
            # a site's connection is tried as each of two models, and the loc says which
            loc = ".".join(str(p) for p in error["loc"] if p not in _UNION_BRANCHES) or None
            field = _located(loc, inner.field, error.get("input"))
            found = type(inner)(
                file=path, field=field, problem=inner.problem, fix=inner.fix, line=inner.line
            )
            impossible.setdefault((field, inner.problem), found)
    if impossible:
        first, *rest = impossible.values()
        first.every = [first, *rest]
        first.alone = all(
            isinstance(e.get("ctx", {}).get("error"), ImpossibleValue) for e in errors
        )
        return first
    for error in errors:
        inner = error.get("ctx", {}).get("error")
        if isinstance(inner, ConfigError):
            return _at(inner, error, path)
    return _schema_error(errors[0], path, more=len(errors) - 1)


def config_errors_from_validation(
    exc: ValidationError, path: Path | None, data: object = None
) -> list[ConfigError]:
    """Every problem of a schema error in *path*, one ``ConfigError`` each, as ``validate``
    lists them; :func:`config_error_from_validation` gives the one that stops a load.
    *data* is what was checked."""
    found: dict[tuple[Path | None, str | None, str], ConfigError] = {}
    for error in distinct_errors(exc.errors(), data):
        inner = error.get("ctx", {}).get("error")
        if isinstance(inner, ConfigError):
            made = [_at(one, error, path) for one in inner.listed or (inner, *inner.also)]
        else:
            made = [_schema_error(error, path)]
        for one in made:
            found.setdefault((one.file, one.field, one.problem), one)
    return list(found.values())


def distinct_errors(errors: Sequence[ErrorDetails], data: object = None) -> list[ErrorDetails]:
    """*errors* of *data*, one for each key that has a wrong type.

    A value that may have one of several types has an error for each type: one of them
    stands for the key.
    """

    def is_type_error(error: ErrorDetails) -> bool:
        return error["type"].endswith("_type") or error["type"] == "literal_error"

    said = {
        _key_path(e, data) for e in errors if isinstance(e.get("ctx", {}).get("error"), ConfigError)
    }
    kept: list[ErrorDetails] = []
    for error in errors:
        if is_type_error(error):
            key = _key_path(error, data)
            if key in said:
                continue
            said.add(key)
        kept.append(error)
    return kept


def _key_path(error: ErrorDetails, data: object) -> tuple[int | str, ...]:
    """The keys of *data* that lead to the value of *error*: its place without the name of
    the type that was tried, which Pydantic puts behind them."""
    loc = tuple(error["loc"])
    here = data
    for index, part in enumerate(loc):
        if isinstance(here, Mapping) and part in here:
            here = here[part]
        elif isinstance(here, list) and isinstance(part, int) and part < len(here):
            here = here[part]
        elif data is not None and index == len(loc) - 1 and here == error.get("input"):
            return loc[:index]
        else:
            break
    return loc


def check_beside(
    data: Any, handler: Callable[[Any], _T], refused: list[ConfigError], rest: Any
) -> _T:
    """For a validator that refuses keys: check *data* with *handler*, or, when keys are
    *refused*, raise for them together with every other problem of *rest*, the data without
    them. Nothing is built from *rest*."""
    if not refused:
        return handler(data)
    try:
        handler(rest)
    except ValidationError as exc:
        refused = [*refused, *config_errors_from_validation(exc, None, rest)]
    raise_all(refused)
    raise AssertionError("unreachable")


def _at(inner: ConfigError, error: ErrorDetails, path: Path | None) -> ConfigError:
    """*inner*, raised by a validator, naming the file and the place Pydantic checked."""
    if inner.file is not None:
        return inner  # already located in another file: its own field is the field
    loc = ".".join(str(p) for p in error["loc"] if p not in _UNION_BRANCHES) or None
    kind = type(inner) if isinstance(inner, ImpossibleValue) else ConfigError
    return kind(
        problem=inner.problem,
        file=path,
        line=inner.line,
        field=_located(loc, inner.field, error.get("input")),
        fix=inner.fix,
    )


def _schema_error(error: ErrorDetails, path: Path | None, *, more: int = 0) -> ConfigError:
    """An error of Pydantic's own, with *more* others behind it."""
    given = error.get("input")
    if error["type"] == "string_type" and isinstance(given, (int, float)):
        return ConfigError(
            problem="this is read as a number, and a text goes here"
            + (f" (and {more} more)" if more else ""),
            file=path,
            field=".".join(str(part) for part in error["loc"] if part != "[key]") or None,
            fix="put it in quotes, exactly as you wrote it",
        )
    # Pydantic opens a validator's own message with "Value error, ", which says nothing.
    said = error["msg"].removeprefix("Value error, ")
    problem = said + (f" (and {more} more)" if more else "")
    field = ".".join(str(part) for part in error["loc"]) or None
    return ConfigError(problem=problem, file=path, field=field)


def _located(loc: str | None, field: str | None, given: object) -> str | None:
    """Where *field*, as a validator names it, is in the file: under *loc*, the place
    Pydantic checked. A check of one field already is at it, so its name stands once; a
    check of a whole model, whose *given* holds the field, names one under it."""
    if not loc or not field:
        return field or loc
    under = isinstance(given, dict) and field.partition(".")[0] in given
    if not under and (loc == field or loc.endswith(f".{field}")):
        return loc
    return f"{loc}.{field}"


def warning_line(problem: str, fix: str, place: str | None = None) -> str:
    """The ``warning:`` line that ``validate`` prints; *place* for a text that does not name it."""
    where = f"{place}: " if place else ""
    joint = ". " if fix[:1].isupper() else "; "
    return f"warning: {where}{problem}{joint}{fix}"


class FileWarning(BaseModel):
    """What ``validate`` warns of in a file that it does not refuse."""

    file: str = Field(description="Path of the file.")
    field: str | None = Field(
        default=None, description="Key the warning is about, such as `steps.rail`."
    )
    problem: str = Field(description="What is worth a look.")
    fix: str = Field(description="What to do about it.")

    def line(self, *, with_field: bool = False) -> str:
        """The line ``validate`` prints; *with_field* for a text that does not name its place."""
        return warning_line(self.problem, self.fix, self.field if with_field else None)


class FileNote(FileWarning):
    """What ``validate`` says about a file that may well be as intended."""

    def line(self, *, with_field: bool = False) -> str:
        """The line ``validate`` prints."""
        return "note:" + super().line(with_field=with_field).removeprefix("warning:")


class ConfigProblem(BaseModel):
    """One definition file that did not load.

    Carries ``ConfigError``'s fields plus ``id``, taken from the file name.
    """

    id: str = Field(description="File name without `.yaml`.")
    file: str = Field(description="Path of the file.")
    line: int | None = Field(default=None, description="Line of the problem, when it is known.")
    field: str | None = Field(
        default=None, description="Key that is wrong, such as `limits.v_rail.low`."
    )
    problem: str = Field(description="What is wrong.")
    fix: str | None = Field(default=None, description="How to correct it.")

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
        mark = getattr(exc, "problem_mark", None)  # a YAML syntax error
        line = None if mark is None else mark.line + 1
        return cls(id=path.stem, file=str(path), line=line, problem=str(exc))


@dataclass
class DefinitionScan(Generic[_T]):
    """Every definition file of one kind: the entries that loaded and the problems."""

    items: list[_T] = dataclass_field(default_factory=list)
    problems: list[ConfigProblem] = dataclass_field(default_factory=list)
    versions: dict[str, str] = dataclass_field(default_factory=dict)
    """By id, the version of each loaded file, from the read that gave its content."""


class DefinitionProblemResponse(BaseModel):
    """RFC 9457 body for a ``ConfigError`` (HTTP 422).

    When a config file is the cause, the body names it and carries the ``problems``
    extension (Y144); otherwise (e.g. a serial on more than one asset) it is a plain
    ``about:blank`` problem whose ``detail`` is the error's own text.
    """

    type: str = Field(
        default="definition-not-loaded", description="Kind of problem, as a short name."
    )
    title: str = Field(
        default="A definition file did not load", description="Summary of the kind of problem."
    )
    status: int = Field(default=422, description="HTTP status of the answer.")
    detail: str = Field(description="What is wrong in this case.")
    problems: list[ConfigProblem] | None = Field(
        default=None, description="Files that did not load, with the reason for each."
    )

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


class IndexNotReadyResponse(BaseModel):
    """RFC 9457 body for a query of an index that is still being built (HTTP 503)."""

    type: str = Field(default="index-not-ready", description="Kind of problem, as a short name.")
    title: str = Field(
        default="The index is being built", description="Summary of the kind of problem."
    )
    status: int = Field(default=503, description="HTTP status of the answer.")
    detail: str = Field(description="What is wrong in this case.")
    files_read: int = Field(description="Files that the index has read.")
    files_total: int | None = Field(
        default=None, description="Files that it has to read; left out while they are listed."
    )

    @classmethod
    def from_error(cls, exc: IndexNotReadyError) -> IndexNotReadyResponse:
        return cls(detail=str(exc), files_read=exc.files_read, files_total=exc.files_total)

    def body(self) -> dict[str, Any]:
        return self.model_dump(mode="json", exclude_none=True)


class RequestErrorDetail(BaseModel):
    """One field a request got wrong: a JSON Pointer to it and what is wrong."""

    pointer: str = Field(description="Field that is wrong, as a JSON Pointer such as `#/since`.")
    detail: str = Field(description="What is wrong with it.")


class ParameterErrorDetail(BaseModel):
    """One query parameter a request got wrong: its name and what is wrong (Y218 (58))."""

    parameter: str = Field(description="Name of the query parameter that is wrong.")
    detail: str = Field(description="What is wrong with it.")


_REQUEST_PARTS = frozenset({"body", "query", "path", "header", "cookie"})


class RequestNotValidResponse(BaseModel):
    """RFC 9457 body for a malformed request (HTTP 422): the ``errors`` extension (Y218 (27)).

    A body field is named by a JSON Pointer; a query parameter, which a pointer cannot
    address, is named by ``parameter`` (Y218 (58)).
    """

    type: str = Field(default="request-not-valid", description="Kind of problem, as a short name.")
    title: str = Field(default="Request not valid", description="Summary of the kind of problem.")
    status: int = Field(default=422, description="HTTP status of the answer.")
    detail: str = Field(description="What is wrong in this case.")
    errors: list[RequestErrorDetail | ParameterErrorDetail] = Field(
        description="Fields and parameters that are wrong, one entry for each."
    )

    @classmethod
    def from_errors(
        cls,
        errors: Sequence[tuple[Sequence[str], str]],
        *,
        pointer_root: Sequence[str] = (),
        detail_prefix: str | None = None,
        parameter_errors: Sequence[tuple[str, str]] = (),
    ) -> RequestNotValidResponse:
        """The body for ``(field path segments, message)`` pairs, then ``(parameter, message)``
        pairs for query parameters.

        Each pointer is ``pointer_root`` plus the segments, escaped per RFC 6901. Without
        ``detail_prefix`` the detail lists every error as ``a/b: message`` (``name: message``
        for a parameter); with it the detail is ``<prefix>: <first error>``, the first
        error's path dotted (``a.b: message``).
        """
        if detail_prefix is None:
            texts = [f"{'/'.join(path)}: {message}" for path, message in errors]
            texts += [f"{name}: {message}" for name, message in parameter_errors]
            detail = "; ".join(texts)
        else:
            if errors:
                path, message = errors[0]
                first = f"{'.'.join(path)}: {message}" if path else message
            elif parameter_errors:
                name, message = parameter_errors[0]
                first = f"{name}: {message}"
            else:
                first = ""
            detail = f"{detail_prefix}: {first}" if first else detail_prefix
        entries: list[RequestErrorDetail | ParameterErrorDetail] = [
            RequestErrorDetail(pointer=json_pointer((*pointer_root, *path)), detail=message)
            for path, message in errors
        ]
        entries += [
            ParameterErrorDetail(parameter=name, detail=message)
            for name, message in parameter_errors
        ]
        return cls(detail=detail, errors=entries)

    @classmethod
    def from_validation_errors(
        cls, validation_errors: Iterable[Mapping[str, Any]]
    ) -> RequestNotValidResponse:
        """The body for pydantic or FastAPI validation errors (``exc.errors()``).

        The request-part prefix of a location (``body``, ``query``, ...) is dropped; a
        query-parameter error is named by ``parameter`` instead of a pointer (Y218 (58)).
        """
        errors: list[tuple[tuple[str, ...], str]] = []
        parameter_errors: list[tuple[str, str]] = []
        for error in validation_errors:
            loc = [str(part) for part in error["loc"]]
            if len(loc) > 1 and loc[0] == "query":
                parameter_errors.append((loc[1], error["msg"]))
                continue
            if len(loc) > 1 and loc[0] in _REQUEST_PARTS:
                loc = loc[1:]
            errors.append((tuple(loc), error["msg"]))
        return cls.from_errors(errors, parameter_errors=parameter_errors)

    @classmethod
    def from_include_error(cls, index: int, message: str) -> RequestNotValidResponse:
        """The body for the ``include`` entry at *index* that cannot be read (Y218 (58)(1))."""
        return cls.from_errors([(("include", str(index)), message)])


def json_pointer(segments: Sequence[str]) -> str:
    """A URI-fragment JSON Pointer (RFC 6901): ``~`` is ``~0`` and ``/`` is ``~1`` in a segment."""
    return "#" + "".join("/" + part.replace("~", "~0").replace("/", "~1") for part in segments)


class NotFoundProblem(BaseModel):
    """RFC 9457 body for a 404 that carries helper data (Y212): ``suggestions`` or ``searched``."""

    type: str = "not-found"
    title: str = "Not Found"
    status: int = 404
    detail: str
    suggestions: list[str] | None = None
    searched: list[str] | None = None

    def body(self) -> dict[str, Any]:
        """The JSON body: a helper member appears only when it has a value."""
        return self.model_dump(mode="json", exclude_none=True)


_PROBLEM_KEYS = frozenset({"type", "title", "status", "detail"})


def is_problem(result: Any) -> bool:
    """Whether *result* is an RFC 9457 problem object: its four members and an error status."""
    return (
        isinstance(result, dict)
        and _PROBLEM_KEYS <= result.keys()
        and isinstance(result["status"], int)
        and not isinstance(result["status"], bool)
        and result["status"] >= 400
    )


def problem(status: int, detail: str) -> dict[str, Any]:
    """A plain RFC 9457 problem body: ``about:blank`` and the status phrase as the title."""
    return DefinitionProblemResponse(
        type="about:blank", title=HTTPStatus(status).phrase, status=status, detail=detail
    ).body()
