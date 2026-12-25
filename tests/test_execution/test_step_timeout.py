"""The step clock: one attempt of one step's body, enforced by TesterKit (Y218 (192)).

Unit tests of the clock itself; the sequence runs that use it are in
``test_sequence_step_timeout.py``.
"""

from __future__ import annotations

import ctypes
import os
import signal
import sys
import threading
import time
from collections.abc import Iterator

import pytest

from testerkit.execution import step_timeout as clocks
from testerkit.execution.step_timeout import (
    StepTimeout,
    drop_step_timeout,
    paused_step_timeout,
    restart_step_timeout,
    step_timeout,
    stop_step_timeout,
)
from testerkit.instruments.server import InstrumentServer, RemoteInstrumentProxy
from testerkit.models.test_config import PromptConfig
from testerkit.prompts import ask, set_prompt_handler
from tests.posix import needs_signals

posix_main = pytest.mark.skipif(
    not hasattr(signal, "setitimer"), reason="a signal clock needs POSIX"
)


def test_no_limit_is_no_clock() -> None:
    with step_timeout(None, "a"):
        time.sleep(0.05)


def test_the_message_names_the_step_and_the_limit() -> None:
    with pytest.raises(StepTimeout) as caught, step_timeout(0.1, "rail/a"):
        time.sleep(5)
    text = str(caught.value)
    assert "rail/a" in text
    assert "0.1" in text
    assert "timeout_seconds" in text


def test_it_is_not_an_exception_a_driver_could_swallow() -> None:
    assert not issubclass(StepTimeout, Exception)


@posix_main
def test_a_step_inside_its_limit_ends_clean_and_leaves_no_alarm() -> None:
    before = signal.getsignal(signal.SIGALRM)
    with step_timeout(5, "a"):
        pass
    assert signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0)
    assert signal.getsignal(signal.SIGALRM) == before


@posix_main
def test_a_test_that_catches_it_still_ends_in_a_timeout() -> None:
    with pytest.raises(StepTimeout), step_timeout(0.1, "a"):
        try:
            time.sleep(5)
        except StepTimeout:
            pass


@posix_main
def test_a_test_is_interrupted_once_so_its_finally_runs_to_the_end() -> None:
    reached: list[str] = []
    with pytest.raises(StepTimeout), step_timeout(0.1, "a"):
        try:
            time.sleep(5)
        finally:
            time.sleep(0.4)  # a ramp-down that outlasts the limit
            reached.append("off")
    assert reached == ["off"]


@posix_main
def test_a_test_that_catches_the_timeout_runs_on_and_still_ends_in_it() -> None:
    finished: list[str] = []
    with pytest.raises(StepTimeout, match="ran past its limit"), step_timeout(0.1, "a"):
        try:
            time.sleep(5)
        except StepTimeout:
            time.sleep(0.4)
            finished.append("done")
    assert finished == ["done"]


def test_a_thread_clock_interrupts_once_too() -> None:
    reached: list[str] = []

    def run() -> None:
        try:
            with step_timeout(0.1, "a"):
                try:
                    time.sleep(1)
                finally:
                    time.sleep(0.5)
                    reached.append("off")
        except StepTimeout:
            reached.append("timeout")

    worker = threading.Thread(target=run)
    worker.start()
    worker.join()
    assert reached == ["off", "timeout"]


@posix_main
def test_a_prompt_does_not_arm_a_clock_that_already_fired() -> None:
    with pytest.raises(StepTimeout), step_timeout(0.1, "a"):
        try:
            time.sleep(5)
        except StepTimeout:
            with paused_step_timeout():
                pass
            time.sleep(0.4)  # not interrupted again


@posix_main
def test_a_new_value_starts_a_clock_that_fired_for_the_one_before() -> None:
    values: list[int] = []
    with pytest.raises(StepTimeout), step_timeout(0.1, "a"):
        for value in (1, 2):
            restart_step_timeout()
            try:
                time.sleep(5)
            except StepTimeout:
                values.append(value)
    assert values == [1, 2]


@posix_main
def test_ctrl_c_in_the_body_is_not_replaced_and_leaves_no_alarm() -> None:
    with pytest.raises(KeyboardInterrupt), step_timeout(5, "a"):
        raise KeyboardInterrupt
    assert signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0)


