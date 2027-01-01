"""What a step's test brings in code: its markers, read as the code layer of a sequence step.

A sequence step's effective configuration starts from the test's own markers (limits,
prompts, sweeps, params and ``@pytest.mark.parametrize``); the sequence and the step state
fields on top (Y79). This module reads those markers without running anything, so the
collector and ``testerkit validate`` plan a step the same way.
"""

from __future__ import annotations

import importlib
import importlib.util
import inspect
import sys
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from testerkit.config_errors import ConfigError
from testerkit.execution.sequence import CODE_FIELDS, UNREAD_MARK, CodeLayers
from testerkit.execution.test_source import ClassNotATest, for_a_step
from testerkit.models.config_problem import config_error_from_validation
from testerkit.models.test_config import (
    MeasurementLimitConfig,
    PromptConfig,
    SweepEntry,
)
from testerkit.pytest_plugin.markers import normalize_inline_list_payload

__all__ = [
    "CodeLayers",
    "code_layers",
    "entries_from_marks",
    "import_step_test",
    "marker_limit",
    "marks_of",
    "parametrize_sweep",
    "step_file",
]


def entries_from_marks(marks: Iterable[pytest.Mark]) -> list[SweepEntry]:
    """Translate ``testerkit_sweeps`` marks into :class:`SweepEntry` objects.

    The caller controls the order: top decorator = outer = slowest-changing.
    """
    out: list[SweepEntry] = []
    for mark in marks:
        try:
            normalized = normalize_inline_list_payload(
                "testerkit_sweeps", mark.args, dict(mark.kwargs)
            )
        except ValueError as exc:
            raise pytest.UsageError(str(exc)) from exc
        for raw in normalized:
            if isinstance(raw, SweepEntry):
                out.append(raw)
                continue
            try:
                out.append(SweepEntry.model_validate(raw))
            except ConfigError as exc:
                raise pytest.UsageError(str(exc)) from exc
    return out


def parametrize_sweep(mark: pytest.Mark, test: str) -> SweepEntry:
    """One ``@pytest.mark.parametrize`` as a sweep layer, or a :class:`ConfigError`.

    A layer carries plain values only: ``pytest.param`` ids and marks, ``ids=`` and
    ``indirect=`` cannot be honoured in a sequence step, so each is an error that says so.
    """
    fix = "put these values under the step's `sweeps:` instead"
    argnames = mark.args[0] if mark.args else mark.kwargs.get("argnames")
    argvalues = mark.args[1] if len(mark.args) > 1 else mark.kwargs.get("argvalues")
    if argnames is None or argvalues is None:
        raise ConfigError(
            field=f"{test}.parametrize",
            problem=f"`{test}` has a parametrize marker without argnames and argvalues",
            fix=fix,
        )
    for option in ("ids", "indirect"):
        if mark.kwargs.get(option):
            raise ConfigError(
                field=f"{test}.parametrize",
                problem=f"a sequence step cannot honour `{option}=` on the parametrize of `{test}`",
                fix=fix,
            )
    names = (
        [n.strip() for n in argnames.split(",")] if isinstance(argnames, str) else list(argnames)
    )
    columns: dict[str, list[Any]] = {name: [] for name in names}
    for raw in argvalues:
        values: Any = raw
        if hasattr(raw, "values") and hasattr(raw, "marks"):  # pytest.param(...)
            if raw.id is not None or raw.marks:
                raise ConfigError(
                    field=f"{test}.parametrize",
                    problem=f"a sequence step cannot honour a `pytest.param` id or marks ({test})",
                    fix=fix,
                )
            values = raw.values if len(names) > 1 else raw.values[0]
        if len(names) == 1:
            columns[names[0]].append(values)
            continue
        if not isinstance(values, (tuple, list)) or len(values) != len(names):
            raise ConfigError(
                field=f"{test}.parametrize",
                problem=(
                    f"parametrize {argnames!r} expects {len(names)} values per row; got {values!r}"
                ),
                fix=fix,
            )
        for name, value in zip(names, values, strict=True):
            columns[name].append(value)
    return SweepEntry.model_validate(columns)


def marker_limit(spec: Any, test: str, name: str) -> MeasurementLimitConfig:
    """One ``testerkit_limits`` entry; a bad one names the test, measurement and field."""
    try:
        return MeasurementLimitConfig.model_validate(spec)
    except ValidationError as exc:
        error = config_error_from_validation(exc, None)
        field = ".".join(part for part in (f"limits.{name}", error.field) if part)
        raise ConfigError(field=f"{test}: {field}", problem=error.problem, fix=error.fix) from exc


def marker_prompt(spec: Any, test: str, name: str) -> PromptConfig:
    """One ``testerkit_prompts`` entry; a bad one names the test, prompt and field."""
    try:
        return PromptConfig.model_validate(spec)
    except ValidationError as exc:
        error = config_error_from_validation(exc, None)
        field = ".".join(part for part in (f"prompts.{name}", error.field) if part)
        raise ConfigError(field=f"{test}: {field}", problem=error.problem, fix=error.fix) from exc


