"""The turn lock: whoever waits for a key keeps its turn, so the one who just released it
cannot take it again first (finding F5).

Real processes where a process must die; a signal in the main thread for Stop.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import textwrap
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from filelock import FileLock, Timeout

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


def _waiter(key: str, home: str) -> subprocess.Popen[str]:
    code = textwrap.dedent(
        f"""
        import os
        from datetime import UTC, datetime
        from uuid import uuid4
        from testerkit.instruments.locks import ResourceMeta, acquire_resource
        meta = ResourceMeta(pid=os.getpid(), session_id=uuid4(), station_definition="b",
            role="w", acquired_at=datetime.now(UTC))
        acquire_resource({key!r}, meta, timeout=-1)
        print("got", flush=True)
        import time; time.sleep(60)
        """
    )
    return subprocess.Popen(
        [sys.executable, "-c", code],
        stdout=subprocess.PIPE,
        text=True,
        env={**os.environ, "TESTERKIT_HOME": home},
    )


def test_a_waiter_holds_the_turn_and_a_no_wait_taker_is_refused_at_once() -> None:
    key = f"T::{uuid4().hex}"
    holder = acquire_resource(key, _meta(), timeout=0)
    waiter = _waiter(key, os.environ["TESTERKIT_HOME"])
    try:
        wait_until(lambda: _held(_turn_file(key)) or None, timeout=30, what="the waiter's turn")
        started = time.monotonic()
        with pytest.raises(ResourceInUse):
            acquire_resource(key, _meta(), timeout=0)
        assert time.monotonic() - started < 1
        release_resource(key, holder)
        assert waiter.stdout is not None and waiter.stdout.readline().strip() == "got"
        assert not _held(_turn_file(key)), "the turn is given up once the waiter has the key"
    finally:
        waiter.kill()
        waiter.wait()
        if waiter.stdout:
            waiter.stdout.close()


def test_a_killed_waiter_frees_its_turn() -> None:
    key = f"T::{uuid4().hex}"
    holder = acquire_resource(key, _meta(), timeout=0)
    waiter = _waiter(key, os.environ["TESTERKIT_HOME"])
    try:
        wait_until(lambda: _held(_turn_file(key)) or None, timeout=30, what="the waiter's turn")
        waiter.kill()
        waiter.wait()
        wait_until(lambda: not _held(_turn_file(key)) or None, timeout=10, what="the turn freed")
        release_resource(key, holder)
        release_resource(key, acquire_resource(key, _meta(), timeout=0))  # free for the next
    finally:
        waiter.kill()
        waiter.wait()
        if waiter.stdout:
            waiter.stdout.close()


def test_stop_ends_a_wait_and_gives_up_the_turn() -> None:
    key = f"T::{uuid4().hex}"
    holder = _waiter(key, os.environ["TESTERKIT_HOME"])  # another process holds the key
    try:
        assert holder.stdout is not None and holder.stdout.readline().strip() == "got"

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
        holder.kill()
        holder.wait()
        if holder.stdout:
            holder.stdout.close()


def test_a_bounded_wait_gives_up_the_turn_when_it_runs_out() -> None:
    key = f"T::{uuid4().hex}"
    holder = _waiter(key, os.environ["TESTERKIT_HOME"])
    try:
        assert holder.stdout is not None and holder.stdout.readline().strip() == "got"
        with pytest.raises(ResourceInUse):
            acquire_resource(key, _meta(), timeout=0.3)
        assert not _held(_turn_file(key))
    finally:
        holder.kill()
        holder.wait()
        if holder.stdout:
            holder.stdout.close()