@posix_main
def test_a_stop_after_a_catch_wins_over_the_timeout() -> None:
    with pytest.raises(KeyboardInterrupt), step_timeout(0.1, "a"):
        try:
            time.sleep(5)
        except StepTimeout:
            raise KeyboardInterrupt from None


@posix_main
def test_an_error_of_the_body_is_not_replaced() -> None:
    with pytest.raises(ValueError, match="boom"), step_timeout(5, "a"):
        raise ValueError("boom")


@posix_main
def test_an_alarm_set_before_comes_back_after() -> None:
    seen: list[int] = []
    old = signal.signal(signal.SIGALRM, lambda *_: seen.append(1))
    signal.setitimer(signal.ITIMER_REAL, 30)
    try:
        with step_timeout(5, "a"):
            pass
        assert signal.getsignal(signal.SIGALRM) is not signal.SIG_DFL
        remaining, _ = signal.getitimer(signal.ITIMER_REAL)
        assert 0 < remaining <= 30
        signal.setitimer(signal.ITIMER_REAL, 0.05)
        time.sleep(0.2)
        assert seen == [1]
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)


def _spin(seconds: float) -> None:
    """A busy loop in a function of its own. On CPython 3.13 (issue #130279) an interruption on
    a ``while`` loop's back-jump skips every handler in the loop's own function; callers'
    handlers, the ones a test here is about, still run."""
    deadline = time.perf_counter() + seconds
    while time.perf_counter() < deadline:
        pass


@posix_main
def test_a_timeout_just_as_the_step_ends_is_one_clean_result_either_way() -> None:
    """Whichever side wins, the step ends once, no alarm outlives it and none fires later."""
    timed_out = 0  # either result is fine
    for i in range(3000):
        try:
            try:
                with step_timeout(0.0002, "a"):
                    _spin(0.00015 + (i % 60) * 1e-6)
            finally:
                stop_step_timeout()
        except StepTimeout:
            timed_out += 1
        assert signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0)
    time.sleep(0.05)


def test_a_clock_whose_lock_an_interruption_left_taken_still_stops() -> None:
    """A firing between taking the lock and the ``with`` beginning leaves it taken by the thread
    that stops the clock again: that must not wait for itself for ever."""

    def stop_twice() -> None:
        clock = clocks._Clock("a", 5, None)
        clock._lock.acquire()
        clock.stop()

    stopping = threading.Thread(target=stop_twice, daemon=True)
    stopping.start()
    stopping.join(5)
    assert not stopping.is_alive()


@posix_main
def test_a_prompt_pauses_the_clock() -> None:
    def handler(_config: PromptConfig) -> str:
        time.sleep(0.4)
        return "ok"

    set_prompt_handler(handler)
    try:
        with step_timeout(0.3, "a"):
            ask(PromptConfig(message="go"))
    finally:
        set_prompt_handler(None)


@posix_main
def test_the_time_left_before_a_prompt_still_counts_after_it() -> None:
    with pytest.raises(StepTimeout), step_timeout(0.3, "a"):
        with paused_step_timeout():
            time.sleep(0.5)
        time.sleep(5)


@posix_main
def test_a_stop_in_a_prompt_does_not_re_arm_the_clock() -> None:
    with pytest.raises(KeyboardInterrupt), step_timeout(0.2, "a"):
        with paused_step_timeout():
            raise KeyboardInterrupt
    assert signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0)


def test_off_the_main_thread_a_thread_exception_stops_a_busy_step() -> None:
    result: list[BaseException | None] = []

    def run() -> None:
        try:
            with step_timeout(0.1, "t"):
                _spin(30)
        except StepTimeout as exc:
            result.append(exc)

    worker = threading.Thread(target=run)
    worker.start()
    worker.join(10)
    assert not worker.is_alive()
    assert "'t'" in str(result[0])
    assert "0.1" in str(result[0])


def test_off_the_main_thread_a_step_inside_its_limit_ends_clean() -> None:
    done: list[bool] = []

    def run() -> None:
        with step_timeout(5, "t"):
            pass
        time.sleep(0.05)
        done.append(True)

    worker = threading.Thread(target=run)
    worker.start()
    worker.join(10)
    assert done == [True]


