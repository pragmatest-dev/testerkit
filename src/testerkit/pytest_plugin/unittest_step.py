"""A sequence step that names a method of a ``unittest.TestCase``.

pytest runs such a method through its own item class, which calls ``unittest``. A step's item is a
subclass of that class, so ``setUp``, ``tearDown``, ``setUpClass``, the cleanups, ``skipTest`` and
``expectedFailure`` behave as in a plain run.
"""

from __future__ import annotations

import functools
import inspect
import unittest
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from typing import Any

import pytest

from testerkit.execution.step_timeout import StepTimeout


def case_of(node: pytest.Collector) -> type[unittest.TestCase] | None:
    """The ``TestCase`` whose methods the class node *node* holds; ``None`` for any other node."""
    if not isinstance(node, pytest.Class):
        return None
    found = node.obj
    return found if isinstance(found, type) and issubclass(found, unittest.TestCase) else None


def case_item_class(home: pytest.Collector) -> type:
    """The class of the items pytest makes for the methods of a ``TestCase``, taken from one.

    pytest does not document it, so it is read off an item: a probe case is collected under a
    node like *home*, the class node pytest made for the step's own case. The node and its item
    are dropped, and nothing of them runs.
    """

    class Probe(unittest.TestCase):
        def test_probe(self) -> None:
            pass

    node: Any = type(home).from_parent(home.parent, name="TesterKitProbe")  # type: ignore[arg-type]
    node.obj = Probe
    return type(next(iter(node.collect())))


def _timed(
    method: Callable[..., Any], clock: Callable[[], AbstractContextManager[None]]
) -> Callable[..., Any]:
    """*method* under a clock of its own, a coroutine function still one."""
    if inspect.iscoroutinefunction(method):

        @functools.wraps(method)
        async def awaited() -> Any:
            with clock():
                return await method()

        return awaited

    @functools.wraps(method)
    def called() -> Any:
        with clock():
            return method()

    return called


class CaseStep:
    """What a step's item adds to pytest's item of a ``TestCase`` method.

    It stands before the step's item class. The step's clock is around the method alone:
    ``setUp``, ``tearDown`` and the cleanups have no limit, like the fixtures of a test.
    """

    #: The method the step names. The item itself is named after the step.
    method: str

    def runtest(self: Any) -> None:
        case = self.instance
        # pytest calls the method by the item's name, and asks the class of the node above the
        # item, which is the step's node here.
        name, parent = self.name, self.parent
        self.name, self.parent = self.method, self.home
        # The step's callable, with the step's params and the vector's values.
        method = self.obj
        self.obj = _timed(method, self.step_clock)
        setattr(case, self.method, self.obj)
        try:
            super().runtest()  # type: ignore[misc]
        finally:
            self.obj = method
            self.name, self.parent = name, parent
            case.__dict__.pop(self.method, None)

    def clock_around_the_call(self) -> AbstractContextManager[None]:
        return nullcontext()

    def teardown(self: Any) -> None:
        # pytest drops the instance here, and one that was never asked for is not there to drop.
        _ = self.instance
        super().teardown()  # type: ignore[misc]

    def addExpectedFailure(self: Any, testcase: Any, rawexcinfo: Any, *args: Any) -> None:
        """A step TesterKit stopped for time is never the failure that was expected."""
        if isinstance(rawexcinfo[1], StepTimeout):
            self.addError(testcase, rawexcinfo)
        else:
            super().addExpectedFailure(testcase, rawexcinfo, *args)  # type: ignore[misc]
