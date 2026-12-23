"""The turn lock: whoever waits for a key keeps its turn, so the one who just released it
cannot take it again first (finding F5).

Another holder is another session in this process (the lock files conflict per open file, not per
process); a signal in the main thread for Stop.
"""

from __future__ import annotations

import os
import signal
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from filelock import BaseFileLock, FileLock, Timeout

from testerkit.instruments import locks
from testerkit.instruments.locks import (
    ResourceInUse,
    ResourceMeta,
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


def test_stop_ends_an_endless_wait_and_gives_up_the_turn() -> None:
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

        previous = signal.signal(signal.SIGALRM, stop)
        signal.setitimer(signal.ITIMER_REAL, 0.4)
        try:
            with pytest.raises(KeyboardInterrupt):
                acquire_resource(key, _meta(), timeout=-1)
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous)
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
        return lock.lock_file.endswith(".turn.lock")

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
            wanted = after == "turn taken"
            patch.setattr(
                FileLock,
                "acquire",
                interrupting(FileLock.acquire, lambda lock, *_: is_turn(lock) is wanted),
            )
        with pytest.raises(KeyboardInterrupt) as interrupted:  # keeps the frames, as pytest does
            acquire_resource(key, meta, timeout=-1)
    assert interrupted.value is not None
    assert locks.lock_holder(key) is None
    assert not _held(_turn_file(key))
    release_resource(key, acquire_resource(key, meta, timeout=-1))
