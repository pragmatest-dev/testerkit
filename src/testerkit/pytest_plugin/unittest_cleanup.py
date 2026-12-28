"""A ``unittest.TestCase`` keeps its cleanup when the run is stopped.

``unittest`` passes a ``KeyboardInterrupt`` straight through, without ``tearDown`` and without the
``addCleanup`` functions. They run here, once and in ``unittest``'s order, before the interrupt goes
on: ``tearDown`` only when ``setUp`` succeeded, the cleanup functions always. A stop that comes
while they run waits for them. pytest runs ``tearDownClass`` and the class cleanups itself, except
after a stop during ``setUpClass``: the class cleanups run here then.
"""

from __future__ import annotations

import unittest
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

import pytest

from testerkit.config_errors import warn
from testerkit.pytest_plugin.stop_signals import STOP_SIGNALS_KEY
from testerkit.pytest_plugin.unittest_step import case_of


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_call(item: pytest.Item) -> None:
    case = getattr(item, "instance", None)
    if isinstance(case, unittest.TestCase):
        _keep_cleanup(item, case)


@pytest.hookimpl(wrapper=True)
def pytest_fixture_setup(
    fixturedef: pytest.FixtureDef[Any], request: pytest.FixtureRequest
) -> Iterator[None]:
    try:
        return (yield)
    except KeyboardInterrupt:
        # pytest runs ``setUpClass`` in a fixture of this name, and no class cleanup after a stop.
        if fixturedef.argname.startswith("_unittest_setUpClass_fixture_"):
            # The case's own node: a step with re-pointed roles has a class node below it.
            case: Any = next(
                found
                for node in reversed(request.node.listchain())
                if (found := case_of(node)) is not None
            )
            with _cleaning_up(request.session):
                case.doClassCleanups()
            for _, failed, _ in case.tearDown_exceptions:
                _warn(request.node.nodeid, f"{type(failed).__name__}: {failed}")
        raise


@contextmanager
def _cleaning_up(session: pytest.Session) -> Iterator[None]:
    signals = session.stash.get(STOP_SIGNALS_KEY, None)
    if signals is None:
        yield
        return
    with signals.cleaning_up():
        yield


def _warn(nodeid: str, raised: str) -> None:
    """The interrupt ends the session, so pytest reports no error of a cleanup."""
    warn(f"{nodeid}: cleanup after a stop raised {raised}", stacklevel=2)


def _keep_cleanup(item: pytest.Item, case: Any) -> None:
    """Wrap the steps of *case* that ``unittest`` runs one after the other."""
    set_up, test = case._callSetUp, case._callTestMethod
    tear_down, do_cleanups = case._callTearDown, case.doCleanups
    own_tear_down = case.tearDown
    torn_down_by_stop = False

    def once() -> Any:
        # Under ``--pdb`` pytest holds ``tearDown`` back and calls it after the interrupt too.
        return None if torn_down_by_stop else own_tear_down()

    def cleanups() -> Any:
        with _cleaning_up(item.session):
            try:
                return do_cleanups()
            except KeyboardInterrupt:
                do_cleanups()  # the ones it had not come to
                raise

    def after_a_stop(*, set_up_succeeded: bool) -> None:
        nonlocal torn_down_by_stop
        outcome = case._outcome
        outcome.expecting_failure = False
        before = len(item.__dict__.get("_excinfo") or [])
        with _cleaning_up(item.session):
            if set_up_succeeded:
                with outcome.testPartExecutor(case):
                    # Held back, ``case.tearDown`` does nothing now: call it ourselves.
                    if case.tearDown is once:
                        tear_down()
                    else:
                        once()
                torn_down_by_stop = True
            cleanups()
        # Taken back from pytest: under ``--pdb`` it would report the first of them for the stop.
        errors = item.__dict__.get("_excinfo") or []
        for failed in errors[before:]:
            _warn(item.nodeid, failed.exconly())
        del errors[before:]

    def _set_up() -> None:
        try:
            set_up()
        except KeyboardInterrupt:
            after_a_stop(set_up_succeeded=False)
            raise

    def _test(method: Callable[[], Any]) -> None:
        try:
            test(method)
        except KeyboardInterrupt:
            after_a_stop(set_up_succeeded=True)
            raise

    def _tear_down() -> None:
        with _cleaning_up(item.session):
            try:
                tear_down()
            except KeyboardInterrupt:
                after_a_stop(set_up_succeeded=False)
                raise

    case.tearDown = once
    case._callSetUp, case._callTestMethod = _set_up, _test
    case._callTearDown, case.doCleanups = _tear_down, cleanups
