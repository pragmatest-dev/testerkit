"""A pytest internal TesterKit still reads: the fixture definitions visible to a node.

pytest has no public way to ask, while collecting, whether a fixture of some name is defined
for a node, or what scope and arguments a fixture has. Two load-time checks of a sequence
need that, and so does a class's reservation, so all read
``session._fixturemanager.getfixturedefs`` here and nowhere else:

* :func:`fixture_is_defined` - an argument of a step's test that gets no value must be a
  fixture, checked before any step runs (Y21).
* :func:`wider_requesters` - a fixture that lives longer than one test cannot follow a role
  the step re-points (Y156).
* :func:`long_lived_fixtures_taking` - which of the user's fixtures that live longer than one
  test take a given fixture (a role), directly or through other fixtures.

One more reads a private pytest name, for the reservation a test takes before its fixtures
set up:

* :func:`finish_interrupted_start` - run what an interrupted fixture start had registered, so the
  fixture can start again (``FixtureDef.cached_result`` and ``finish``).
* :func:`make_output_tolerant` - keep going when the pipe or terminal that reads pytest's
  output closes (public ``config.get_terminal_writer()`` only).
* :func:`restore_suspended_finalizers` - put back a rerun's set-aside teardowns when a stop
  ends the run in the wait before the rerun.
* :func:`merge_suspended_finalizers` - keep a rerun's fixture teardowns when
  pytest-rerunfailures sets the failed attempt's aside (``session._setupstate``).

One reads how pytest judges a skip mark, for a value that a ``vectors`` loop leaves out:

* :func:`skip_reason_of` - pytest's own reading of ``skip`` and ``skipif``
  (``_pytest.skipping.evaluate_skip_marks``).

The only other private pytest use turns the assertion-pass hook on and tags the cache of
rewritten test files (``pytest_load_initial_conftests`` in ``hooks.py``).
``tests/test_conventions.py`` lists them all and fails on any other
private pytest name in ``src/``.

Each is safe to lose (Y218 (196), (200)). Without the fixture lookup, both checks pass
everything, and pytest itself reports the mistake when the step starts, after earlier steps
have run. Without ``_setupstate``, a rerun after a failed reservation may leave a class, module
or session fixture its attempt set up without a teardown.
"""

from __future__ import annotations

import inspect
import sys
from collections.abc import Collection
from pathlib import Path
from types import CodeType, SimpleNamespace
from typing import Any

import pytest
from _pytest.skipping import evaluate_skip_marks

from testerkit.execution.dead_output import DEAD_OUTPUT


def skip_reason_of(item: pytest.Item, marks: Collection[pytest.Mark]) -> str | None:
    """Why *marks* would skip *item*, as pytest judges ``skip`` and ``skipif``; None if not."""
    marked = SimpleNamespace(
        iter_markers=lambda name: (mark for mark in marks if mark.name == name),
        config=item.config,
        ihook=item.ihook,
        obj=getattr(item, "obj", None),
    )
    skip = evaluate_skip_marks(marked)  # type: ignore[arg-type]
    return skip.reason if skip else None


def _definitions(node: pytest.Collector | pytest.Item, name: str) -> tuple[Any, ...] | None:
    """The definitions of fixture *name* visible to *node* (conftest, module, class, plugin).

    ``None`` when this pytest cannot be asked.
    """
    try:
        manager = node.session._fixturemanager  # type: ignore[attr-defined]
        return tuple(manager.getfixturedefs(name, node) or ())
    except (AttributeError, TypeError):
        return None


def is_projects_own(node: pytest.Collector | pytest.Item, name: str) -> bool:
    """True when the fixture *name* that *node* gets is the project's own and never leads to
    TesterKit's of that name. ``False`` when pytest cannot be asked.

    A project may name a fixture after one of TesterKit's. One that asks for the name it
    replaces, itself or through other fixtures, still uses TesterKit's.
    """
    return bool(_definitions(node, name)) and name not in _reached(node, name)


def testerkit_fixtures(item: pytest.Item, names: Collection[str]) -> set[str]:
    """The fixtures among *names* that are TesterKit's and that *item*'s fixtures lead to."""
    wanted = set(names)
    found: set[str] = set()
    for root in getattr(item, "fixturenames", ()):
        if _definitions(item, root) is None:
            found |= {root} & wanted  # pytest cannot be asked: the name says it
        else:
            found |= _reached(item, root) & wanted
    return found


# Not a test, whatever its name says to pytest.
testerkit_fixtures.__test__ = False  # type: ignore[attr-defined]


