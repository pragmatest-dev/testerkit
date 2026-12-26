"""The names a test measures, for suggesting them where a limit is added to a step.

Read from the test's code, without running it, and from past results.
"""

from __future__ import annotations

import ast
import logging
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.data.read_models import InputSetCellsRequest
from testerkit.pytest_plugin.step_code import step_file

logger = logging.getLogger(__name__)

_VERBS = ("verify", "measure")
_RECEIVERS = ("context", "testerkit")

_Function = ast.FunctionDef | ast.AsyncFunctionDef


class CodeName(BaseModel):
    """A name written in the code, at the line of its first use."""

    name: str
    line: int


class CodeNames(BaseModel):
    """The names in a test's code."""

    names: list[CodeName] = []
    has_built_names: bool = False
    """A call builds its name while running, so ``names`` may not be all of them."""
    problem: str | None = None
    """Why the code could not be read."""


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


def names_in_code(project_root: Path, test: str) -> CodeNames:
    """The names ``verify`` and ``measure`` record in the test a step's ``test:`` names, and in
    the functions of the same file that it calls."""
    target, _, rest = test.partition("::")
    try:
        tree = ast.parse(step_file(target, project_root).read_bytes())
        start = _find_test(tree, target, rest)
    except SyntaxError as exc:
        return CodeNames(problem=f"{target} has a syntax error on line {exc.lineno}: {exc.msg}")
    # Finding a dotted name imports its parent packages, which can raise anything.
    except Exception as exc:  # noqa: BLE001
        return CodeNames(problem=str(exc))

    functions = {node.name: node for node in tree.body if isinstance(node, _Function)}
    found: list[tuple[int, int, str]] = []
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

    first: dict[str, int] = {}
    for line, _, name in sorted(found):
        first.setdefault(name, line)
    return CodeNames(
        names=[CodeName(name=name, line=line) for name, line in first.items()],
        has_built_names=built,
    )


def _find_test(tree: ast.Module, target: str, rest: str) -> _Function:
    parts = rest.split("::") if rest else []
    body = tree.body
    if len(parts) == 2:
        classes = [n for n in body if isinstance(n, ast.ClassDef) and n.name == parts[0]]
        if not classes:
            raise LookupError(f"{target} has no class {parts[0]!r}")
        body = classes[-1].body
        parts = parts[1:]
    if len(parts) != 1:
        raise LookupError(f"{target} has no test named {rest!r}")
    functions = [n for n in body if isinstance(n, _Function) and n.name == parts[0]]
    if not functions:
        raise LookupError(f"{target} has no function {rest!r}")
    return functions[-1]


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
