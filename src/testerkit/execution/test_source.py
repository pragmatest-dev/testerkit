"""A project's test files, read with ``ast``: nothing in them is imported or run.

The one reader of test files for whatever must not run project code: the editors' check
(:func:`source_loader`), the Tests page, the names a test measures and the fixtures of a
``conftest.py``.

What only running can tell is marked as not read, never guessed: a computed marker, a
decorator that is not a pytest marker, an inherited test, a test made or imported from
elsewhere.
"""

from __future__ import annotations

import ast
import configparser
import fnmatch
import functools
import importlib
import importlib.machinery
import inspect
import sys
import tomllib
from collections.abc import Callable, Collection, Iterable, Iterator, Sequence
from pathlib import Path
from typing import Any, Literal, NamedTuple

import pytest
from pydantic import BaseModel, ConfigDict, Field

from testerkit.execution.sequence import CODE_FIELDS, UNREAD_MARK, CodeLayers
from testerkit.models.sequence import ActionStep, CodeStep

__all__ = [
    "Argument",
    "TestFunction",
    "TestSource",
    "arguments_of",
    "find_class",
    "visible_fixtures",
    "fixture_names",
    "functions_in",
    "module_file",
    "parse_file",
    "read_source",
    "source_loader",
]

FunctionNode = ast.FunctionDef | ast.AsyncFunctionDef
Kind = inspect.Parameter

# Markers the run reads off the test's item, and ``skip``. A check needs none of them, so a
# computed one leaves the rest of the test read.
_ITEM_MARKS = frozenset({"testerkit_retry", "testerkit_mocks", "testerkit_connections", "skip"})
# The markers that carry a step's configuration; the others change nothing a check reads.
_CONFIG_MARKS = frozenset(
    {
        "testerkit_limits",
        "testerkit_prompts",
        "testerkit_params",
        "testerkit_sweeps",
        "testerkit_characteristics",
        "parametrize",
        *_ITEM_MARKS,
    }
)
_METHOD_DECORATORS = frozenset({"staticmethod", "classmethod"})


class Argument(BaseModel):
    """One argument of a test. ``default_text`` is the default as written, ``None`` without
    one; a computed default has its text and a ``default`` of ``None``."""

    name: str
    default: Any = None
    default_text: str | None = None
    kind: Literal["value", "fixture", "role", "unknown"] = "unknown"


class TestFunction(BaseModel):
    """A function of a test file, or a method of one of its classes."""

    __test__ = False  # not a test class for pytest to collect
    model_config = ConfigDict(arbitrary_types_allowed=True)

    file: Path
    name: str
    class_name: str | None = None
    line: int
    doc: str = ""
    """The first line of the docstring."""
    arguments: list[Argument] = Field(default_factory=list)
    markers: list[pytest.Mark] = Field(default_factory=list)
    """The module's, class's and own markers that carry configuration, as pytest orders them."""
    markers_read: bool = True
    """``False``: ``markers`` may not be all of them."""
    module_markers: int = 0
    """How many of ``markers``, the first ones, are the module's."""
    node_markers: int = 0
    """How many of ``markers``, the first ones, are the module's or the class's."""
    signature: inspect.Signature
    signature_read: bool = True
    """``False``: a decorator may give the test other arguments."""
    conditional: bool = False
    """Defined under ``if``, ``try`` or the like."""
    node: FunctionNode


class _Binding(NamedTuple):
    node: ast.AST
    conditional: bool


