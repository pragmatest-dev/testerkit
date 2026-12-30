"""A sequence step that names a method of a ``unittest.TestCase``.

pytest runs such a method through its own item class, which calls ``unittest``. A step's item is a
subclass of that class, so ``setUp``, ``tearDown``, ``setUpClass``, the cleanups, ``skipTest`` and
``expectedFailure`` behave as in a plain run.
"""

from __future__ import annotations

import contextvars
import functools
import inspect
import unittest
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from typing import Any

import pytest

from testerkit.execution.step_timeout import StepTimeout, through_subtest

# Where ``IsolatedAsyncioTestCase`` keeps the context it runs ``setUp`` and the method in: a copy
# made with the instance, which does not know the step that runs.
_ASYNC_CONTEXT = "_asyncioTestContext"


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
        for setup in ("setUp", "asyncSetUp"):
            if hasattr(case, setup):
                setattr(case, setup, _timed(getattr(case, setup), self.set_up_clock))
        if hasattr(case, _ASYNC_CONTEXT):
            # So that ``verify`` and ``measure`` record on this step.
            setattr(case, _ASYNC_CONTEXT, contextvars.copy_context())
        subtest = case.subTest
        case.subTest = lambda *args, **params: through_subtest(subtest(*args, **params))
        self._failed_subtest = None
        # The method or a ``tearDown`` ended in something of its own, which pytest holds.
        self._own_end = False
        try:
            super().runtest()  # type: ignore[misc]
            if self._needs_subtest_failure():
                self.addFailure(case, self._failed_subtest)
        finally:
            self.obj = method
            self.name, self.parent = name, parent
            for held in (self.method, "setUp", "asyncSetUp", "subTest"):
                case.__dict__.pop(held, None)

    def _needs_subtest_failure(self: Any) -> bool:
        # pytest reports a failed subtest separately. A retry needs the failure in the
        # method's own report, but a second failure would be reported as a teardown error.
        return (
            self._failed_subtest is not None
            and not self._own_end
            and self.get_closest_marker("flaky") is not None
        )

    def setup(self: Any) -> None:
        # The instance of a retry is made while the run is on. It is made in an empty context:
        # where ``unittest`` keeps a copy of it and the step's own can't be handed over,
        # ``verify`` says that no run is active rather than recording on a stale step.
        contextvars.Context().run(lambda: self.instance)
        super().setup()  # type: ignore[misc]

    def addSubTest(self: Any, test_case: Any, test: Any, exc_info: Any) -> None:
        # ``unittest`` passes a triple, pytest an ``ExceptionInfo`` for a skip, a success ``None``.
        if exc_info is not None and self._failed_subtest is None:
            left_out = (unittest.SkipTest, pytest.skip.Exception, pytest.xfail.Exception)
            kind = exc_info[0] if isinstance(exc_info, tuple) else exc_info.type
            if not issubclass(kind, left_out):
                self._failed_subtest = exc_info
        super().addSubTest(test_case, test, exc_info)  # type: ignore[misc]

    def clock_around_the_call(self) -> AbstractContextManager[None]:
        return nullcontext()

    def teardown(self: Any) -> None:
        # pytest drops the instance here, and one that was never asked for is not there to drop.
        _ = self.instance
        super().teardown()  # type: ignore[misc]

    def addError(self: Any, testcase: Any, rawexcinfo: Any) -> None:
        self._own_end = True
        super().addError(testcase, rawexcinfo)  # type: ignore[misc]

    def addFailure(self: Any, testcase: Any, rawexcinfo: Any) -> None:
        self._own_end = True
        super().addFailure(testcase, rawexcinfo)  # type: ignore[misc]

    def addSkip(self: Any, testcase: Any, reason: str, **kwargs: Any) -> None:
        # A skipped subtest is reported with its own block, not with the method.
        if testcase is self.instance:
            # Leave the method's report for the earlier failure so the retry sees it.
            if self._needs_subtest_failure():
                return
            self._own_end = True
        super().addSkip(testcase, reason, **kwargs)  # type: ignore[misc]

    def addUnexpectedSuccess(self: Any, testcase: Any, *args: Any) -> None:
        self._own_end = True
        super().addUnexpectedSuccess(testcase, *args)  # type: ignore[misc]

    def addExpectedFailure(self: Any, testcase: Any, rawexcinfo: Any, *args: Any) -> None:
        """A step TesterKit stopped for time is never the failure that was expected."""
        self._own_end = True
        if isinstance(rawexcinfo[1], StepTimeout):
            self.addError(testcase, rawexcinfo)
        else:
            super().addExpectedFailure(testcase, rawexcinfo, *args)  # type: ignore[misc]
