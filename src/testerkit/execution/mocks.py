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

import warnings
from collections.abc import Callable
from difflib import get_close_matches
from typing import Any

from testerkit.instruments.lifecycle import load_driver_class
from testerkit.instruments.mocks import stand_in_replaces, stand_in_values
from testerkit.instruments.proxy import testerkit_calls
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
            _warn_on_unknown_driver_name(target, fixture_value, attr)
        before = held[attr] if held is not None and had else None
        patcher = _patch.object(fixture_value, attr, **entry.patch_kwargs())
        with testerkit_calls():  # the patch reads the driver to put it back later
            patcher.start()
        register_cleanup(_undo(patcher, held, attr, had, before))


def _warn_on_unknown_driver_name(target: str, stand_in: object, attr: str) -> None:
    """Warn about a mock of a name the replaced driver's class does not have.

    A stand-in answers to any name, so a misspelled one would fake nothing. Nothing can be
    checked without an importable driver class, or for a class that makes up attributes.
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
    if any("__getattr__" in vars(c) for c in driver.__mro__[:-1]):
        return
    close = get_close_matches(attr, [n for n in dir(driver) if not n.startswith("_")], n=1)
    meant = f" (closest name: {close[0]!r})" if close else ""
    warnings.warn(
        f"mocks target {target!r}: driver class {driver_path} has no attribute {attr!r}{meant}. "
        "The mock is installed. A driver may also set the name when it starts, in which case "
        "ignore this warning.",
        stacklevel=3,
    )


def _undo(
    patcher: Any, held: dict[str, Any] | None, attr: str, had: bool, before: Any
) -> Callable[[], None]:
    """Stop *patcher*, then put back what the stand-in's table held for *attr*, if it held one."""

    def undo() -> None:
        with testerkit_calls():
            patcher.stop()
        if held is not None and had:
            held[attr] = before

    return undo