class _Scope:
    """What the body of a module or class binds to each name, in source order."""

    def __init__(self, body: Sequence[ast.stmt]) -> None:
        self.names: dict[str, list[_Binding]] = {}
        self.dynamic = False
        """Names may be bound in a way the text does not show."""
        for statement in body:
            self._read(statement, conditional=False)

    def _bind(self, name: str, node: ast.AST, conditional: bool) -> None:
        self.names.setdefault(name, []).append(_Binding(node, conditional))

    def _read(self, node: ast.AST, conditional: bool) -> None:
        if isinstance(node, FunctionNode | ast.ClassDef):
            self._bind(node.name, node, conditional)
            self.dynamic |= node.name == "__getattr__"
            return
        if isinstance(node, ast.Import | ast.ImportFrom):
            for alias in node.names:
                if alias.name == "*":
                    self.dynamic = True
                else:
                    self._bind(alias.asname or alias.name.split(".")[0], node, conditional)
            return
        if isinstance(node, ast.Name):
            if isinstance(node.ctx, ast.Store | ast.Del):
                self._bind(node.id, node, conditional)
            self.dynamic |= node.id == "globals"
            return
        nested = conditional or isinstance(
            node, ast.If | ast.Try | ast.TryStar | ast.For | ast.While | ast.Match | ast.With
        )
        if isinstance(node, ast.Call) and _root_name(node.func) == "pytestmark":
            self._bind("pytestmark", node, True)  # pytestmark.append(...)
        if isinstance(node, ast.AugAssign):
            conditional = nested = True
        if isinstance(node, ast.Assign | ast.AnnAssign) and not conditional:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name):
                    self._bind(target.id, node, False)
                else:
                    self._read(target, True)
            if node.value is not None:
                self._read(node.value, True)
            return
        for child in ast.iter_child_nodes(node):
            self._read(child, nested)

    def found(self, name: str, kind: Any) -> tuple[Any, bool]:
        """The last definition of *name* that is a *kind*, and whether it is certainly what
        the name holds."""
        bindings = self.names.get(name, [])
        definitions = [b for b in bindings if isinstance(b.node, kind)]
        if not definitions:
            return None, False
        last = bindings[-1]
        return definitions[-1].node, isinstance(last.node, kind) and not last.conditional


def _root_name(node: ast.expr) -> str | None:
    while isinstance(node, ast.Attribute):
        node = node.value
    return node.id if isinstance(node, ast.Name) else None


# The field of CODE_FIELDS each marker sets.
_FIELD_OF = {f"testerkit_{name}": name for name in CODE_FIELDS} | {
    "parametrize": "parametrize",
    "flaky": "retry",
}