def _reached(node: pytest.Collector | pytest.Item, root: str) -> set[str]:
    """The names of TesterKit's fixtures that setting up fixture *root* leads to.

    Follows the arguments in pytest's order of overriding: a name asked for again on the way
    down gets the next definition out. A fixture that replaces one of TesterKit's also asks
    for what it names in its code, when it takes ``request``.
    """
    definitions = _definitions(node, root)
    if not definitions:
        return set()
    replaces = any(_is_testerkits(definition) for definition in definitions)
    found: set[str] = set()
    seen: set[tuple[str, int]] = set()

    def follow(name: str, above: tuple[str, ...]) -> None:
        depth = above.count(name)
        definitions = _definitions(node, name) or ()
        if (name, depth) in seen or depth >= len(definitions):
            return
        seen.add((name, depth))
        definition = definitions[-1 - depth]
        if _is_testerkits(definition):
            found.add(name)
            return
        asked = list(definition.argnames)
        code = getattr(definition.func, "__code__", None)
        if replaces and "request" in asked and code is not None:
            asked += _constants(code)
        for other in asked:
            follow(other, (*above, name))

    follow(root, ())
    return found


def _constants(value: Any) -> list[str]:
    """The strings written in a function's code, its nested functions included."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, CodeType):
        value = value.co_consts
    if isinstance(value, tuple | frozenset):
        return [found for entry in value for found in _constants(entry)]
    return []


def request_gets_testerkits(request: Any, item: pytest.Item, name: str) -> bool:
    """True when ``request.getfixturevalue(name)`` comes from the project's own fixture *name*
    and gets the one of TesterKit's that it replaces.

    With two of the project's own over TesterKit's, it cannot be told which one asks: ``False``.
    """
    definitions = _definitions(item, name) or ()
    return (
        getattr(request, "fixturename", None) == name
        and len(definitions) > 1
        and _is_testerkits(definitions[-2])
    )


def fixture_is_defined(node: pytest.Collector | pytest.Item, name: str) -> bool:
    """True when a fixture called *name* is visible to *node*, or when pytest cannot be asked."""
    definitions = _definitions(node, name)
    return definitions is None or bool(definitions)


def conftest_definition(node: pytest.Collector | pytest.Item, name: str) -> str | None:
    """The ``conftest.py`` that gives *node* its own fixture *name* beside TesterKit's.

    The ``conftest.py`` may define the fixture or import it: the loaded one that holds its
    function is the answer.
    """
    functions = [d.func for d in _definitions(node, name) or () if not _is_testerkits(d)]
    if not functions:
        return None
    for module in node.config.pluginmanager.get_plugins():
        file = str(getattr(module, "__file__", None) or "")
        if Path(file).name != "conftest.py":
            continue
        for value in list(vars(module).values()):
            held = getattr(value, "__wrapped__", value)
            if any(held is function for function in functions):
                return file
    return None


def user_asks_for(item: pytest.Item, name: str) -> bool:
    """True when the test or a fixture that isn't TesterKit's asks for fixture *name*; one
    that only TesterKit's own fixtures pull in is not. True when pytest cannot be asked."""
    if is_projects_own(item, name):
        return False
    function = getattr(item, "function", None)
    closure = getattr(item, "fixturenames", ())
    if function is None:
        return name in closure
    arguments = inspect.signature(function).parameters
    # A prompt step's body takes TesterKit's own name for ``context``.
    taken = name in arguments or f"_testerkit_{name}" in arguments
    if taken or any(name in m.args for m in item.iter_markers("usefixtures")):
        return True
    for other in closure:
        definitions = _definitions(item, other)
        if definitions and not _is_testerkits(definitions[-1]) and name in definitions[-1].argnames:
            return True
    return False


def test_file_definition(item: pytest.Item, name: str) -> tuple[str, str | None] | None:
    """The test file, and the test class if in one, that gives *item* its own fixture *name*
    beside TesterKit's: written there or imported there."""
    module = item.getparent(pytest.Module)
    if module is None:
        return None
    for definition in _definitions(item, name) or ():
        if _is_testerkits(definition):
            continue
        baseid = str(getattr(definition, "baseid", ""))
        if baseid == module.nodeid or baseid.startswith(f"{module.nodeid}::"):
            inside = baseid[len(module.nodeid) :].lstrip(":")
            return str(module.path), inside or None
    return None


# Not a test, whatever its name says to pytest.
test_file_definition.__test__ = False  # type: ignore[attr-defined]


def wider_requesters(item: pytest.Function, name: str) -> list[str]:
    """The fixtures *item* sets up that request *name* and live longer than one test."""
    return [
        other
        for other in item.fixturenames
        if other != name
        and any(
            name in definition.argnames and definition.scope != "function"
            for definition in _definitions(item, other) or ()
        )
    ]


