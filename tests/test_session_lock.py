"""One full suite or two narrowed runs at once (tests/session_lock.py)."""

import fcntl
import os
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from tests import session_lock


class _StillWaiting(Exception):
    pass


def _stop_waiting(_seconds: float) -> None:
    raise _StillWaiting


@pytest.fixture
def slots(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[], list[int]]]:
    """Opens the two slots as another session would."""
    monkeypatch.setattr(session_lock, "SLOTS", (tmp_path / "lock", tmp_path / "lock.2"))
    monkeypatch.setattr(session_lock, "WAIT_LOG", tmp_path / "waits.log")
    opened: list[int] = []

    def open_slots() -> list[int]:
        fds = session_lock.open_slots()
        opened.extend(fds)
        return fds

    yield open_slots
    for fd in opened:
        os.close(fd)


def _narrowed(fds: list[int], available: int = 9000) -> list[int]:
    return session_lock.take(fds, True, "narrowed", memory=lambda: available, pause=_stop_waiting)


def test_two_narrowed_runs_at_once_and_the_third_waits(slots: Callable[[], list[int]]) -> None:
    first = _narrowed(slots())
    _narrowed(slots())
    third = slots()
    with pytest.raises(_StillWaiting):
        _narrowed(third)
    fcntl.flock(first[0], fcntl.LOCK_UN)
    assert len(_narrowed(third)) == 1


def test_a_run_that_came_later_does_not_get_the_slot_first(slots: Callable[[], list[int]]) -> None:
    first, second, third, fourth = _narrowed(slots()), _narrowed(slots()), slots(), slots()
    later = threading.Thread(
        target=session_lock.take,
        args=(fourth, True, "later"),
        kwargs={"memory": lambda: 9000, "pause": lambda _seconds: time.sleep(0.01)},
        daemon=True,
    )

    def the_later_run_asks_and_a_slot_is_freed(_seconds: float) -> None:
        if later.ident is not None:
            raise _StillWaiting
        later.start()
        fcntl.flock(first[0], fcntl.LOCK_UN)
        later.join(0.3)

    session_lock.take(
        third, True, "third", memory=lambda: 9000, pause=the_later_run_asks_and_a_slot_is_freed
    )
    assert later.is_alive()
    fcntl.flock(second[0], fcntl.LOCK_UN)
    later.join(5)
    assert not later.is_alive()


def test_the_second_run_waits_for_memory_and_the_first_does_not(
    slots: Callable[[], list[int]],
) -> None:
    _narrowed(slots(), available=100)
    second = slots()
    with pytest.raises(_StillWaiting):
        _narrowed(second, available=session_lock.NEEDED_MB - 1)
    assert _narrowed(second, available=session_lock.NEEDED_MB)


def test_nothing_runs_beside_the_full_suite(slots: Callable[[], list[int]]) -> None:
    assert len(session_lock.take(slots(), False, "full")) == 2
    with pytest.raises(_StillWaiting):
        _narrowed(slots())


def test_the_full_suite_waits_for_a_narrowed_run_in_either_slot(
    slots: Callable[[], list[int]], monkeypatch: pytest.MonkeyPatch
) -> None:
    _narrowed(slots())
    _narrowed(slots())
    real, blocking = fcntl.flock, []

    def flock(fd: int, how: int) -> None:
        if how == fcntl.LOCK_EX:  # would wait here
            blocking.append(fd)
        else:
            real(fd, how)

    monkeypatch.setattr(fcntl, "flock", flock)
    full = slots()
    session_lock.take(full, False, "full")
    assert blocking == full


def test_a_command_that_runs_alone_waits_for_memory(slots: Callable[[], list[int]]) -> None:
    slots()
    available = iter([100, session_lock.ALONE_NEEDED_MB])
    waits: list[float] = []
    code = session_lock.run_alone(
        ["pyright"],
        memory=lambda: next(available),
        pause=waits.append,
        run=lambda command: 3 if list(command) == ["pyright"] else 0,
    )
    assert (code, waits) == (3, [1])


def test_only_named_test_files_are_a_narrowed_run() -> None:
    here = "tests/test_session_lock.py"
    assert session_lock.is_narrowed([here, f"{here}::test_x"])
    assert not session_lock.is_narrowed([])
    assert not session_lock.is_narrowed(["tests"])
    assert not session_lock.is_narrowed([here, "tests/test_cli"])
