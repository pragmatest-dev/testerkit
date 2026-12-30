"""The names a test measures, for suggesting them where a limit is added to a step.

Read from the test's code, without running it, and from past results.
"""

from __future__ import annotations

import ast
import logging
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.config_errors import ConfigError
from testerkit.data.index_wait import IndexNotReadyError
from testerkit.data.read_models import InputSetCellsRequest
from testerkit.execution.test_source import (
    FunctionNode,
    TestFunction,
    TestSource,
    module_file,
    read_source,
)

logger = logging.getLogger(__name__)

_VERBS = ("verify", "measure")
_RECEIVERS = ("context", "testerkit")


class CodeName(BaseModel):
    """A name written in the code, at the line of its first use."""

    name: str
    line: int
    judged: bool = True
    """Whether some call judges it: ``measure`` alone only records."""
    own_limit: bool = False
    """A call hands its limit in: a default that a sequence or profile replaces."""
    limit: dict[str, float | str] | None = None
    """That limit, when every such call writes the same one in literals."""


class CodeNames(BaseModel):
    """The names in a test's code."""

    names: list[CodeName] = []
    has_built_names: bool = False
    """A call builds its name while running, so ``names`` may not be all of them."""
    problem: str | None = None
    """Why the code could not be read."""
    module_only: set[str] = set()
    """Names that only a ``testerkit_limits`` marker of the whole module states."""


class MeasuredName(BaseModel):
    """A name and where it was found. ``line`` is set when it is in the code."""

    name: str
    found: Literal["code", "results", "both"]
    line: int | None = None


class MeasuredNames(BaseModel):
    """The names of a step: those in the code first, then those only in past results."""

    names: list[MeasuredName] = []
    has_built_names: bool = False
    problem: str | None = None


def names_in_code(
    project_root: Path, test: str, *, read: Callable[[Path], TestSource] = read_source
) -> CodeNames:
    """The names ``verify`` and ``measure`` record in the test a step's ``test:`` names, and in
    the functions of the same file that it calls."""
    target, _, rest = test.partition("::")
    try:
        file = module_file(target, project_root)
        if file is None:
            return CodeNames(problem=f"{target} is not Python source")
        source = read(file)
        function, _ = source.find(target, rest)
        if function is None:
            raise LookupError(f"{target} has no function {rest!r}")
        tree, start = source.tree, function.node
        module_only = _module_limits(function, test)
    except SyntaxError as exc:
        return CodeNames(problem=f"{target} has a syntax error on line {exc.lineno}: {exc.msg}")
    except (LookupError, OSError, ValueError) as exc:
        return CodeNames(problem=str(exc))

    functions = {node.name: node for node in tree.body if isinstance(node, FunctionNode)}
    found: list[tuple[int, int, str]] = []
    calls: dict[str, list[ast.Call]] = {}
    built = False
    queue = [start]
    seen = {start}
    while queue:
        body = ast.Module(body=queue.pop().body, type_ignores=[])
        for call in (node for node in ast.walk(body) if isinstance(node, ast.Call)):
            called = call.func.id if isinstance(call.func, ast.Name) else None
            if called in functions:
                if functions[called] not in seen:
                    seen.add(functions[called])
                    queue.append(functions[called])
            elif _is_verb(call.func):
                name = _recorded_name(call)
                if name is None:
                    built = True
                else:
                    found.append((call.lineno, call.col_offset, name))
                    calls.setdefault(name, []).append(call)

    first: dict[str, int] = {}
    for line, _, name in sorted(found):
        first.setdefault(name, line)
    return CodeNames(
        names=[_code_name(name, line, calls[name]) for name, line in first.items()],
        has_built_names=built,
        module_only=module_only,
    )


def _module_limits(function: TestFunction, test: str) -> set[str]:
    from testerkit.pytest_plugin.step_code import code_layers

    mine = function.module_markers
    try:
        module = code_layers(function.markers[:mine], test).limits
        own = code_layers(function.markers[mine:], test).limits
    except (ConfigError, ValueError):
        return set()  # loading the step says what is wrong
    return set(module) - set(own)


def _code_name(name: str, line: int, calls: list[ast.Call]) -> CodeName:
    judging = [c for c in calls if _verb(c.func) == "verify"]
    calls = judging or calls
    given = [_given_limit(c) for c in calls]
    written = [_literal_limit(c, g) if g is not None else None for c, g in zip(calls, given)]
    return CodeName(
        name=name,
        line=line,
        judged=bool(judging),
        own_limit=any(g is not None for g in given),
        limit=written[0] if all(w == written[0] for w in written) else None,
    )


