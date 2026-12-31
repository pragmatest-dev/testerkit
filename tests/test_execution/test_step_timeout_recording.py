"""A step's time limit that runs out while TesterKit saves interrupts right after the saving.

Each lock of the saving path is replaced by one that fires the clock the moment it has been
taken: the worst moment, where an exception would leave the lock taken for ever.
"""

from __future__ import annotations

import signal
import textwrap
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from testerkit.data.channels.store import ChannelStore
from testerkit.data.event_log import EventLog
from testerkit.data.event_store import EventStore
from testerkit.data.events import SessionStarted
from testerkit.data.files import store as files_store
from testerkit.data.files.store import FileStore
from testerkit.execution import step_timeout as clocks
from testerkit.execution.step_timeout import StepTimeout, held_step_timeout, step_timeout
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import DEFAULTS, write_project

pytest_plugins = ["pytester"]


def _run_out() -> None:
    """Fire the running clock now, as its timer would."""
    clock = clocks._current
    assert clock is not None
    if clock._use_signal:
        signal.raise_signal(signal.SIGALRM)
    else:
        timer = threading.Thread(target=clock._on_timer)
        timer.start()
        timer.join()


class FiringLock:
    """A lock whose first taking runs out the step's time."""

    def __init__(self) -> None:
        self.inner = threading.RLock()
        self.fired = False

    def __enter__(self) -> None:
        self.inner.acquire()
        if not self.fired:
            self.fired = True
            _run_out()

    def __exit__(self, *_: object) -> None:
        self.inner.release()

    def is_free(self) -> bool:
        """Whether another thread can take it."""
        free: list[bool] = []

        def take() -> None:
            taken = self.inner.acquire(blocking=False)
            free.append(taken)
            if taken:
                self.inner.release()

        other = threading.Thread(target=take)
        other.start()
        other.join()
        return free[0]


def _event() -> SessionStarted:
    return SessionStarted(
        session_id=uuid4(), session_type="interactive", occurred_at=datetime.now(UTC)
    )


def _log_lock(tmp_path: Path, name: str) -> tuple[FiringLock, Callable[[], Any]]:
    log = EventLog(tmp_path, uuid4())
    lock = FiringLock()
    setattr(log if name == "_append_lock" else log._ipc, name, lock)
    return lock, lambda: log.emit(_event())


def _channel_lock(tmp_path: Path) -> tuple[FiringLock, Callable[[], Any]]:
    store = ChannelStore(tmp_path, uuid4())
    store.write("v_rail", 1.0)
    lock = FiringLock()
    for key in store._write_locks:
        store._write_locks[key] = lock  # type: ignore[assignment]
    return lock, lambda: store.write("v_rail", 2.0)


SAVINGS: dict[str, Callable[[Path], tuple[FiringLock, Callable[[], Any]]]] = {
    "event_log": lambda path: _log_lock(path, "_append_lock"),
    "file_writer": lambda path: _log_lock(path, "_lock"),
    "channel_store": _channel_lock,
}


def _interrupted(saving: str, tmp_path: Path) -> None:
    lock, save = SAVINGS[saving](tmp_path)
    after: list[str] = []
    with pytest.raises(StepTimeout, match="ran past its limit"):
        with step_timeout(60, "s"):
            save()
            after.append("the step went on")
    assert lock.fired
    assert lock.is_free()
    assert not after


@pytest.mark.parametrize("saving", SAVINGS)
def test_time_that_runs_out_as_a_lock_is_taken_leaves_it_free(saving: str, tmp_path: Path) -> None:
    _interrupted(saving, tmp_path)


@pytest.mark.parametrize("saving", SAVINGS)
def test_the_same_without_the_signal_clock(saving: str, tmp_path: Path) -> None:
    """Off the main thread, as on Windows, a timer thread raises in the step's thread."""
    failures: list[BaseException] = []

    def run() -> None:
        try:
            _interrupted(saving, tmp_path)
        except BaseException as exc:  # noqa: BLE001 - reported below
            failures.append(exc)

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(30)
    assert not worker.is_alive()
    assert not failures, failures


