"""Runner-neutral mock installation.

Given a merged dict of ``{target: MockEntry}`` and runner-specific
callbacks for fixture resolution + cleanup registration, install
each mock via :func:`unittest.mock.patch.object` and bind teardown
to the runner's per-test cleanup hook.

The runner provides:

* ``resolve_fixture(name) -> Any | None`` — return the fixture value,
  or ``None`` if it doesn't exist on this test (callback emits a
  warning and skips).
* ``register_cleanup(callable)`` — register a zero-arg cleanup that
  fires when the test completes (pytest: ``request.addfinalizer``;
  unittest: ``addCleanup``; OpenHTF: phase teardown).

This module owns the unittest.mock interaction so each runner can
share the same mock-lifecycle without copy-pasting.
"""

from __future__ import annotations

import ast
import inspect
import textwrap
import warnings
from abc import ABCMeta
from collections.abc import Callable
from functools import cached_property
from types import FunctionType, GetSetDescriptorType, MemberDescriptorType
from typing import Any

from testerkit.instruments.lifecycle import load_driver_class
from testerkit.instruments.mocks import stand_in_replaces, stand_in_values
from testerkit.models.test_config import MockEntry
from testerkit.store import resolve_catalog_ref


def install_mocks(
    by_target: dict[str, MockEntry],
    *,
    resolve_fixture: Callable[[str], Any],
    register_cleanup: Callable[[Callable[[], None]], None],
    fixture_lookup_error: type[Exception] = LookupError,
) -> None:
    """Install each mock and register its teardown.

    ``by_target`` is the de-duplicated merged map (later scopes
    overwrite earlier ones by target — caller does the cascade).
    Each :class:`MockEntry`'s ``target`` is ``"<fixture>.<attr>"``;
    the callback resolves the fixture, this function patches the
    attribute and binds cleanup. Missing fixtures emit a warning
    (caught via ``fixture_lookup_error`` from the runner's host) and
    skip — a typo in ``target`` shouldn't fail the run, just record.
    """
    from unittest.mock import patch as _patch

    for target, entry in by_target.items():
        fixture_name, _, attr = target.partition(".")
        try:
            fixture_value = resolve_fixture(fixture_name)
        except fixture_lookup_error:
            warnings.warn(
                f"testerkit_mocks target {target!r}: fixture {fixture_name!r} not "
                "found on this test — mock skipped. Check the entry `target:` "
                "matches a fixture in the test's signature.",
                stacklevel=2,
            )
            continue
        # A stand-in keeps its station value in a table the patch's undo only deletes from.
        held = stand_in_values(fixture_value)
        had = held is not None and attr in held
        if held is not None and not had:
            _require_driver_attribute(target, fixture_value, attr)
        before = held[attr] if held is not None and had else None
        patcher = _patch.object(fixture_value, attr, **entry.patch_kwargs())
        patcher.start()
        register_cleanup(_undo(patcher, held, attr, had, before))


def _require_driver_attribute(target: str, stand_in: object, attr: str) -> None:
    """Refuse a mock of something the replaced driver certainly does not have.

    A stand-in answers to any name, so a misspelled one would fake nothing. The driver is not
    created, so a name is refused only when its class shows every name an instance can have
    (:func:`_instance_names`); otherwise the mock is installed.
    """
    driver_path, definition_ref = stand_in_replaces(stand_in)
    try:
        if not driver_path and definition_ref:
            definition = resolve_catalog_ref(definition_ref)
            driver_path = definition.driver if definition is not None else None
        driver = load_driver_class(driver_path)
    except Exception:  # a vendor library may fail to import in any way on a bench without it
        return
    if not isinstance(driver, type) or hasattr(driver, attr):
        return
    names = _instance_names(driver)
    if names is None or attr in names:
        return
    raise AttributeError(
        f"mocks target {target!r}: driver {driver_path} has no attribute {attr!r}: its class "
        "does not define it and its methods never set it. Fix the spelling."
    )