def _given_limit(call: ast.Call) -> ast.expr | None:
    """The ``limit`` a call hands in, as written; ``None`` without one."""
    found = next((k.value for k in call.keywords if k.arg == "limit"), None)
    if found is None and len(call.args) > 2:
        found = call.args[2]
    return None if isinstance(found, ast.Constant) and found.value is None else found


def _literal_limit(call: ast.Call, written: ast.expr) -> dict[str, float | str] | None:
    """A ``Limit(...)`` or dict of literals; ``None`` where its numbers are worked out, or
    where it compares some other way than the usual one."""
    if isinstance(written, ast.Dict):
        pairs = [(getattr(k, "value", None), v) for k, v in zip(written.keys, written.values)]
    elif isinstance(written, ast.Call) and not written.args and _verb(written.func) == "Limit":
        pairs = [(k.arg, k.value) for k in written.keywords]
    else:
        return None
    unit = next((k.value for k in call.keywords if k.arg == "unit"), None)
    if unit is not None:
        pairs = [("unit", unit), *pairs]
    found: dict[str, float | str] = {}
    for key, node in pairs:
        if key == "spec_ref":
            continue
        try:
            value = ast.literal_eval(node)
        except (ValueError, TypeError, SyntaxError):
            return None
        if key == "unit" and isinstance(value, str):
            found[key] = value
        elif key in ("low", "high", "nominal") and type(value) in (int, float, type(None)):
            if value is not None:
                found[key] = value
        else:
            return None
    return found


def _verb(func: ast.expr) -> str:
    return func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")


def _is_verb(func: ast.expr) -> bool:
    if isinstance(func, ast.Name):
        return func.id in _VERBS
    return (
        isinstance(func, ast.Attribute)
        and func.attr in _VERBS
        and isinstance(func.value, ast.Name)
        and func.value.id in _RECEIVERS
    )


def _recorded_name(call: ast.Call) -> str | None:
    """The name the call records, or ``None`` when it is only known while running."""
    keywords = {k.arg: k.value for k in call.keywords if k.arg}
    name = call.args[0] if call.args else keywords.get("name")
    if not isinstance(name, ast.Constant) or not isinstance(name.value, str):
        return None
    namespace = keywords.get("namespace")
    if namespace is None:
        return name.value
    if not isinstance(namespace, ast.Constant):
        return None
    return f"{namespace.value}.{name.value}" if namespace.value else name.value


def recorded_names(step_path: str, sequence_id: str | None = None) -> list[str]:
    """The names past results hold for a step, in name order; ``sequence_id`` keeps only the
    runs of that sequence."""
    with MeasurementsQuery() as query:
        identities = [i for i in query.measurement_identities() if i.step_path == step_path]
        names: set[str] = set()
        for identity in identities:
            name = identity.measurement_name
            if name is None or name in names:
                continue
            # The identities hold no sequence; the cells of one identity can be asked by it.
            if sequence_id is None or query.input_set_cells(
                InputSetCellsRequest(
                    step_path=step_path,
                    measurement_name=name,
                    characteristic=identity.characteristic,
                    uut_pin=identity.uut_pin,
                    since=date.min,
                    sequence_id=sequence_id,
                    include_retried=True,
                )
            ):
                names.add(name)
    return sorted(names)


def measured_names(
    project_root: Path, test: str, step_path: str, sequence_id: str | None = None
) -> MeasuredNames:
    """The names of a step, from its test's code and from past results."""
    code = names_in_code(project_root, test)
    try:
        recorded = recorded_names(step_path, sequence_id)
    except IndexNotReadyError:
        raise
    # The code names are worth having whatever is wrong with the store.
    except Exception:  # noqa: BLE001
        logger.warning("past results could not be read for %s", step_path, exc_info=True)
        recorded = []
    in_code = {n.name for n in code.names}
    names = [
        MeasuredName(name=n.name, found="both" if n.name in recorded else "code", line=n.line)
        for n in code.names
    ]
    names += [MeasuredName(name=n, found="results") for n in recorded if n not in in_code]
    return MeasuredNames(names=names, has_built_names=code.has_built_names, problem=code.problem)
