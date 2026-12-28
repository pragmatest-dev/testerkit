"""The turn lock: whoever waits for a key keeps its turn, so the one who just released it
cannot take it again first (finding F5).

Another holder is another session in this process (the lock files conflict per open file, not per
process); a signal in the main thread for Stop.
"""

from __future__ import annotations

import ctypes
import fcntl
import os
import signal
import threading
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from filelock import BaseFileLock, FileLock, Timeout

from testerkit.execution import step_timeout as clocks
from testerkit.instruments import locks
from testerkit.instruments.locks import (
    ResourceInUse,
    ResourceMeta,
    ServedKeys,
    _lock_dir,
    _sanitize_resource,
    acquire_resource,
    release_resource,
)
from tests.polling import wait_until


@pytest.fixture(autouse=True)
def _home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path / "home"))


def _meta() -> ResourceMeta:
    return ResourceMeta(
        pid=os.getpid(),
        session_id=uuid4(),
        station_definition="bench",
        role="x",
        acquired_at=datetime.now(UTC),
    )


def _held(file_name: str) -> bool:
    lock = FileLock(_lock_dir() / file_name)
    try:
        lock.acquire(timeout=0)
    except Timeout:
        return True
    lock.release()
    return False


def _turn_file(key: str) -> str:
    return f"{_sanitize_resource(key)}.turn.lock"


def _waiter(key: str) -> tuple[threading.Thread, dict[str, Any]]:
    """Another session that waits for *key* without limit; it holds the key once it has it."""
    result: dict[str, Any] = {}

    def wait() -> None:
        result["lock"] = acquire_resource(key, _meta(), timeout=-1)
        result["meta"] = True

    thread = threading.Thread(target=wait, daemon=True)
    thread.start()
    return thread, result


def _signal_in_the_wait(monkeypatch: pytest.MonkeyPatch, key: str, signum: signal.Signals) -> None:
    """One *signum* once a take of *key* has found it busy and is waiting for it."""
    real, once = FileLock.acquire, iter([True])
    file = str(_lock_dir() / f"{_sanitize_resource(key)}.lock")

    def acquire(lock: FileLock, *args: Any, **kwargs: Any) -> Any:
        check = kwargs.get("cancel_check")
        if lock.lock_file == file and check is not None:
            # ``filelock`` asks this between two tries, so only while it waits.
            def signalled() -> bool:
                if next(once, False):
                    signal.raise_signal(signum)
                return check()

            kwargs["cancel_check"] = signalled
        return real(lock, *args, **kwargs)

    monkeypatch.setattr(FileLock, "acquire", acquire)


def test_a_waiter_holds_the_turn_and_a_no_wait_taker_is_refused_at_once() -> None:
    key = f"T::{uuid4().hex}"
    holder = acquire_resource(key, _meta(), timeout=0)
    waiter, result = _waiter(key)
    try:
        wait_until(lambda: _held(_turn_file(key)) or None, timeout=30, what="the waiter's turn")
        started = time.monotonic()
        with pytest.raises(ResourceInUse):
            acquire_resource(key, _meta(), timeout=0)
        assert time.monotonic() - started < 1
        release_resource(key, holder)
        waiter.join(30)
        assert "lock" in result, "the waiter got the key"
        assert not _held(_turn_file(key)), "the turn is given up once the waiter has the key"
    finally:
        waiter.join(30)
        if "lock" in result:
            release_resource(key, result["lock"])


def test_stop_ends_an_endless_wait_and_gives_up_the_turn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    key = f"T::{uuid4().hex}"
    taken, let_go = threading.Event(), threading.Event()

    def other_site() -> None:  # another session, in its own thread, holds the key
        lock = acquire_resource(key, _meta(), timeout=0)
        taken.set()
        let_go.wait(30)
        release_resource(key, lock)

    holder = threading.Thread(target=other_site, daemon=True)
    holder.start()
    assert taken.wait(30)
    try:

        def stop(*_: object) -> None:
            raise KeyboardInterrupt

        previous = signal.signal(signal.SIGINT, stop)
        try:
            with monkeypatch.context() as patch:
                _signal_in_the_wait(patch, key, signal.SIGINT)
                with pytest.raises(KeyboardInterrupt):
                    acquire_resource(key, _meta(), timeout=-1)
        finally:
            signal.signal(signal.SIGINT, previous)
        assert not _held(_turn_file(key))
    finally:
        let_go.set()
        holder.join(30)