SLOW_SUBSCRIBER = textwrap.dedent(
    """
    import threading
    import time

    from testerkit.execution._state import get_current_run_scope, get_event_store

    def free(lock):
        taken = []

        def take():
            if lock.acquire(timeout=1):
                taken.append(True)
                lock.release()

        other = threading.Thread(target=take)
        other.start()
        other.join()
        return bool(taken)

    def test_saves(verify):
        slept = []

        def slow(event):
            if not slept and threading.current_thread() is threading.main_thread():
                slept.append(True)
                time.sleep(8)
                open("waited_out", "w").close()

        get_event_store().on_event(slow, replay="none")
        verify("v_rail", 3.3)
        open("went_on", "w").close()

    def test_off():
        store, log = get_event_store(), get_current_run_scope().event_log
        assert free(store._lock) and free(log._append_lock) and free(log._ipc._lock)
        open("off", "w").close()
    """
)


def test_a_subscriber_that_hangs_does_not_outlast_the_step_limit(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        f"""{DEFAULTS}
steps:
  - {{name: saves, test: "tests/test_rail.py::test_saves", timeout_seconds: 1}}
cleanup:
  - {{name: supply_off, test: "tests/test_rail.py::test_off"}}
""",
        test_src=SLOW_SUBSCRIBER,
    )
    result = run_pytest(pytester, "--sequence", "buck", f"--uut-serial-number={uuid4().hex}")
    assert not (pytester.path / "waited_out").exists()  # the limit interrupted the subscriber
    result.stdout.fnmatch_lines(["*ran past its limit of 1 s*"])
    assert not (pytester.path / "went_on").exists()
    assert (pytester.path / "off").exists()  # written once every lock was found free


def test_time_that_runs_out_as_the_store_lock_is_taken_leaves_it_free(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = EventStore.get_shared()
    lock = FiringLock()
    monkeypatch.setattr(store, "_lock", lock)
    with pytest.raises(StepTimeout):
        with step_timeout(60, "s"):
            store._notify_subscribers(_event())
    assert lock.fired
    assert lock.is_free()


def test_a_file_whose_writing_hangs_leaves_nothing_behind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Hangs:
        mime = "application/octet-stream"
        extension = ".bin"

        def write(self, value: bytes, path: Path) -> None:
            path.write_bytes(b"half")
            _run_out()

    monkeypatch.setattr(files_store, "find_serializer", lambda _: Hangs())
    store = FileStore(_data_dir=tmp_path)
    with pytest.raises(StepTimeout):
        with step_timeout(60, "s"):
            store.write("note", b"abc", session_id=str(uuid4()))
    assert not list(tmp_path.rglob("note*"))


def test_a_file_is_saved_whole_before_the_step_is_interrupted(tmp_path: Path) -> None:
    store = FileStore(_data_dir=tmp_path)
    written = store._backend.write_bytes

    def slow_write(key: str, data: bytes) -> None:
        _run_out()
        written(key, data)

    store._backend.write_bytes = slow_write  # type: ignore[method-assign]
    with pytest.raises(StepTimeout):
        with step_timeout(60, "s"):
            store.write("note", b"abc", session_id=str(uuid4()))
    saved = sorted(tmp_path.rglob("note*"))
    assert [p.name for p in saved] == ["note.bin", "note.bin.meta.json"]  # with its attributes
    assert saved[0].read_bytes() == b"abc"


def test_only_the_outermost_of_nested_holds_interrupts() -> None:
    reached: list[str] = []
    with pytest.raises(StepTimeout):
        with step_timeout(60, "s"):
            with held_step_timeout():
                with held_step_timeout():
                    _run_out()
                reached.append("outer block")
            reached.append("past the blocks")
    assert reached == ["outer block"]