class _Marks:
    """Reads the pytest markers a module writes, under the names it imports pytest as."""

    def __init__(self, tree: ast.Module, path: Path) -> None:
        self.path = path
        self.aliases = {"pytest": "pytest"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "pytest":
                        self.aliases[alias.asname or "pytest"] = "pytest"
            elif isinstance(node, ast.ImportFrom) and node.module == "pytest":
                for alias in node.names:
                    self.aliases[alias.asname or alias.name] = f"pytest.{alias.name}"

    def dotted(self, node: ast.expr) -> str:
        if isinstance(node, ast.Name):
            return self.aliases.get(node.id, node.id)
        if isinstance(node, ast.Attribute):
            return f"{self.dotted(node.value)}.{node.attr}"
        return ""

    def read(self, node: ast.expr) -> tuple[list[pytest.Mark], bool]:
        """The configuration marker *node* writes (none for another marker), and whether
        *node* could be read."""
        call = node if isinstance(node, ast.Call) else None
        head, _, name = self.dotted(call.func if call else node).rpartition(".")
        if head != "pytest.mark":
            return [self.unread(node)], False  # it may set anything
        if name == "flaky":
            return [self.unread(node, "retry", sticky=True)], True
        if name not in _CONFIG_MARKS:
            return [], True
        try:
            args = [self.value(arg) for arg in call.args] if call else []
            kwargs = {}
            for keyword in call.keywords if call else []:
                if keyword.arg is None:
                    return [self.unread(node, _FIELD_OF.get(name))], False
                kwargs[keyword.arg] = self.value(keyword.value)
        except (ValueError, TypeError, SyntaxError):
            if name == "skip":
                return [pytest.mark.skip.mark], True  # it skips, whatever the reason says
            # Characteristics built in code change no check: the rest of the test still reads.
            if name == "testerkit_characteristics":
                return [], True
            return [self.unread(node, _FIELD_OF[name])], name in _ITEM_MARKS
        return [getattr(pytest.mark, name).with_args(*args, **kwargs).mark], True

    def unread(
        self, node: ast.AST, name: str | None = None, *, sticky: bool = False
    ) -> pytest.Mark:
        """Stands for a marker at ``node`` that may set ``name``, or any field."""
        where = f"{self.path}:{getattr(node, 'lineno', 0)}"
        return pytest.mark.testerkit_retry.with_args(UNREAD_MARK, name, where, sticky).mark

    def value(self, node: ast.expr) -> Any:
        """A literal, ``pytest.param(...)`` included; raises ``ValueError`` for a computed one."""
        if isinstance(node, ast.List):
            return [self.value(item) for item in node.elts]
        if isinstance(node, ast.Tuple):
            return tuple(self.value(item) for item in node.elts)
        if isinstance(node, ast.Call) and self.dotted(node.func) == "pytest.param":
            extra: dict[str, Any] = {}
            for keyword in node.keywords:
                empty = isinstance(keyword.value, ast.List) and not keyword.value.elts
                if keyword.arg == "id":
                    extra["id"] = str(ast.literal_eval(keyword.value))
                elif keyword.arg == "marks" and not empty:
                    extra["marks"] = pytest.mark.skip  # any mark: a sequence refuses them all
            return pytest.param(*(self.value(arg) for arg in node.args), **extra)
        return ast.literal_eval(node)

    def decorators(self, nodes: Sequence[ast.expr]) -> tuple[list[pytest.Mark], bool, bool]:
        """The markers, whether all were read, and whether no decorator may change the
        function."""
        marks: list[pytest.Mark] = []
        read = plain = True
        for node in reversed(nodes):  # the one nearest the function is applied first
            if self.dotted(node) in _METHOD_DECORATORS:
                continue
            found, ok = self.read(node)
            marks += found
            read &= ok
            target = node.func if isinstance(node, ast.Call) else node
            plain &= self.dotted(target).startswith("pytest.mark.")
        return _unread_last(marks), read, plain

    def pytestmark(self, scope: _Scope) -> tuple[list[pytest.Mark], bool]:
        bindings = scope.names.get("pytestmark", [])
        if not bindings:
            return [], True
        node = bindings[-1].node
        if any(b.conditional for b in bindings) or not isinstance(node, ast.Assign | ast.AnnAssign):
            return [self.unread(node)], False
        value = node.value
        items = value.elts if isinstance(value, ast.List | ast.Tuple) else [value]
        marks: list[pytest.Mark] = []
        read = True
        for item in items:
            found, ok = self.read(item) if item is not None else ([], False)
            marks += found
            read &= ok
        return _unread_last(marks), read


def _unread_last(marks: list[pytest.Mark]) -> list[pytest.Mark]:
    """Of the markers of one place, those not read count as the strongest: which of them wins
    over the others is not known."""
    return sorted(marks, key=lambda m: m.args[:1] == (UNREAD_MARK,))


def for_a_step(marks: list[pytest.Mark]) -> list[pytest.Mark]:
    """The markers of a module or class that a step's test gets: a run of a sequence takes no
    ``parametrize`` from them."""
    return [
        m
        for m in marks
        if not (m.name == "parametrize" or m.args[:2] == (UNREAD_MARK, "parametrize"))
    ]


def _signature(node: FunctionNode, bound: bool) -> inspect.Signature:
    """The signature the text of *node* shows; *bound* drops the first argument."""
    args = node.args
    positional = [*args.posonlyargs, *args.args]
    defaults = [None] * (len(positional) - len(args.defaults)) + list(args.defaults)
    only = len(args.posonlyargs)
    listed: list[tuple[ast.arg, ast.expr | None, Any]] = [
        (arg, default, Kind.POSITIONAL_ONLY if i < only else Kind.POSITIONAL_OR_KEYWORD)
        for i, (arg, default) in enumerate(zip(positional, defaults, strict=True))
    ]
    if args.vararg:
        listed.append((args.vararg, None, Kind.VAR_POSITIONAL))
    listed += [
        (arg, default, Kind.KEYWORD_ONLY)
        for arg, default in zip(args.kwonlyargs, args.kw_defaults, strict=True)
    ]
    if args.kwarg:
        listed.append((args.kwarg, None, Kind.VAR_KEYWORD))
    parameters = []
    for arg, default, kind in listed[1:] if bound else listed:
        value: Any = inspect.Parameter.empty
        if default is not None:
            try:
                value = ast.literal_eval(default)
            except (ValueError, TypeError, SyntaxError):
                value = None  # computed: its type is not known, so none is checked
        parameters.append(inspect.Parameter(arg.arg, kind, default=value))
    return inspect.Signature(parameters)


def _arguments(node: FunctionNode, signature: inspect.Signature) -> list[Argument]:
    args = node.args
    positional = [*args.posonlyargs, *args.args]
    texts = {
        arg.arg: ast.unparse(default)
        for arg, default in [
            *zip(positional[::-1], args.defaults[::-1], strict=False),
            *zip(args.kwonlyargs, args.kw_defaults, strict=True),
        ]
        if default is not None
    }
    return [
        Argument(
            name=p.name,
            default=None if p.default is p.empty else p.default,
            default_text=texts.get(p.name),
            kind="value" if p.name in texts else "unknown",
        )
        for p in signature.parameters.values()
        if p.kind not in (p.VAR_POSITIONAL, p.VAR_KEYWORD)
    ]


def parse_file(path: Path) -> ast.Module:
    """The syntax tree of the Python file at *path*.

    Raises:
        OSError, SyntaxError, ValueError: the file cannot be read or is not Python.
    """
    return ast.parse(path.read_bytes())


class ClassNotATest(LookupError):
    """A step's target names a class, which pytest does not call."""

    def __init__(self, ref: str, method: str | None) -> None:
        """*method* is a test of the class, when one is known."""
        super().__init__(f"{ref} is a class, not a test")
        names = ref.partition("::")[2].split("::")
        if len(names) > 1:
            self.fix = (
                f"a step cannot name a test of a nested class: move `{names[-1]}` to the top "
                "level of the file and name one of its tests"
            )
        elif method is None:
            self.fix = "name a test function, or one test method of a class"
        else:
            self.fix = f"name one test of the class, as in `{ref}::{method}`"


class TestSource:
    """One test file as read."""

    __test__ = False

    def __init__(self, path: Path) -> None:
        self.path = path
        self.tree = parse_file(path)
        self.scope = _Scope(self.tree.body)
        self._marks = _Marks(self.tree, path)
        self._module_marks = self._marks.pytestmark(self.scope)
        self.classes: list[ast.ClassDef] = [
            n for n in self.tree.body if isinstance(n, ast.ClassDef)
        ]
        """The classes written directly in the module."""
        self.functions: list[TestFunction] = []
        """Every function and method, in source order."""
        for node, conditional in _definitions(self.tree.body):
            if isinstance(node, ast.ClassDef):
                self.functions += [
                    self._function(item, node, conditional or under)
                    for item, under in _definitions(node.body)
                    if isinstance(item, FunctionNode)
                ]
            else:
                self.functions.append(self._function(node, None, conditional))

    def _function(
        self, node: FunctionNode, owner: ast.ClassDef | None, conditional: bool
    ) -> TestFunction:
        marks, read = self._module_marks
        plain = True
        if owner is not None:
            body_marks, body_read = self._marks.pytestmark(_Scope(owner.body))
            class_marks, class_read, plain = self._marks.decorators(owner.decorator_list)
            # A base class can bring markers of its own.
            inherits = any(self._marks.dotted(base) != "object" for base in owner.bases)
            marks = [*marks, *body_marks, *class_marks]
            if inherits:  # pytest puts a base class's markers before the class's own
                marks.append(self._marks.unread(owner))
            read = read and body_read and class_read and not inherits
        node_markers = len(marks)
        own, own_read, own_plain = self._marks.decorators(node.decorator_list)
        static = any(self._marks.dotted(d) == "staticmethod" for d in node.decorator_list)
        signature = _signature(node, bound=owner is not None and not static)
        return TestFunction(
            file=self.path,
            name=node.name,
            class_name=owner.name if owner else None,
            line=node.lineno,
            doc=(ast.get_docstring(node) or "").partition("\n")[0],
            arguments=_arguments(node, signature),
            markers=[*marks, *own],
            module_markers=len(self._module_marks[0]),
            node_markers=node_markers,
            markers_read=read and own_read,
            signature=signature,
            signature_read=plain and own_plain,
            conditional=conditional,
            node=node,
        )

    def find(self, target: str, rest: str) -> tuple[TestFunction | None, bool]:
        """The function that ``target::rest`` names, and whether it is certainly the one a run
        gets; ``(None, False)`` when only running can tell.

        Raises:
            LookupError: the file has no such test.
        """
        names = rest.split("::") if rest else []
        scope, class_name, certain, inherits = self.scope, None, True, False
        if len(names) == 2:
            owner, certain = scope.found(names[0], ast.ClassDef)
            if owner is None:
                if names[0] in scope.names or scope.dynamic:
                    return None, False
                raise LookupError(f"{target} has no class {names[0]!r}")
            scope, class_name, names = _Scope(owner.body), owner.name, names[1:]
            inherits = any(self._marks.dotted(base) != "object" for base in owner.bases)
        if len(names) != 1:
            raise LookupError(f"{target} has no test named {rest!r}")
        node, sure = scope.found(names[0], FunctionNode)
        if node is None:
            cls, only = scope.found(names[0], ast.ClassDef)
            if cls is not None and only and certain:
                body = _Scope(cls.body)
                methods = (
                    n
                    for n in body.names
                    if n.startswith("test") and body.found(n, FunctionNode)[0] is not None
                )
                raise ClassNotATest(f"{target}::{rest}", next(methods, None))
            if names[0] in scope.names or scope.dynamic or inherits:
                return None, False
            raise LookupError(f"{target} has no function {rest!r}")
        function = next(f for f in self.functions if f.node is node and f.class_name == class_name)
        return function, certain and sure


def _definitions(
    body: Iterable[ast.AST], conditional: bool = False
) -> Iterator[tuple[FunctionNode | ast.ClassDef, bool]]:
    """The functions and classes *body* defines, those under ``if`` or ``try`` included."""
    for node in body:
        if isinstance(node, FunctionNode | ast.ClassDef):
            yield node, conditional
        else:
            yield from _definitions(ast.iter_child_nodes(node), True)


def read_source(path: Path) -> TestSource:
    """The test file at *path*; raises as :func:`parse_file` does."""
    return TestSource(path)


def functions_in(path: Path) -> list[TestFunction]:
    """Every function and method of the file at *path*; raises as :func:`parse_file` does."""
    return TestSource(path).functions


# The files pytest reads its settings from, in the order it looks.
PYTEST_CONFIG_FILES = (
    "pytest.toml",
    ".pytest.toml",
    "pytest.ini",
    ".pytest.ini",
    "pyproject.toml",
    "tox.ini",
    "setup.cfg",
)


def written_pytest_settings(path: Path) -> dict[str, Any]:
    """The pytest settings that the file at *path* writes, none for a missing file."""
    if not path.is_file():
        return {}
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".toml":
        data = tomllib.loads(text)
        if path.name != "pyproject.toml":
            return data.get("pytest", {})
        table = data.get("tool", {}).get("pytest", {})
        return {**table, **table.get("ini_options", {})}
    ini = configparser.ConfigParser(interpolation=None, strict=False)
    ini.read_string(text)
    section = "tool:pytest" if path.name == "setup.cfg" else "pytest"
    return dict(ini[section]) if ini.has_section(section) else {}


def pytest_selects(pattern: str, name: str) -> bool:
    """pytest's rule: a pattern with a glob character is a glob, any other is a prefix."""
    if any(c in pattern for c in "*?["):
        return fnmatch.fnmatch(name, pattern)
    return name.startswith(pattern)


def fixture_names(body: Iterable[ast.stmt]) -> set[str]:
    """The fixtures that *body*, of a module or class, defines."""
    names: set[str] = set()
    for node, _ in _definitions(body):
        if isinstance(node, FunctionNode):
            names.update(
                name
                for decorator in node.decorator_list
                if (name := _fixture_name(decorator, node.name))
            )
    return names


def _fixture_name(decorator: ast.expr, function: str) -> str | None:
    """The fixture name *decorator* gives *function*, or ``None`` when it is not a fixture."""
    call = decorator if isinstance(decorator, ast.Call) else None
    target = call.func if call is not None else decorator
    spelled = target.attr if isinstance(target, ast.Attribute) else getattr(target, "id", None)
    if spelled != "fixture":
        return None
    for keyword in call.keywords if call is not None else []:
        if keyword.arg == "name" and isinstance(keyword.value, ast.Constant):
            return str(keyword.value.value)
    return function


@functools.cache
def _plugin_fixtures() -> frozenset[str]:
    """The fixtures TesterKit and pytest themselves give, read from their installed files."""
    folders = [
        Path(__file__).parents[1] / "pytest_plugin",
        Path(inspect.getfile(pytest.Item)).parent,
    ]
    names = {"request"}  # pytest's own, not written as a fixture
    for folder in folders:
        for path in sorted(folder.glob("*.py")):
            body = parse_file(path).body
            names |= fixture_names(body)
            for node in body:
                if isinstance(node, ast.ClassDef):
                    names |= fixture_names(node.body)
    return frozenset(names)


def visible_fixtures(
    source: TestSource,
    class_name: str | None,
    root: Path,
    on_file: Callable[[Path | None], None] | None = None,
    *,
    read: Callable[[Path], TestSource] = TestSource,
) -> frozenset[str]:
    """The fixtures a test of *source* can ask for, as far as the files show: TesterKit's and
    pytest's own, the file's and class's, and each ``conftest.py`` above it up to *root*."""
    fixtures = _plugin_fixtures() | fixture_names(source.tree.body)
    for owner in source.classes:
        if owner.name == class_name:
            fixtures |= fixture_names(owner.body)
    root = root.resolve()
    for folder in source.path.resolve().parents:
        conftest = folder / "conftest.py"
        if folder.is_relative_to(root) and conftest.is_file():
            if on_file is not None:
                on_file(conftest)
            try:
                fixtures |= fixture_names(read(conftest).tree.body)
            except (OSError, SyntaxError, ValueError):
                pass  # pytest reports a conftest.py it cannot load
    return frozenset(fixtures)


def arguments_of(
    function: TestFunction,
    root: Path,
    *,
    given: Collection[str] = (),
    roles: Collection[str] = (),
    station_roles: Collection[str] = (),
) -> list[Argument]:
    """The arguments of *function* with how each gets its value.

    *given* are the names the step's ``params:`` and ``sweeps:`` set, *roles* those its
    ``roles:`` set, *station_roles* the roles of the stations and of the sequence.
    """
    fixtures = visible_fixtures(TestSource(function.file), function.class_name, root)

    def kind(argument: Argument) -> Literal["value", "fixture", "role", "unknown"]:
        if argument.name in roles:
            return "role"
        if argument.name in given or argument.default_text is not None:
            return "value"
        if argument.name in fixtures:
            return "fixture"
        return "role" if argument.name in station_roles else "unknown"

    return [a.model_copy(update={"kind": kind(a)}) for a in function.arguments]


def module_file(target: str, root: Path) -> Path | None:
    """The file of a ``path/to/file.py`` or ``package.module`` reference. Nothing is imported,
    parent packages included. ``None`` for a module that is not Python source.

    Raises:
        LookupError: there is no such file or module.
    """
    if "/" in target or target.endswith(".py"):
        file = (root / target).resolve()
        if not file.is_file():
            raise LookupError(f"no file {target}")
        return file
    first, *rest = target.split(".")
    loaded = sys.modules.get(first)
    spec = getattr(loaded, "__spec__", None)
    for finder in sys.meta_path if spec is None else ():
        find = getattr(finder, "find_spec", None)
        spec = find(first, None) if find else None
        if spec is not None:
            break
    if spec is None:
        raise LookupError(f"no module {target}: No module named {first!r}")
    file = Path(spec.origin) if spec.origin and spec.origin.endswith(".py") else None
    folders = [Path(entry) for entry in spec.submodule_search_locations or ()]
    name = first
    # Below the top, the folders are looked in directly: a finder would import the parents.
    for part in rest:
        if not folders:
            raise LookupError(f"no module {target}: {name!r} is not a package")
        name = f"{name}.{part}"
        packages = [folder / part for folder in folders if (folder / part).is_dir()]
        regular = next((p for p in packages if (p / "__init__.py").is_file()), None)
        module = next((f for folder in folders if (f := folder / f"{part}.py").is_file()), None)
        if regular is not None:
            file, folders = regular / "__init__.py", [regular]
        elif module is not None:
            file, folders = module, []
        elif packages:
            file, folders = None, packages
        else:
            raise LookupError(f"no module {target}: No module named {name!r}")
    return file.resolve() if file else None


_Read = Callable[[Path | None], None]
"""Told each file an answer depends on before it is read, or ``None`` for an answer that no
file's change would show."""


def _in_project(path: Path, root: Path) -> bool:
    path = path.resolve()
    return path.is_relative_to(root.resolve()) and "site-packages" not in path.parts


def _makes_modules(file: Path | None) -> bool:
    """Whether a package's ``__init__.py`` may give it modules that no file shows."""
    if file is None:
        return False
    try:
        text = file.read_bytes()
    except OSError:
        return True
    return b"__path__" in text or b"sys.modules" in text


def _project_module(module_path: str, root: Path, on_file: _Read) -> Path | None:
    """The source file of a driver's module when it is the project's own; ``None`` when it is
    installed or cannot be read for certain.

    Raises:
        ModuleNotFoundError: importing it from *root* would certainly fail.
    """
    first, *rest = module_path.split(".")
    if first in sys.builtin_module_names:
        return None
    importlib.invalidate_caches()
    spec = importlib.machinery.PathFinder.find_spec(first, [str(root), *sys.path])
    for finder in sys.meta_path if spec is None else ():
        find = getattr(finder, "find_spec", None)
        spec = find(first, None) if find else None
        if spec is not None:
            break
    if spec is None:
        on_file(None)  # an install gives it
        raise ModuleNotFoundError(f"No module named {first!r}")
    file = Path(spec.origin) if spec.origin and spec.origin.endswith(".py") else None
    folders = [Path(entry) for entry in spec.submodule_search_locations or ()]
    places = folders or ([file] if file else [])
    if not places or not all(_in_project(place, root) for place in places):
        for place in places:
            on_file(place)
        return None
    name = first
    for part in rest:
        if not folders:
            raise ModuleNotFoundError(f"No module named '{name}.{part}'; {name!r} is not a package")
        name = f"{name}.{part}"
        packages = [folder / part for folder in folders if (folder / part).is_dir()]
        regular = next((p for p in packages if (p / "__init__.py").is_file()), None)
        module = next((f for folder in folders if (f := folder / f"{part}.py").is_file()), None)
        compiled = [*importlib.machinery.EXTENSION_SUFFIXES, ".pyc"]
        if regular is not None:
            file, folders = regular / "__init__.py", [regular]
        elif any((folder / f"{part}{end}").is_file() for folder in folders for end in compiled):
            return None
        elif module is not None:
            file, folders = module, []
        elif packages:
            file, folders = None, packages
        elif _makes_modules(file):
            return None
        else:
            raise ModuleNotFoundError(f"No module named {name!r}")
    return file


# What can give a module a name that its text does not show.
_HIDDEN_NAMES = frozenset({"setattr", "exec", "eval", "vars", "globals"})


def _hides_names(tree: ast.Module) -> bool:
    return any(
        isinstance(node, ast.Global)
        or (isinstance(node, ast.Name) and node.id in _HIDDEN_NAMES)
        or (isinstance(node, ast.Attribute) and node.attr in ("modules", "__dict__"))
        for node in ast.walk(tree)
    )


def find_class(driver_path: str, root: Path, on_file: _Read = lambda _: None) -> None:
    """Look for the class of a ``package.module.Class`` driver in the project's code, running
    none of it. An installed module, and one that cannot be read for certain, is not judged.

    Raises:
        ImportError, AttributeError, ValueError: what importing it would certainly raise.
    """
    module_path, class_name = driver_path.rsplit(".", 1)
    if not module_path or module_path.startswith("."):
        return
    file = _project_module(module_path, root, on_file)
    if file is None:
        return
    on_file(file)
    try:
        tree = parse_file(file)
    except (OSError, SyntaxError, ValueError):
        return
    scope = _Scope(tree.body)
    if class_name in scope.names or scope.dynamic or _hides_names(tree):
        return
    folder = file.parent
    if file.name == "__init__.py" and (
        (folder / f"{class_name}.py").is_file() or (folder / class_name).is_dir()
    ):
        return
    raise AttributeError(f"module {module_path!r} has no attribute {class_name!r}")


def _stand_in(function: TestFunction) -> Callable[..., None]:
    """A function with a test's signature and source, for the checks that read them."""

    def test(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("a test that was only read cannot be run")

    test.__signature__ = function.signature  # type: ignore[attr-defined]
    test.tk_source = lambda: ast.unparse(function.node)  # type: ignore[attr-defined]
    return test


def limit_names(marks: Iterable[pytest.Mark]) -> frozenset[str]:
    """The measurement names that the ``testerkit_limits`` markers in *marks* state."""
    return frozenset(n for m in marks if m.name == "testerkit_limits" for n in m.kwargs)


def _nothing_read() -> CodeLayers:
    """The layers of a test whose markers were not looked at."""
    return CodeLayers(partial=True, unread=dict.fromkeys(CODE_FIELDS, ""))


def _from_root(where: str, root: Path) -> str:
    """A marker's ``file:line`` with the file named from the project's folder."""
    path, _, line = where.rpartition(":")
    if path and Path(path).resolve().is_relative_to(root.resolve()):
        return f"{Path(path).resolve().relative_to(root.resolve()).as_posix()}:{line}"
    return where


def source_loader(
    root: Path,
    on_file: _Read = lambda _: None,
    *,
    read: Callable[[Path], TestSource] = TestSource,
    of_a_step: bool = True,
) -> Callable[[CodeStep], tuple[Callable[..., Any] | None, CodeLayers]]:
    """A ``load_test`` for ``check_sequence`` that reads each step's test and runs nothing.
    ``of_a_step=False`` reads a test as a run without a sequence takes it.

    What it cannot read is ``CodeLayers.partial``, and no function when the arguments are not
    known. Each file is read once. *on_file* is told what the answers depend on.
    """
    # The plugin package imports the run's hooks, which import a user of this module.
    from testerkit.pytest_plugin.step_code import code_layers

    sources: dict[Path, TestSource] = {}

    def load(step: CodeStep) -> tuple[Callable[..., Any] | None, CodeLayers]:
        target, _, rest = step.test.partition("::")
        by_path = "/" in target or target.endswith(".py")
        if by_path:
            on_file((root / target).resolve())
        try:
            file = module_file(target, root)
        except LookupError:
            if not by_path:
                on_file(None)
            raise
        if file is None:
            on_file(None)
            return None, _nothing_read()
        on_file(file)
        source = sources.get(file)
        if source is None:
            try:
                source = sources[file] = read(file)
            except (OSError, SyntaxError, ValueError) as exc:
                if isinstance(exc, SyntaxError):
                    exc.filename = str(file)
                how = "does not import" if by_path else None
                problem = f"{target} {how}" if how else f"no module {target}"
                raise LookupError(f"{problem}: {exc}") from exc
        try:
            function, certain = source.find(target, rest)
        except ClassNotATest:
            if not isinstance(step, ActionStep):
                raise
            return None, _nothing_read()  # an action may call a class
        if function is None or not certain:
            return None, _nothing_read()
        markers, shared = function.markers, function.node_markers
        shared_limits = limit_names(markers[:shared]) - limit_names(markers[shared:])
        if of_a_step:
            markers = [*for_a_step(markers[:shared]), *markers[shared:]]
        code = code_layers(markers, step.test)
        code.shared_limits = shared_limits
        code.unread = {name: _from_root(at, root) for name, at in code.unread.items()}
        code.partial = not (function.markers_read and function.signature_read)
        code.fixtures = visible_fixtures(source, function.class_name, root, on_file, read=read)
        return _stand_in(function) if function.signature_read else None, code

    return load