def test_a_bounded_wait_gives_up_the_turn_when_it_runs_out() -> None:
    key = f"T::{uuid4().hex}"
    holder = acquire_resource(key, _meta(), timeout=0)
    try:
        with pytest.raises(ResourceInUse):
            acquire_resource(key, _meta(), timeout=0.3)
        assert not _held(_turn_file(key))
    finally:
        release_resource(key, holder)


@pytest.mark.parametrize("after", ["turn taken", "lock taken", "turn released", "note written"])
def test_an_interrupted_take_leaves_nothing_locked(
    after: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A Ctrl-C inside a take must not stop the cleanup steps from taking the key again."""
    key, meta = f"T::{uuid4().hex}", _meta()

    def interrupting(real: Any, here: Callable[..., bool]) -> Callable[..., Any]:
        def call(*args: Any, **kwargs: Any) -> Any:
            result = real(*args, **kwargs)
            if here(*args):
                raise KeyboardInterrupt
            return result

        return call

    def is_turn(lock: BaseFileLock, *_: Any) -> bool:
        # This take's own: a lock of an earlier test may be collected meanwhile, and a
        # KeyboardInterrupt raised inside its ``__del__`` is swallowed.
        return lock.lock_file == str(locks._turn_path(key))

    with monkeypatch.context() as patch:
        if after == "note written":
            patch.setattr(
                locks, "_write_holder", interrupting(locks._write_holder, lambda *_: True)
            )
        elif after == "turn released":
            once = iter([True])  # only the take's own release, not the undoing one
            patch.setattr(
                FileLock,
                "release",
                interrupting(
                    FileLock.release, lambda lock, *_: is_turn(lock) and next(once, False)
                ),
            )
        else:
            name = _turn_file(key) if after == "turn taken" else f"{_sanitize_resource(key)}.lock"
            file = str(_lock_dir() / name)
            patch.setattr(
                FileLock,
                "acquire",
                interrupting(FileLock.acquire, lambda lock, *_: lock.lock_file == file),
            )
        with pytest.raises(KeyboardInterrupt) as interrupted:  # keeps the frames, as pytest does
            acquire_resource(key, meta, timeout=-1)
    assert interrupted.value is not None
    assert locks.lock_holder(key) is None
    assert not _held(_turn_file(key))
    release_resource(key, acquire_resource(key, meta, timeout=-1))


@pytest.fixture
def stops() -> Iterator[list[bool]]:
    """Ctrl-C goes to a handler that notes each delivery and raises while ``raising``."""
    seen: list[bool] = []

    def handler(*_: object) -> None:
        seen.append(raising[0])
        if raising[0]:
            raise KeyboardInterrupt

    raising = [True]
    previous = signal.signal(signal.SIGINT, handler)
    try:
        yield seen
    finally:
        signal.signal(signal.SIGINT, previous)


def _ctrl_c_inside_flock(monkeypatch: pytest.MonkeyPatch, file_suffix: str) -> None:
    """One Ctrl-C between ``flock()`` taking *file_suffix*'s lock and ``filelock`` storing it."""
    real, once = fcntl.flock, iter([True])

    def flock(fd: int, operation: int) -> None:
        real(fd, operation)
        name = os.readlink(f"/proc/self/fd/{fd}")
        if operation & fcntl.LOCK_EX and name.endswith(file_suffix) and next(once, False):
            signal.raise_signal(signal.SIGINT)

    monkeypatch.setattr(fcntl, "flock", flock)


@pytest.mark.skipif(not os.path.isdir("/proc/self/fd"), reason="names the file by /proc")
@pytest.mark.parametrize("which", [".turn.lock", ".lock"])
def test_a_ctrl_c_inside_filelock_strands_nothing(
    which: str, stops: list[bool], monkeypatch: pytest.MonkeyPatch
) -> None:
    key, meta = f"T::{uuid4().hex}", _meta()
    _ctrl_c_inside_flock(monkeypatch, which)
    with pytest.raises(KeyboardInterrupt):
        acquire_resource(key, meta, timeout=-1)
    assert stops == [True], "delivered once"
    assert locks.lock_holder(key) is None
    release_resource(key, acquire_resource(key, meta, timeout=0))  # the cleanup step's take


@pytest.mark.skipif(not os.path.isdir("/proc/self/fd"), reason="names the file by /proc")
def test_a_ctrl_c_inside_a_served_take_strands_nothing(
    stops: list[bool], monkeypatch: pytest.MonkeyPatch
) -> None:
    key, served = f"T::{uuid4().hex}", ServedKeys()
    _ctrl_c_inside_flock(monkeypatch, ".lock")
    with pytest.raises(KeyboardInterrupt):
        served.take(key, _meta())
    assert stops == [True] and served.holds(key), "recorded before the stop was delivered"
    served.drop(key)
    release_resource(key, acquire_resource(key, _meta(), timeout=0))


@pytest.mark.parametrize("raising", [True, False])
def test_a_ctrl_c_in_a_wait_is_acted_on_at_once(
    raising: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A handler that raises ends the wait; one that only notes the stop leaves it waiting."""
    key, meta = f"T::{uuid4().hex}", _meta()
    taken, let_go, seen = threading.Event(), threading.Event(), []

    def other_site() -> None:
        lock = acquire_resource(key, _meta(), timeout=0)
        taken.set()
        let_go.wait(30)
        release_resource(key, lock)

    def handler(*_: object) -> None:
        seen.append(time.monotonic())
        if raising:
            raise KeyboardInterrupt
        let_go.set()

    holder = threading.Thread(target=other_site, daemon=True)
    holder.start()
    assert taken.wait(30)
    previous = signal.signal(signal.SIGINT, handler)
    _signal_in_the_wait(monkeypatch, key, signal.SIGINT)
    try:
        started = time.monotonic()
        if raising:
            with pytest.raises(KeyboardInterrupt):
                acquire_resource(key, meta, timeout=-1)
        else:
            release_resource(key, acquire_resource(key, meta, timeout=-1))
        assert len(seen) == 1 and seen[0] - started < 5
    finally:
        signal.signal(signal.SIGINT, previous)
        let_go.set()
        holder.join(30)


@pytest.mark.parametrize("lands", ["before the swap back", "after the swap back"])
def test_a_second_stop_while_handlers_go_back_loses_none(
    lands: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A held Ctrl-C is delivered, and both handlers are back, though a SIGTERM raises then."""
    seen: list[int] = []

    def on_int(*_: object) -> None:
        seen.append(signal.SIGINT)

    def on_term(*_: object) -> None:
        seen.append(signal.SIGTERM)
        raise KeyboardInterrupt

    previous = [(n, signal.getsignal(n)) for n in (signal.SIGINT, signal.SIGTERM)]
    real, once = signal.signal, iter([True])

    def swap(signum: int, handler: Any) -> Any:
        second = handler is on_int and next(once, False)
        if second and lands == "before the swap back":
            signal.raise_signal(signal.SIGTERM)  # raises before SIGINT's handler is back
        result = real(signum, handler)
        if second and lands == "after the swap back":
            signal.raise_signal(signal.SIGTERM)
        return result

    try:
        real(signal.SIGINT, on_int)
        real(signal.SIGTERM, on_term)
        with pytest.raises(KeyboardInterrupt), locks._stops_held():
            signal.raise_signal(signal.SIGINT)  # held
            monkeypatch.setattr(signal, "signal", swap)
        assert seen == [signal.SIGTERM, signal.SIGINT]
        assert signal.getsignal(signal.SIGINT) is on_int
        assert signal.getsignal(signal.SIGTERM) is on_term
    finally:
        monkeypatch.undo()
        for signum, handler in previous:
            real(signum, handler)


def _under_a_clock(path: str, body: Callable[[], object], on_fire: Callable[[], None]) -> None:
    """Run *body* under a step clock: the signal one here, or the thread one on a worker."""
    raised: list[BaseException] = []

    def run() -> None:
        try:
            with clocks.step_timeout(60, "s", on_fire=on_fire):
                body()
        except BaseException as exc:  # noqa: BLE001 - handed to the test's thread
            raised.append(exc)

    if path == "signal":
        run()
    else:
        worker = threading.Thread(target=run, daemon=True)
        worker.start()
        worker.join(30)
    if raised:
        raise raised[0]


def _time_runs_out(path: str) -> None:
    """The running step clock fires now, as its signal or its timer would have it."""
    if path == "signal":
        signal.raise_signal(signal.SIGALRM)
    else:
        assert clocks._current is not None
        clocks._current._on_timer()


_CLOCKS = pytest.mark.parametrize("path", ["signal", "thread"])
_POSIX = pytest.mark.skipif(not os.path.isdir("/proc/self/fd"), reason="SIGALRM and /proc")


@_POSIX
@_CLOCKS
def test_a_step_timeout_inside_filelock_strands_nothing(
    path: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    key, meta, recorded = f"T::{uuid4().hex}", _meta(), []
    real, once = fcntl.flock, iter([True])

    def flock(fd: int, operation: int) -> None:
        real(fd, operation)
        name = os.readlink(f"/proc/self/fd/{fd}")
        if operation & fcntl.LOCK_EX and name.endswith(".lock") and ".turn." not in name:
            if next(once, False):
                _time_runs_out(path)

    monkeypatch.setattr(fcntl, "flock", flock)
    with pytest.raises(clocks.StepTimeout):
        _under_a_clock(
            path,
            lambda: acquire_resource(key, meta, timeout=-1),
            lambda: recorded.append(locks.lock_holder(key) is not None),
        )
    assert recorded == [True], "raised once, after the holder was recorded"
    release_resource(key, acquire_resource(key, meta, timeout=0))  # the cleanup step's take


@_POSIX
@_CLOCKS
def test_a_step_timeout_ends_a_wait_for_a_busy_lock(
    path: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``filelock`` ends the wait itself; the timeout is raised once it has, not inside it."""
    key, events = f"T::{uuid4().hex}", []
    taken, let_go = threading.Event(), threading.Event()

    def other_site() -> None:  # in its own thread: this one's wait is for another holder
        lock = acquire_resource(key, _meta(), timeout=0)
        taken.set()
        let_go.wait(30)
        release_resource(key, lock)

    holder = threading.Thread(target=other_site, daemon=True)
    holder.start()
    assert taken.wait(30)
    real_sleep, real_acquire, once = time.sleep, BaseFileLock.acquire, iter([True])

    def sleep(seconds: float) -> None:  # filelock's wait between two tries
        clock = clocks._current
        if clock is not None and clock._thread is threading.current_thread():
            if next(once, False):
                _time_runs_out(path)
        real_sleep(seconds)

    def acquire(lock: Any, *args: Any, **kwargs: Any) -> Any:
        try:
            return real_acquire(lock, *args, **kwargs)
        except Timeout:
            events.append("filelock gave up")
            raise

    try:
        with monkeypatch.context() as patch:
            patch.setattr(time, "sleep", sleep)
            patch.setattr(FileLock, "acquire", acquire)
            with pytest.raises(clocks.StepTimeout):
                _under_a_clock(
                    path,
                    lambda: acquire_resource(key, _meta(), timeout=-1),
                    lambda: events.append("fired"),
                )
        assert events == ["filelock gave up", "fired"]
        assert not _held(_turn_file(key))
    finally:
        let_go.set()
        holder.join(30)


def test_a_timeout_posted_as_a_take_begins_is_taken_back_and_raised_after_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The thread clock's exception, posted but not landed, must not land inside the take."""
    posts, fired, inside = [], [], []

    def post(_thread: object, exception: Any) -> None:  # notes the post, so it never lands
        posts.append(bool(exception))

    def body() -> None:
        _time_runs_out("thread")
        with clocks.held_step_timeout() as overdue:
            assert overdue is not None
            inside.append(overdue())

    monkeypatch.setattr(ctypes.pythonapi, "PyThreadState_SetAsyncExc", post)
    with pytest.raises(clocks.StepTimeout):
        _under_a_clock("thread", body, lambda: fired.append(True))
    assert posts == [True, False], "posted, then taken back"
    assert inside == [True] and fired == [True], "due in the take, and told of once"