# Anything here can give an instance a name that its class's source does not spell out.
_MAKES_NAMES = ("__getattr__", "__getattribute__", "__setattr__", "__new__", "__init_subclass__")
_REACHES_NAMES = {"setattr", "vars", "exec", "eval", "globals", "locals", "__dict__", "__class__"}
_PLAIN_DECORATORS = {
    "property",
    "staticmethod",
    "classmethod",
    "cached_property",
    "abstractmethod",
    "setter",
    "deleter",
    "dataclass",
}
_PLAIN_DESCRIPTORS = (
    FunctionType,
    property,
    staticmethod,
    classmethod,
    cached_property,
    MemberDescriptorType,
    GetSetDescriptorType,
)


def _instance_names(driver: type) -> set[str] | None:
    """The names the methods of *driver* and its bases set on ``self``, or declare.

    None when the source cannot settle it: a metaclass, a hook or descriptor that makes up
    attributes, an unfamiliar decorator, ``setattr`` and its like, ``self`` handed to other
    code, or source that cannot be read (a compiled or generated class).
    """
    names: set[str] = set()
    for klass in driver.__mro__[:-1]:
        if type(klass) not in (type, ABCMeta) or any(hook in vars(klass) for hook in _MAKES_NAMES):
            return None
        for value in vars(klass).values():
            if hasattr(type(value), "__get__") and not isinstance(value, _PLAIN_DESCRIPTORS):
                return None
            # A function written outside the class may set names its source does not show.
            if not all(_written_in(klass, function) for function in _functions_of(value)):
                return None
        try:
            body = ast.parse(textwrap.dedent(inspect.getsource(klass))).body[0]
        except (OSError, TypeError, SyntaxError):
            return None
        if not isinstance(body, ast.ClassDef) or not _names_set_in(body, names):
            return None
    return names


def _functions_of(value: object) -> list[object]:
    """The functions a class attribute runs."""
    if isinstance(value, property):
        return [f for f in (value.fget, value.fset, value.fdel) if f is not None]
    if isinstance(value, staticmethod | classmethod):
        return [value.__func__]
    if isinstance(value, cached_property):
        return [value.func]
    return [value] if isinstance(value, FunctionType) else []


def _written_in(klass: type, function: object) -> bool:
    qualname = getattr(function, "__qualname__", "")
    return qualname.rpartition(".")[0] == klass.__qualname__


def _names_set_in(cls: ast.ClassDef, names: set[str]) -> bool:
    """Add the names *cls* declares or sets on ``self`` to *names*; False when it cannot tell."""
    for node in ast.walk(cls):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            for decorator in node.decorator_list:
                named = decorator.func if isinstance(decorator, ast.Call) else decorator
                last = getattr(named, "attr", getattr(named, "id", None))
                if last not in _PLAIN_DECORATORS:
                    return False
        if isinstance(node, ast.Name) and node.id in _REACHES_NAMES:
            return False
        if isinstance(node, ast.Attribute) and node.attr in _REACHES_NAMES:
            return False
    names.update(
        node.target.id
        for node in cls.body
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)
    )
    for node in ast.walk(cls):
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        # A method may sit under an ``if`` in the class body.
        parameters = [*node.args.posonlyargs, *node.args.args]
        is_static = any(getattr(d, "id", None) == "staticmethod" for d in node.decorator_list)
        if is_static or not parameters:
            continue
        if node not in cls.body and parameters[0].arg != "self":
            continue
        itself = parameters[0].arg
        uses = [n for n in ast.walk(node) if isinstance(n, ast.Name) and n.id == itself]
        reads = [
            n
            for n in ast.walk(node)
            if isinstance(n, ast.Attribute)
            and isinstance(n.value, ast.Name)
            and n.value.id == itself
        ]
        if len(uses) != len(reads):  # self goes somewhere else, which may set names on it
            return False
        names.update(n.attr for n in reads if isinstance(n.ctx, ast.Store))
    return True


def _undo(
    patcher: Any, held: dict[str, Any] | None, attr: str, had: bool, before: Any
) -> Callable[[], None]:
    """Stop *patcher*, then put back what the stand-in's table held for *attr*, if it held one."""

    def undo() -> None:
        patcher.stop()
        if held is not None and had:
            held[attr] = before

    return undo
