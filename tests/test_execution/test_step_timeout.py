"""The step clock: one attempt of one step's body, enforced by TesterKit (Y218 (192)).

Unit tests of the clock itself; the sequence runs that use it are in
``test_sequence_step_timeout.py``.
"""

from __future__ import annotations

import signal
import threading
import time

import pytest

from testerkit.execution.step_timeout import (
    StepTimeout,
    paused_step_timeout,
    step_timeout,
    stop_step_timeout,
)
from testerkit.models.test_config import PromptConfig
from testerkit.prompts import ask, set_prompt_handler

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
def test_the_clock_goes_on_after_a_catch() -> None:
    caught = 0
    with pytest.raises(StepTimeout), step_timeout(0.1, "a"):
        while caught < 2:
            try:
                time.sleep(5)
            except StepTimeout:
                caught += 1
    assert caught == 2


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
    deadline = time.perf_counter() + seconds
    while time.perf_counter() < deadline:
        pass


@posix_main
def test_a_timeout_just_as_the_step_ends_is_one_clean_result_either_way() -> None:
    """Whichever side wins, the step ends once, no alarm outlives it and none fires later."""
    timed_out = 0  # either result is fine
    for _ in range(300):
        try:
            try:
                with step_timeout(0.005, "a"):
                    _spin(0.005)
            finally:
                stop_step_timeout()
        except StepTimeout:
            timed_out += 1
        assert signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0)
    time.sleep(0.05)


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
                while True:
                    sum(range(100))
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
