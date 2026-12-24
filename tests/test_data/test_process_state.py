"""Asking whether a process lives, and ending one, on Linux and on a faked Windows.

On Windows ``os.kill(pid, 0)`` sends Ctrl-C and fails for a live background service, and there
is no ``SIGKILL``.
"""

import ctypes
import os
import signal
import sys

import pytest

from testerkit.data import _process

_ACCESS_DENIED, _NO_SUCH_PROCESS = 5, 87


def test_a_running_process_and_one_that_has_ended():
    assert _process.process_state(os.getpid()) == "running"
    assert _process.process_state(2**30) == "gone"  # past any process id the system gives out


class _FakeKernel32:
    def __init__(self, handle: int, waited: int) -> None:
        self.closed: list[int] = []
        self.OpenProcess = lambda access, inherit, pid: handle
        self.WaitForSingleObject = lambda opened, ms: waited
        self.CloseHandle = lambda opened: self.closed.append(opened)


@pytest.mark.parametrize(
    ("handle", "waited", "error", "state"),
    [
        (7, 0x102, 0, "running"),
        (7, 0x0, 0, "gone"),
        (0, 0, _NO_SUCH_PROCESS, "gone"),
        (0, 0, _ACCESS_DENIED, "denied"),
        (0, 0, 8, "unknown"),
    ],
)
def test_windows_asks_the_process_handle_and_signals_nothing(
    monkeypatch, handle, waited, error, state
):
    kernel32 = _FakeKernel32(handle, waited)
    monkeypatch.setattr(ctypes, "WinDLL", lambda *a, **k: kernel32, raising=False)
    monkeypatch.setattr(ctypes, "get_last_error", lambda: error, raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(os, "kill", lambda *a: pytest.fail("os.kill on Windows"))
    assert _process.process_state(1234) == state
    assert kernel32.closed == ([handle] if handle else [])


@pytest.mark.parametrize("force", [False, True])
def test_ending_a_process_needs_no_sigkill(monkeypatch, force):
    sent: list[tuple[int, int]] = []
    monkeypatch.delattr(signal, "SIGKILL", raising=False)
    monkeypatch.setattr(os, "kill", lambda pid, signum: sent.append((pid, signum)))
    _process.end_process(1234, force=force)
    assert sent == [(1234, signal.SIGTERM)]