def code_layers(marks: Iterable[pytest.Mark], test: str) -> CodeLayers:
    """Read *marks* (module, class, then function; later wins) into one :class:`CodeLayers`."""
    layers = CodeLayers()
    sweep_marks: list[pytest.Mark] = []
    flaky = False
    for mark in marks:
        if mark.name == "flaky" or mark.args[:1] == (UNREAD_MARK,):
            # A ``flaky`` can win over a testerkit_retry of the code, so it stays.
            names, where = ("retry",), ""
            if mark.args[:1] == (UNREAD_MARK,):
                _, name, where, sticky = mark.args
                names, flaky = (name,) if name else CODE_FIELDS, flaky or sticky
            else:
                flaky = True
            for name in names:
                _unread(layers, name, where)
        elif mark.name == "testerkit_limits":
            for name, spec in mark.kwargs.items():
                layers.limits[name] = (
                    spec
                    if spec is None or isinstance(spec, MeasurementLimitConfig)
                    else marker_limit(spec, test, name)
                )
        elif mark.name == "testerkit_characteristics":
            found = mark.args[0] if len(mark.args) == 1 else mark.args
            if isinstance(found, list | tuple):
                layers.characteristics = [str(c) for c in found]
            else:
                layers.characteristics = [str(found)]
        elif mark.name == "testerkit_prompts":
            for name, spec in mark.kwargs.items():
                layers.prompts[name] = (
                    spec if isinstance(spec, PromptConfig) else marker_prompt(spec, test, name)
                )
        elif mark.name == "testerkit_params":
            layers.params.update(mark.kwargs)
        elif mark.name == "testerkit_sweeps":
            sweep_marks.append(mark)
        elif mark.name == "parametrize":
            layers.parametrize.append(parametrize_sweep(mark, test))
        elif mark.name == "skip":
            layers.skipped = True
        elif mark.name == "skipif":
            layers.may_skip = True
        elif mark.name in ("testerkit_retry", "testerkit_mocks", "testerkit_connections"):
            _read_field(layers, mark)
            name = mark.name.removeprefix("testerkit_")
            if name == "connections" or name == "retry" and not flaky:
                layers.unread.pop(name, None)  # a stronger marker settles it
    layers.sweeps = entries_from_marks(sweep_marks)
    return layers


def _read_field(layers: CodeLayers, mark: pytest.Mark) -> None:
    """Note what a marker that the run reads off the test's item gives. It is not checked
    here: the run does that."""
    name = mark.name.removeprefix("testerkit_")
    if name == "retry":
        layers.stated[name] = dict(mark.kwargs)
    elif name == "connections":
        layers.stated[name] = mark.args[0] if mark.args else dict(mark.kwargs)
    else:
        try:
            found = normalize_inline_list_payload(mark.name, mark.args, dict(mark.kwargs))
        except ValueError:
            _unread(layers, name, "")
            return
        layers.stated[name] = [*layers.stated.get(name, []), *found]


def _unread(layers: CodeLayers, name: str, where: str) -> None:
    """A marker that was not read may set ``name``: what weaker ones give is not to be shown."""
    layers.unread[name] = where
    if name == "limits":
        layers.limits.clear()
    else:
        layers.stated.pop(name, None)


def marks_of(obj: Any) -> list[pytest.Mark]:
    """The markers on *obj*, read the way pytest does: ``pytestmark`` is a list, one mark or
    one decorator (``pytestmark = pytest.mark.slow``)."""
    value = getattr(obj, "pytestmark", None)
    if value is None:
        return []
    items = value if isinstance(value, (list, tuple)) else [value]
    return [getattr(m, "mark", m) for m in items if hasattr(m, "name")]


def step_file(target: str, root: Path) -> Path:
    """The file of a ``path/to/file.py`` or ``package.module`` reference, without importing it
    (a dotted name does import its parent packages)."""
    if "/" in target or target.endswith(".py"):
        file = (root / target).resolve()
        if not file.is_file():
            raise LookupError(f"no file {target}")
        return file
    spec = importlib.util.find_spec(target)
    if spec is None or spec.origin is None or not spec.origin.endswith(".py"):
        raise LookupError(f"no module {target}")
    return Path(spec.origin).resolve()


def refuse_class(ref: str, found: object) -> None:
    """Raise :class:`ClassNotATest` when a ``test:`` reference names a class."""
    if isinstance(found, type):
        method = next(
            (
                n
                for n in dir(found)
                if n.startswith("test") and inspect.isroutine(getattr(found, n, None))
            ),
            None,
        )
        raise ClassNotATest(ref, method)


def import_step_test(
    ref: str, root: Path, *, action: bool = False
) -> tuple[Callable[..., Any], list[pytest.Mark]]:
    """Import the test a ``test:`` reference names, with its module, class and own markers.
    An ``action:`` may also name a class.

    For tools that read a sequence without running it. A class method comes back bound to a
    throwaway instance. Raises :class:`LookupError` when the reference does not resolve.
    """
    target, _, rest = ref.partition("::")
    names = rest.split("::") if rest else []
    if "/" in target or target.endswith(".py"):
        file = (root / target).resolve()
        if not file.is_file():
            raise LookupError(f"no file {target}")
        module_name = f"_testerkit_step_{abs(hash(file))}"
        spec = importlib.util.spec_from_file_location(module_name, file)
        if spec is None or spec.loader is None:
            raise LookupError(f"no file {target}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        try:
            spec.loader.exec_module(module)
        except Exception as exc:
            raise LookupError(f"{target} does not import: {exc}") from exc
    else:
        try:
            module = importlib.import_module(target)
        except Exception as exc:
            raise LookupError(f"no module {target}: {exc}") from exc
    marks = marks_of(module)
    owner: Any = module
    if len(names) == 2:
        cls = getattr(module, names[0], None)
        if not inspect.isclass(cls):
            raise LookupError(f"{target} has no class {names[0]!r}")
        marks += marks_of(cls)
        owner = cls()
        names = names[1:]
    if len(names) != 1:
        raise LookupError(f"{target} has no test named {rest!r}")
    func = getattr(owner, names[0], None)
    if not action:
        refuse_class(ref, func)
    if not callable(func):
        raise LookupError(f"{target} has no function {rest!r}")
    own = marks_of(func)
    return func, [*for_a_step(marks), *own]