@posix_main
def test_a_stop_is_never_replaced_by_the_timeout_while_it_unwinds() -> None:
    """A Ctrl-C ends the clock the moment it arrives: a ``finally:`` that outlasts the limit
    does not turn it into a timeout."""
    before = signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        with pytest.raises(KeyboardInterrupt), step_timeout(0.2, "a"):
            try:
                os.kill(os.getpid(), signal.SIGINT)
                time.sleep(5)
            finally:
                time.sleep(0.6)
        assert signal.getsignal(signal.SIGINT) is signal.default_int_handler
        assert signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0)
    finally:
        signal.signal(signal.SIGINT, before)


@posix_main
def test_a_handler_installed_during_the_step_is_not_overwritten_when_the_clock_ends() -> None:
    before = signal.signal(signal.SIGINT, signal.default_int_handler)
    other = lambda *_: None  # noqa: E731
    try:
        with step_timeout(5, "a"):
            signal.signal(signal.SIGINT, other)
        assert signal.getsignal(signal.SIGINT) is other
    finally:
        signal.signal(signal.SIGINT, before)


@posix_main
def test_a_limit_too_small_to_matter_still_ends_the_step_and_leaves_the_process_whole() -> None:
    for _ in range(20):
        with pytest.raises(StepTimeout) as caught, step_timeout(1e-9, "a"):
            time.sleep(0.2)
        assert "limit of 1e-09 s" in str(caught.value)
    assert signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0)


def test_off_the_main_thread_a_timeout_always_names_the_step_and_its_limit() -> None:
    """The body ends right at the limit, many times over: whichever side wins, a timeout that
    shows up carries its message."""
    problems: list[str] = []

    def attempt() -> None:
        try:
            try:
                with step_timeout(0.004, "rail/a"):
                    _spin(0.004)
            finally:
                stop_step_timeout()
        except StepTimeout as exc:
            if "rail/a" not in str(exc) or "0.004" not in str(exc):
                problems.append(repr(exc))

    def run() -> None:
        for _ in range(300):
            attempt()

    worker = threading.Thread(target=run)
    worker.start()
    worker.join()
    assert problems == []


class _Psu:
    @property
    def settled_volts(self) -> float:
        time.sleep(0.6)
        return 11.1

    @property
    def volts(self) -> float:
        return 3.3


@posix_main
def test_a_timeout_in_a_served_call_does_not_leave_the_next_call_a_stale_reply() -> None:
    server = InstrumentServer({"psu": _Psu()})
    server.start()
    assert server.address is not None
    proxy = RemoteInstrumentProxy(server.address, "psu")
    proxy.reserve()
    try:
        with pytest.raises(StepTimeout), step_timeout(0.2, "a"):
            proxy.settled_volts
        stop_step_timeout()
        assert proxy.volts == 3.3
    finally:
        stop_step_timeout()
        proxy.disconnect()
        server.stop()