def finish_interrupted_start(fixturedef: Any, request: Any) -> None:
    """Run, once, the finalizers that a fixture start which was interrupted had registered.

    Call it where the start raised. pytest keeps a value or an ``Exception`` for a fixture and
    nothing for anything else (Ctrl-C, a time limit): ``finish`` then does nothing, the
    finalizers stay, and asking for the fixture again fails pytest's own check that none are
    left. A result is put in place so that ``finish`` runs them; it forgets result and
    finalizers, and the fixture starts again when it is next asked for.
    """
    if fixturedef.cached_result is None:
        fixturedef.cached_result = (None, None, None)
        fixturedef.finish(request)


def restore_suspended_finalizers(item: pytest.Item) -> bool:
    """Put back the teardowns pytest-rerunfailures set aside for *item*'s rerun, when the rerun
    will not happen (a stop). True when there were some. It leaves what the rerun's own attempt
    set up in place, so one teardown covers both."""
    plugin = sys.modules.get("pytest_rerunfailures")
    held = getattr(plugin, "suspended_finalizers", None)
    if not getattr(item, "_finalizers_suspended", False) or not isinstance(held, dict) or not held:
        return False
    merge_suspended_finalizers(item.session)
    item._finalizers_suspended = False  # type: ignore[attr-defined]
    item.session._setupstate.stack.update(held)  # type: ignore[attr-defined]
    held.clear()
    return True


def make_output_tolerant(config: pytest.Config) -> None:
    """Let the run go on when what reads its output (``| tee``, a terminal) has gone: pytest's
    terminal writer would raise ``BrokenPipeError``, or ``EIO`` for a terminal, at its next line
    and end the loop.

    Uses only the writer's public ``write`` and ``flush``, which every other method of it calls.
    """
    writer = config.get_terminal_writer()
    gone = False
    write, flush = writer.write, writer.flush

    def quiet_write(msg: str, **kwargs: Any) -> None:
        nonlocal gone
        if not gone:
            try:
                write(msg, **kwargs)
            except OSError as exc:
                if exc.errno not in DEAD_OUTPUT:
                    raise
                gone = True

    def quiet_flush() -> None:
        nonlocal gone
        if not gone:
            try:
                flush()
            except OSError as exc:
                if exc.errno not in DEAD_OUTPUT:
                    raise
                gone = True

    writer.write = quiet_write  # type: ignore[method-assign]
    writer.flush = quiet_flush  # type: ignore[method-assign]


def _is_testerkits(definition: Any) -> bool:
    """True for a fixture TesterKit's own plugin defines (the role fixtures, ``pins``, the run)."""
    return str(getattr(definition.func, "__module__", "")).startswith("testerkit.")


def long_lived_fixtures_taking(
    item: pytest.Item, wanted: Collection[str], scopes: Collection[str]
) -> list[tuple[str, str, frozenset[str]]]:
    """The user's fixtures of *item* in one of *scopes* that take any of *wanted*.

    Returns ``(fixture name, scope, the wanted names it takes)``. A fixture takes a name when it
    requests it, or requests another fixture (of any scope) that takes it. TesterKit's own
    fixtures never count by themselves: only a user's fixture that takes one of *wanted*.
    """

    def active(name: str) -> Any:
        definitions = _definitions(item, name)
        return definitions[-1] if definitions else None

    def takes(name: str, seen: set[str]) -> set[str]:
        definition = active(name)
        if definition is None or name in seen or _is_testerkits(definition):
            return set()
        seen.add(name)
        found: set[str] = set()
        for arg in definition.argnames:
            if arg in wanted:
                found.add(arg)
            else:
                found |= takes(arg, seen)
        return found

    result: list[tuple[str, str, frozenset[str]]] = []
    if not isinstance(item, pytest.Function):
        return result
    for name in item.fixturenames:
        definition = active(name)
        if definition is None or _is_testerkits(definition) or definition.scope not in scopes:
            continue
        found = takes(name, set())
        if found:
            result.append((name, definition.scope, frozenset(found)))
    return result


def merge_suspended_finalizers(session: pytest.Session) -> None:
    """Keep the teardown of a fixture a rerun set up, when pytest-rerunfailures has set aside the
    teardown of the failed attempt.

    The plugin sets a scope's teardown aside for the rerun and puts the *old* one back at the
    end, over the one the rerun filled: a class, module or session fixture first set up by the
    rerun (which a setup that failed early leaves for it) would never be torn down. This adds
    what the current attempt registered to what was set aside. Call it before the attempt's
    teardown. Does nothing when the plugin is not loaded or nothing is set aside.
    """
    plugin = sys.modules.get("pytest_rerunfailures")
    held = getattr(plugin, "suspended_finalizers", None)
    if not isinstance(held, dict) or not held:
        return
    stack = getattr(getattr(session, "_setupstate", None), "stack", None)
    if not isinstance(stack, dict):
        return
    for key, (old, _) in held.items():
        current = stack.get(key)
        if current is not None and current[0] is not old:
            old.extend(finalizer for finalizer in current[0] if finalizer not in old)