@needs_signals
def test_a_stop_is_never_replaced_by_the_timeout_on_the_thread_path_either(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Without ``setitimer`` (Windows) the clock is a timer thread; a Ctrl-C still wins."""
    monkeypatch.delattr(signal, "setitimer")
    before = signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        with pytest.raises(KeyboardInterrupt), step_timeout(0.3, "a"):
            try:
                os.kill(os.getpid(), signal.SIGINT)
                time.sleep(5)
            finally:
                time.sleep(0.8)
        assert signal.getsignal(signal.SIGINT) is signal.default_int_handler
    finally:
        signal.signal(signal.SIGINT, before)


@posix_main
@pytest.mark.parametrize("signum", [signal.SIGINT, signal.SIGTERM])
def test_a_stop_that_does_not_interrupt_leaves_the_limit_in_force(signum: int) -> None:
    """A handler that only notes the stop (a cleanup step runs) does not end the clock."""
    noted: list[int] = []
    before = signal.signal(signum, lambda num, _frame: noted.append(num))
    try:
        with pytest.raises(StepTimeout), step_timeout(0.3, "a"):
            os.kill(os.getpid(), signum)
            time.sleep(5)
        assert noted == [signum]
    finally:
        signal.signal(signum, before)


@posix_main
def test_a_stop_that_interrupts_ends_the_clock_even_when_the_handler_raises_something_else() -> (
    None
):
    class Stop(BaseException):
        pass

    def handler(_num: int, _frame: object) -> None:
        raise Stop

    before = signal.signal(signal.SIGTERM, handler)
    try:
        with pytest.raises(Stop), step_timeout(0.2, "a"):
            try:
                os.kill(os.getpid(), signal.SIGTERM)
                time.sleep(5)
            finally:
                time.sleep(0.6)
    finally:
        signal.signal(signal.SIGTERM, before)


@posix_main
def test_a_fired_clock_is_not_armed_again_by_a_late_restart_or_resume() -> None:
    """A firing that lands while the clock is armed again leaves nothing armed behind."""
    with pytest.raises(StepTimeout), step_timeout(0.1, "a"):
        try:
            time.sleep(5)
        except StepTimeout:
            clock = clocks._current  # the running clock
            assert clock is not None
            clock._spent = True
            clock._arm(0.05)
            time.sleep(0.3)  # not interrupted again


def test_a_fired_thread_clock_is_not_armed_again() -> None:
    result: list[object] = []

    def run() -> None:
        with pytest.raises(StepTimeout), step_timeout(0.05, "a"):
            try:
                time.sleep(1)
            except StepTimeout:
                clock = clocks._current
                assert clock is not None
                before = clock._timer
                clock._arm(0.05)
                result.append(clock._timer is before)
                time.sleep(0.3)

    worker = threading.Thread(target=run)
    worker.start()
    worker.join()
    assert result == [True]  # no new timer was started


def test_taking_back_the_exception_works_with_argtypes_set_on_the_shared_function() -> None:
    function = ctypes.pythonapi.PyThreadState_SetAsyncExc
    saved = function.argtypes
    function.argtypes = [ctypes.c_ulong, ctypes.py_object]
    problems: list[str] = []

    def run() -> None:
        for _ in range(100):
            try:
                try:
                    with step_timeout(0.003, "a"):
                        _spin(0.003)
                finally:
                    stop_step_timeout()
            except StepTimeout:
                pass
            except BaseException as exc:  # a SystemError, say
                problems.append(repr(exc))

    try:
        worker = threading.Thread(target=run)
        worker.start()
        worker.join()
    finally:
        function.argtypes = saved
    assert problems == []


@pytest.fixture
def debugger() -> Iterator[None]:
    """What an attached debugger leaves for others to see (debugpy and pdb both take this id)."""
    if sys.version_info < (3, 12):
        pytest.skip("sys.monitoring is new in Python 3.12")
    if sys.monitoring.get_tool(sys.monitoring.DEBUGGER_ID):
        pytest.skip("a debugger is attached to the test run itself")
    sys.monitoring.use_tool_id(sys.monitoring.DEBUGGER_ID, "a debugger")
    yield
    sys.monitoring.free_tool_id(sys.monitoring.DEBUGGER_ID)


def _outlasts_its_limit(ended: list[BaseException | None]) -> None:
    try:
        with step_timeout(0.05, "a"):
            until = time.monotonic() + 0.2
            while time.monotonic() < until:
                time.sleep(0.01)
    except StepTimeout as exc:
        ended.append(exc)
    else:
        ended.append(None)


def test_a_step_has_no_limit_while_a_debugger_is_attached(debugger: None) -> None:
    ended: list[BaseException | None] = []
    _outlasts_its_limit(ended)
    thread = threading.Thread(target=_outlasts_its_limit, args=(ended,))
    thread.start()
    thread.join()
    assert ended == [None, None]


@pytest.mark.parametrize(("module", "limited"), [("bdb", False), ("coverage.pytracer", True)])
def test_a_debugger_that_traces_lifts_the_limit_and_coverage_does_not(
    monkeypatch: pytest.MonkeyPatch, module: str, limited: bool
) -> None:
    def trace() -> None: ...

    trace.__module__ = module
    monkeypatch.setattr(sys, "gettrace", lambda: trace)
    ended: list[BaseException | None] = []
    _outlasts_its_limit(ended)
    assert isinstance(ended[0], StepTimeout) is limited


def test_a_test_that_stopped_at_a_breakpoint_has_no_limit_from_there_on() -> None:
    with step_timeout(0.05, "a"):
        drop_step_timeout()  # what ``pytest_enter_pdb`` calls
        time.sleep(0.15)
